"""Runs a program that a model wrote once, without asking the model again at each step.

Three things make that possible on a page the model has not seen in full:
- targets are descriptions ("the button named Save") that are looked up when the step runs,
- a program can loop over rows of data, so the data is never written out step by step,
- every step waits for its own target and checks its own result, and a run stops at the first surprise.

The engine is put together from four parts, one file each: `safety.gate` (may this be pressed?), `steps`
(act on one control), `conditions` (wait for a result) and `lists` (pick, record, remove).
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from ..core import Surface, SurfaceError
from ..safety.gate import Gate
from ..safety.tiers import SEND, Ask, site_of
from .conditions import Conditions
from .lists import Lists
from .steps import Steps
from .values import LETTERS, VERBS, Stop, fill_in, norm


class Engine(Gate, Steps, Conditions, Lists):
    POLL = 0.012

    GRACE = 0.35
    """How long a dialog that this program never touched may cover a target before we stop."""

    NEW, CALM = 0.3, 0.12
    """For NEW seconds after an answer from the server, a control is used only once the page has drawn nothing for CALM seconds."""

    SERVER = 3.0
    """How long an action waits for the page's open questions to its server before it goes ahead anyway."""

    def __init__(self, page: Surface, files: Path | None = None, allowed: Any = ()):
        self.page = page
        self.files = files
        self.touched: set[str] = set()
        self.counts: Counter[str] = Counter()
        self.path: list[str] = []
        self.timeout = 5.0
        self.shown_before: list[str] = []
        self.allowed: set[tuple[str, str]] = {
            Ask(site_of(origin), name, SEND).key for origin, name in allowed
        }
        """Origins and names of buttons that the person allowed when the session was started. Each name counts on its
        own origin only, and only for sending and posting."""
        self.sends: set[str] = set()
        """Sites and apps where the person allowed sending and posting in this session."""
        self.ordinary: set[str] = set()
        """Sites where the person allowed the ordinary buttons and links in this session. Filled only by `grant`."""
        self.permits: set[Ask] = set()
        """Yeses for one press each. What the next run doesn't use is dropped. Like `sends`, this is filled only from
        outside, by `grant`: no program step can add to it."""
        self.agreed: set[str] = set()
        """The boxes of the "pick" that is running, once it has been allowed."""
        self.asked: Ask | None = None
        """What the last run stopped for, to be put before the person."""
        self.proposed: set[str] = set()
        """What the program lists under "approved". It is the model's proposal, shown in the report, and opens nothing."""
        self.unsettled: dict[tuple[str, str], dict] = {}
        """Controls that were pressed once without a confirmed result. They are not pressed again until the person says so."""
        self.ledger: dict[str, dict] = {}
        """Rows that appeared in a list through this session's own steps: identifier, fingerprint, and how they came in."""
        self.proofs: dict[str, dict] = {}
        self.ticked: set[str] = set()
        """Boxes this session ticked itself."""
        self.picked: list[str] | None = None
        self.picking = False
        self.removing: dict | None = None
        self.notes: list[dict] = []
        self.loads: list[dict] = []
        """What was unusual about opening addresses in this run: a wait that ran out, an address opened a second time."""
        self.written_sends: list[str] = []
        """Controls that send or post, as far as the program names them."""
        self.last_risky: Ask | None = None
        self.runs = 0

    def see(
        self, within: Any = None, max_lines: int | None = None, everything: bool = False
    ) -> str:
        options: dict[str, Any] = {}
        if within is not None:
            options["within"] = within
        if max_lines:
            options["max"] = max_lines
        view = self.page.ask("see", options)
        return view if within is not None or everything else self._fold(view)

    def _fold(self, view: str) -> str:
        """Parts of the page that the model was already shown, such as the menus around every page of a site,
        are named in one line instead of being sent again. Reading costs the model time and tokens."""
        lines = view.split("\n")
        bare = [re.sub(r"\[e\d+\] ", "", line) for line in lines]
        before, self.shown_before = self.shown_before, bare
        if not before:
            return view
        same = [False] * len(lines)
        for block in SequenceMatcher(None, before, bare, autojunk=False).get_matching_blocks():
            if block.size >= 8:
                same[block.b : block.b + block.size] = [True] * block.size
        same[0] = False
        out, i = [], 0
        while i < len(lines):
            if not same[i]:
                out.append(lines[i])
                i += 1
                continue
            j = i
            while j < len(lines) and same[j]:
                j += 1
            names = re.findall(
                r'(?:button|link|menuitem|heading|tab) "([^"]{1,40})"', "\n".join(lines[i:j])
            )
            some = ", ".join(dict.fromkeys(names))[:160]
            out.append(
                f'... {j - i} lines as in the view before (they hold: {some}); see {{"all": true}} shows them again ...'
            )
            i = j
        return "\n".join(out)

    def settle(self, quiet: float = 0.2, longest: float = 2.0) -> None:
        """Wait until the page has stopped working, so that what is read or shown is the result and not a stage on the way."""
        self.page.ready(quiet, longest)
        deadline = time.perf_counter() + 2.0
        while (
            time.perf_counter() < deadline
        ):  # A layer that covers the page and is still empty is a dialog on its way in.
            layer = self.page.ask("layer")
            if not layer or layer["text"] or layer["buttons"]:
                break
            time.sleep(0.05)

    def inspect(self, target: Any) -> str:
        return self.page.ask("inspect", target)

    def read(self, spec: dict) -> dict:
        return self.page.ask("read", spec)

    def run(self, program: dict) -> dict:
        started = time.perf_counter()
        self.counts, self.path = Counter(), []
        self.timeout = float(program.get("timeout", 5.0))
        self.proposed = {norm(name).lower() for name in program.get("approved", [])}
        (
            self.picked,
            self.picking,
            self.removing,
            self.notes,
        ) = None, False, None, []
        self.loads = []
        self.asked = None
        self.runs += 1
        result: dict[str, Any] = {"ok": True}
        try:
            scope = self._data(program.get("data", {}))
            if not isinstance(program.get("steps"), list):
                raise Stop("bad_program", why='a program is {"steps": [...], "data": {...}?}')
            faults = self.preflight(program)
            if (
                faults
            ):  # Nothing has been pressed yet, and the model gets every such fault in one answer.
                more = (
                    {"also": [{k: f[k] for k in ("at", "reason", "control")} for f in faults[1:6]]}
                    if len(faults) > 1
                    else {}
                )
                raise Stop(
                    faults[0]["reason"],
                    at=faults[0]["at"],
                    control=faults[0]["control"],
                    why=faults[0]["why"],
                    nothing_ran=True,
                    **more,
                )
            self.block(program["steps"], scope)
        except Stop as stop:
            at = stop.detail.pop("at", None) or " > ".join(self.path) or "start"
            result = {"ok": False, "stopped_at": at, "reason": stop.reason, **stop.detail}
            if self.asked and self.asked.tier == SEND and stop.reason == "needs_permission":
                # One yes covers all of these. What is asked every time is never listed among them.
                others = [n for n in self.written_sends if n.lower() != self.asked.key[1]]
                if others:
                    result["also_covered"] = list(dict.fromkeys(others))[:8]
        except SurfaceError as error:
            result = {
                "ok": False,
                "stopped_at": " > ".join(self.path) or "start",
                "reason": error.reason,
                "why": str(error),
            }
        finally:
            self.permits.clear()
        if self.page.native:
            result["browser_dialogs"], self.page.native = self.page.native, []
        result["actions"] = sum(
            self.counts[k] for k in ("click", "fill", "select", "press", "check", "upload")
        )
        if self.notes:
            result["lists"] = self.notes
        if self.loads:
            result["goto"] = self.loads
        result["seconds"] = round(time.perf_counter() - started, 2)
        if program.get("view", True):
            try:
                self.settle()
                result["view"] = self.see(max_lines=None if result["ok"] else 70)
            except SurfaceError as error:  # What the steps did must still be told.
                result["no_view"] = str(error)
        return result

    def _data(self, data: dict) -> dict[str, Any]:
        scope: dict[str, Any] = {}
        for name, value in data.items():
            if isinstance(value, str) and value.startswith("@"):
                if not self.files:
                    raise Stop(
                        "bad_data",
                        why=f"{name}: this session has no files folder, so write the data into the program",
                    )
                home = self.files.resolve()
                path = (home / value[1:]).resolve()
                if home not in path.parents:  # What is read here can end up on a web page.
                    raise Stop("bad_data", why=f"{name}: only files inside {home} can be read")
                try:
                    value = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as error:
                    raise Stop(
                        "bad_data", why=f"{name}: can't read {path} as JSON ({error})"
                    ) from None
            scope[name] = value
        return scope

    def block(self, steps: list, scope: dict[str, Any]) -> None:
        for number, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                raise Stop("bad_step", why=f"step {number} must be an object")
            verb = next((v for v in VERBS if v in step), None)
            if verb is None:
                raise Stop("bad_step", why=f"step {number} has no verb; verbs: {', '.join(VERBS)}")
            self.path.append(f"{number}.{verb}")
            getattr(self, "_" + verb)(step, scope)
            self.path.pop()

    def aim(self, target: Any, timeout: float, optional: bool = False) -> dict | None:
        """Wait until exactly one element fits, is enabled, still and on top. Then return where it is."""
        began = time.perf_counter()
        deadline = began + (min(timeout, 0.4) if optional else timeout)
        last, box, blocked = {"status": "none"}, None, None
        while True:
            last = self.page.ask("locate", target)
            status = last["status"]
            if status == "error":
                raise Stop("bad_target", target=target, why=last["why"])
            if status == "stale":
                if optional:
                    return None
                raise Stop("stale_ref", target=target, why="That element no longer exists: the page drew this part again. "
                           "Look again, or describe the control by role and name instead of a ref.")  # fmt: skip
            if status == "ok" and not last["disabled"] and last["hit"]:
                # While the page waits for an answer from its server, what is on screen may be about to be replaced.
                asking = (
                    self.page.waiting_for_server() and time.perf_counter() - began < self.SERVER
                )
                # Right after the server answered, the page is still building on that answer: buttons get wired up, lists
                # get drawn. Then it is used only once it has drawn nothing for a moment. A page that works without its
                # server pays nothing for this.
                raw = (
                    self.page.just_answered(self.NEW)
                    and last["quiet"] < self.CALM * 1000
                    and time.perf_counter() - began < 1.5
                )
                # A frame of another site is drawn by a process of its own. For a moment after the page moved it, a press on
                # what is now in its old place still goes to the frame.
                shifting = (
                    last.get("sealed")
                    and last["quiet"] < self.CALM * 1000
                    and time.perf_counter() - began < 1.5
                )
                if (
                    not asking
                    and not raw
                    and not shifting
                    and (not last["moving"] or last["box"] == box)
                ):
                    return last
                box = last["box"]
            elif status == "blocked":
                mine = last["by"]["ref"] in self.touched
                blocked = blocked or time.perf_counter()
                empty = (
                    not last["by"]["text"] and not last["by"]["buttons"]
                )  # Still on its way in: nothing to decide yet.
                if (
                    not mine
                    and not empty
                    and time.perf_counter() - blocked > self.GRACE
                    and not optional
                ):
                    raise Stop("blocked", target=target, by=last["by"],
                               why="A dialog that this program has not used covers the target.")  # fmt: skip
            else:
                blocked = None
            if time.perf_counter() > deadline:
                break
            time.sleep(self.POLL)
        if optional:
            return None
        status = last["status"]
        if status == "container":
            self._no_container(last, target=target)
        if status == "none":
            raise Stop("not_found", target=target, controls_on_screen=last.get("seen"))
        if status == "many":
            raise Stop("ambiguous", target=target, count=last["count"], candidates=last["candidates"],
                       why='Several elements fit. Add "within", "nth" or a fuller name.')  # fmt: skip
        if status == "blocked":
            raise Stop(
                "blocked",
                target=target,
                by=last["by"],
                why="The dialog this program used is still open.",
            )
        if last["disabled"]:
            raise Stop("disabled", target=target)
        raise Stop("covered", target=target, covered_by=last.get("over"))

    @staticmethod
    def _no_container(found: dict, **about: Any) -> None:
        """The time is up and the element that "within" names is still not one element. The fault is said to be there,
        and not in what was to be found inside it."""
        if found.get("count"):
            raise Stop("ambiguous", **about, container=found.get("within"), container_matches=found["count"], candidates=found.get("candidates"),
                       why='The fault is in "within": it must name exactly one element, and several fit until the time was up. '
                           "What is inside it was not looked for. Describe the container more fully.")  # fmt: skip
        raise Stop("not_found", **about, container=found.get("within"), container_matches=0,
                   why='The fault is in "within": the container it names did not appear before the time was up, so what is '
                       "inside it was not looked for. Look at the page: it may be named differently, or need a step that opens it.")  # fmt: skip

    @staticmethod
    def _loop_scope(scope: dict, name: str, row: Any, index: int) -> dict:
        letter = LETTERS[index] if index < 26 else str(index + 1)
        return {**scope, name: row, f"{name}_i": index, f"{name}_n": index + 1, f"{name}_letter": letter,
                "i": index, "n": index + 1, "letter": letter}  # fmt: skip

    def _each(self, step: dict, scope: dict) -> None:
        rows = fill_in(step["each"], scope)
        if isinstance(rows, str) and rows in scope:
            rows = scope[rows]
        if not isinstance(rows, list):
            raise Stop("bad_step", why='"each" needs a list, such as "$questions"')
        name = step.get("as", "row")
        for index, row in enumerate(rows):
            if index + 1 < int(step.get("from", 1)):
                continue
            self.path.append(f"{name} {index + 1}/{len(rows)}")
            self.block(step["do"], self._loop_scope(scope, name, row, index))
            self.path.pop()
            self.counts["rows"] += 1
