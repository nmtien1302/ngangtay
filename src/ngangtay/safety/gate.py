"""Decides whether a control may be pressed. A part of `execution.program.Engine`.

The person's yes comes from outside the program: no step can add to `sends`, `ordinary` or `permits`.
"""

from __future__ import annotations

import re
import time
from dataclasses import replace
from typing import Any

from ..core import SurfaceError
from ..execution.values import VERBS, Stop, fill_in, norm
from .tiers import ALWAYS, ORDINARY, SEND, Ask, judge, plain, tier_of
from .words import (
    ON_SELECTED,
    PERMANENT,
    RISKY_ADDRESS,
    SELECT_ALL,
    WHY_ALWAYS,
    WHY_ORDINARY,
    WHY_PERMISSION,
    WHY_PICK,
    WHY_SEND,
    WHY_THEN,
    WHY_UNKNOWN,
)


class Gate:
    def grant(self, ask: Ask) -> None:
        """The person said yes to `ask`, which was `self.asked` after a run. A new yes also settles a control whose
        last press had no confirmed result."""
        self.unsettled.pop(ask.key, None)
        if ask.tier == SEND and not ask.again:
            self.sends.add(ask.site)
        elif ask.tier == ORDINARY and not ask.again:
            self.ordinary.add(ask.site)
        else:
            self.permits.add(ask)

    def _permitted(self, ask: Ask) -> bool:
        """Has the person allowed this press? A yes for one press is used up here."""
        if ask in self.permits:
            self.permits.discard(ask)
            return True
        if ask.tier == ORDINARY:
            return ask.site in self.ordinary
        return ask.tier == SEND and (ask.site in self.sends or ask.key in self.allowed)

    def _refuse(self, ask: Ask, **detail: Any) -> None:
        self.asked = ask
        if ask.leads:
            detail["leads_to"] = ask.leads[:200]
        raise Stop("needs_permission", control=ask.name, asked=ask.tier, site=ask.site, **detail)

    def preflight(self, program: dict) -> list[dict]:
        """What a program gets wrong before anything is pressed: a control that may not be undoable without "then",
        or a control that selects every row. Only names written out in the program can be judged here; the same rules
        are applied again to the control that is really found."""
        faults: list[dict] = []
        self.written_sends = []

        def written(target: Any) -> str | None:
            if isinstance(target, str):
                return None if re.fullmatch(r"e\d+", target) or "$" in target else target
            if isinstance(target, dict):
                return next(
                    (
                        target[k]
                        for k in ("name", "text", "label")
                        if isinstance(target.get(k), str) and "$" not in target[k]
                    ),
                    None,
                )
            return None

        def walk(steps: Any, path: list[str], confirmed: bool) -> None:
            if not isinstance(steps, list):
                return
            for number, step in enumerate(steps, 1):
                if not isinstance(step, dict):
                    continue
                verb = next((v for v in VERBS if v in step), None)
                at = path + [f"{number}.{verb}"]
                if verb in ("click", "check"):
                    name = written(step[verb])
                    if name and SELECT_ALL.search(name):
                        faults.append(
                            {
                                "at": " > ".join(at),
                                "reason": "needs_pick",
                                "control": name,
                                "why": WHY_PICK,
                            }
                        )
                    elif verb == "click" and name and tier_of(name):
                        if tier_of(name) == SEND:
                            self.written_sends.append(norm(name))
                        if "then" not in step and not confirmed:
                            faults.append(
                                {
                                    "at": " > ".join(at),
                                    "reason": "needs_then",
                                    "control": name,
                                    "why": WHY_THEN,
                                }
                            )
                elif (
                    verb == "goto"
                    and isinstance(step["goto"], str)
                    and "$" not in step["goto"]
                    and RISKY_ADDRESS.search(step["goto"])
                ):
                    if "then" not in step and not confirmed:
                        faults.append(
                            {
                                "at": " > ".join(at),
                                "reason": "needs_then",
                                "control": step["goto"],
                                "why": WHY_THEN,
                            }
                        )
                elif verb in ("each", "record"):
                    walk(step.get("do"), at, confirmed)
                elif verb == "remove":
                    walk(step.get("how"), at, True)

        walk(program.get("steps"), [], False)
        return faults

    def _gate(self, spot: dict, step: dict, scope: dict) -> Ask | None:
        """Decide whether this control may be pressed now. `spot` is what the surface says about it (`about`), or
        `about_address`. The answer is None for what is not asked about. Otherwise it may be pressed once: the
        person's yes came from outside the program. When it may not be undoable, "then" says how the result will be told."""
        name, tier, final = judge(spot)
        address = spot.get("address", False)
        test = step.get("then")
        if test is not None and not isinstance(test, dict):
            raise Stop(
                "bad_step", why='"then" on an action is one condition, written as for "expect"'
            )
        if not address:
            if SELECT_ALL.search(name) and not self.picking:
                raise Stop("needs_pick", control=name, why=WHY_PICK)
            if ON_SELECTED.search(name):
                self._only_mine(spot, name)
        near = plain(spot.get("near"))[:160]
        ask = Ask(
            spot["site"],
            name,
            tier or ALWAYS,
            spot.get("target") or near,
            near,
            plain(spot.get("leads")),
            final,
        )
        removing = self.removing is not None and not address
        if (
            removing
        ):  # Whatever the button is called: "Yes" under "this can't be undone" is not pressed.
            self._asks_for_ever(spot, ask)
        if tier is None:
            if test is not None:
                self.holds(
                    test, scope
                )  # A condition that can't be read is found before the press, not after it.
            return None
        if ask.key in self.unsettled:
            self.asked = replace(ask, again=True)
            raise Stop("effect_unknown", control=name, state="result_unknown", pressed_before=True,
                       why="This control or address was used once in this session and its result was never confirmed (chưa xác định kết "
                           "quả). It is not used again until the person has looked and said so.")  # fmt: skip
        if removing and PERMANENT.search(name):
            self._refuse(
                ask,
                remove=[self.removing["key"]],
                lacking=["(b) the control itself says it can't be undone"],
                why=WHY_PERMISSION,
            )
        if int(step.get("count", 1)) != 1:
            raise Stop(
                "bad_step",
                why="a yes is good for one press, so a control is pressed once, not several times",
            )
        if removing and self._part_of_removal(spot):
            self.last_risky = ask
            return ask
        if test is None and final:
            raise Stop("needs_then", control=name, why=WHY_THEN)
        if test is not None and self.holds(test, scope)[0]:
            raise Stop("needs_then", control=name, already_true=True,
                           why='"then" is already true before the control is pressed, so it could not tell whether the press worked. Either this '
                               "was done before (then do not press again), or the condition is too loose: give one that only the press makes true.")  # fmt: skip
        if not self._permitted(ask):
            self._refuse(
                ask,
                proposed_in_program=ask.key[1] in self.proposed,
                why={SEND: WHY_SEND, ORDINARY: WHY_ORDINARY}.get(tier, WHY_ALWAYS),
            )
        self.last_risky = ask
        return ask

    def _unchanged(self, before: dict, question: str, *args: Any) -> None:
        """Right before the press: is it still the control that the person was asked about?"""
        now = self.page.ask(question, *args)
        same = ("target", "name", "near", "site", "dialog", "popup", "commits", "choice")
        if not now or any(now.get(k) != before.get(k) for k in same):
            raise Stop("covered", control=before.get("name"),
                       why="The page changed this control between the check and the press, so it was not pressed. Look again.")  # fmt: skip

    def _after(self, step: dict, scope: dict, risky: Ask | None) -> None:
        """Check "then" right after the press. For a control that may not be undoable, a result that does not show is
        no reason to press again: it stays unknown until a person has looked."""
        if "then" not in step:
            return
        test, deadline, why, undecided = (
            step["then"],
            time.perf_counter() + float(step.get("timeout", self.timeout)),
            "",
            False,
        )
        try:
            while True:
                ok, why, undecided = self.weigh(test, scope)
                if ok:
                    return
                if time.perf_counter() > deadline:
                    break
                time.sleep(self.POLL)
        except SurfaceError as error:
            if not (risky and risky.final):
                raise
            why = str(error)
        if not (risky and risky.final):
            raise Stop(
                "expect_failed",
                expected=fill_in(test, scope),
                but=why,
                **({"fault": self.FAULT} if undecided else {}),
            )
        self.unsettled[risky.key] = {"expected": fill_in(test, scope), "at": time.time()}
        raise Stop(
            "effect_unknown",
            control=risky.name,
            state="result_unknown",
            pressed=True,
            expected=fill_in(test, scope),
            but=why,
            why=WHY_UNKNOWN,
        )

    def _only_mine(self, spot: dict, name: str) -> None:
        """A control that acts on the selected rows is pressed only when this session selected every one of them itself."""
        boxes = self.page.ask("ticked", spot.get("ref")) or []
        foreign = [
            b
            for b in boxes
            if b["ref"] not in self.ticked and not SELECT_ALL.search(b.get("name") or "")
        ]
        if foreign:
            raise Stop("needs_pick", control=name, selected_now=len(boxes), not_selected_by_this_program=len(foreign),
                       examples=[b.get("name") for b in foreign[:3]],
                       why="Rows are selected that this program did not select itself, so this control would act on more than the program "
                           'named. Use "pick" with the identifiers of the rows you want: it clears the others and reads the list back.')  # fmt: skip

    def _asks_for_ever(self, spot: dict, ask: Ask) -> None:
        """While a row from the ledger is being taken out: a dialog that opened for it and says the step can't be undone
        is left for the person, whatever its buttons are called."""
        doing, layer = self.removing, spot.get("layer")
        if layer and layer != doing["layer"]:
            answer = self.page.ask(
                "read", {"rows": {"ref": layer}, "fields": {"said": {"get": "raw"}}}
            )
            said = norm(answer["rows"][0]["said"]) if answer.get("ok") and answer["rows"] else ""
            if PERMANENT.search(said):
                self._refuse(
                    ask,
                    remove=[doing["key"]],
                    lacking=[f"(b) the page says this can't be undone: {said[:120]!r}"],
                    why=WHY_PERMISSION,
                )

    def _part_of_removal(self, spot: dict) -> bool:
        """The row's own control, and the dialog that opened to confirm, belong to taking that row out."""
        doing, layer = self.removing, spot.get("layer")
        return bool(
            self.page.ask("within", doing["row"], spot.get("ref"))
            or (layer and layer != doing["layer"])
        )
