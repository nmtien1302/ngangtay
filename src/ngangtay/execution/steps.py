"""The steps that act on one control. Each one checks its own result. A part of `execution.program.Engine`."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from ..core import SurfaceError
from ..safety.tiers import about_address
from ..safety.words import (
    SELECT_ALL,
    WHY_PICK,
    WHY_UNKNOWN_ADDRESS,
)
from .values import Stop, fill_in, norm, same_number, show


class Steps:
    def _click(self, step: dict, scope: dict) -> None:
        spot, about = self._aim_to_press(fill_in(step["click"], scope), step)
        if spot:
            risky = self._gate(about, step, scope)
            if risky:
                self._unchanged(about, "about", spot["ref"], spot["x"], spot["y"])
            self.page.click(spot["x"], spot["y"], int(step.get("count", 1)))
            self._used(spot)
            self.counts["click"] += 1
            self._after(step, scope, risky)

    def _aim_to_press(self, target: Any, step: dict) -> tuple[dict | None, dict]:
        """Where to press, and what would really be pressed there, which the gate judges."""
        for _ in range(3):  # The page may draw the control again between the two questions.
            spot = self.aim(target, step.get("timeout", self.timeout), step.get("optional", False))
            if not spot:
                return None, {}
            about = self.page.ask("about", spot["ref"], spot["x"], spot["y"])
            if about:
                return spot, about
        raise Stop("covered", target=target, why="The page keeps drawing this control again.")

    def _tell(self, ref: str, target: Any) -> dict:
        if about := self.page.ask("tell", ref):
            return about
        raise Stop("stale_ref", target=target, why="The page drew this control again. Look again.")

    def _used(self, spot: dict) -> None:
        if spot.get("layer"):
            self.touched.add(spot["layer"])

    def _fill(self, step: dict, scope: dict) -> None:
        target = fill_in(step["fill"], scope)
        text = show(fill_in(step.get("text", ""), scope))
        spot = self.aim(target, step.get("timeout", self.timeout), step.get("optional", False))
        if not spot:
            return
        # Nobody is asked about filling in, so nothing is clicked for it: the field gets the cursor directly.
        state = self.page.ask("focusAll", spot["ref"])
        if not state["ok"]:
            raise Stop(
                "not_editable",
                target=target,
                why=state.get("why", "the cursor could not be put there"),
            )
        if text:
            self.page.insert(text)
        elif not state["empty"]:
            self.page.key("Delete")
        got = self.page.ask("valueOf", spot["ref"])
        if norm(got) != norm(text) and not same_number(text, got):
            raise Stop("fill_mismatch", target=target, wanted=text, field_now_holds=got)
        self._used(spot)
        self.counts["fill"] += 1

    def _select(self, step: dict, scope: dict) -> None:
        target = fill_in(step["select"], scope)
        spot = self.aim(target, step.get("timeout", self.timeout), step.get("optional", False))
        if not spot:
            return
        option = show(fill_in(step.get("option", ""), scope))
        risky = None
        if norm(self.page.ask("valueOf", spot["ref"])).lower() != norm(option).lower():
            about = self._tell(spot["ref"], target)
            does = f'Choose (chọn) "{option}" in "{spot["name"]}"'
            risky = self._gate({**about, "does": does}, step, scope)
            if risky:
                self._unchanged(about, "tell", spot["ref"])
        answer = self.page.ask("choose", spot["ref"], option)
        if not answer["ok"]:
            raise Stop(
                "select_failed", target=target, **{k: v for k, v in answer.items() if k != "ok"}
            )
        self._used(spot)
        self.counts["select"] += 1
        self._after(step, scope, risky)

    def _check(self, step: dict, scope: dict, want: bool = True) -> None:
        target = fill_in(step["check" if want else "uncheck"], scope)
        spot, about = self._aim_to_press(target, step)
        if not spot:
            return
        risky = None
        if SELECT_ALL.search(spot["name"] or "") and not self.picking:
            raise Stop("needs_pick", control=spot["name"], why=WHY_PICK)
        if self.page.ask("checked", spot["ref"]) != want:
            if (
                self.agreed and about.get("target") in self.agreed
            ):  # Part of a "pick" that was allowed as a whole.
                self.agreed.discard(about["target"])
            else:
                risky = self._gate(about, step, scope)
            if risky:
                self._unchanged(about, "about", spot["ref"], spot["x"], spot["y"])
            self.page.click(spot["x"], spot["y"])
            deadline = time.perf_counter() + 0.6
            while self.page.ask("checked", spot["ref"]) != want:
                if time.perf_counter() > deadline:
                    raise Stop(
                        "check_failed", target=target, why="The click did not change its state."
                    )
                time.sleep(self.POLL)
            self.counts["check"] += 1
        (self.ticked.add if want else self.ticked.discard)(spot["ref"])
        self._used(spot)
        self._after(step, scope, risky)

    def _uncheck(self, step: dict, scope: dict) -> None:
        self._check(step, scope, want=False)

    def _press(self, step: dict, scope: dict) -> None:
        combo = show(fill_in(step["press"], scope))
        # Only keys that type in a text field, or that move the view, are free. The surface says what the others may do.
        pressed = self.page.ask("keyPresses", combo)
        risky = self._gate(pressed, step, scope) if pressed else None
        if risky:
            self._unchanged(pressed, "keyPresses", combo)
        self.page.key(combo)
        self.counts["press"] += 1
        self._after(step, scope, risky)

    def _upload(self, step: dict, scope: dict) -> None:
        """Give a file input its file. Only files from the folder this session was started with can leave the computer."""
        target = fill_in(step["upload"], scope)
        names = fill_in(step.get("file", step.get("files")), scope)
        names = [names] if isinstance(names, str) else names
        if not names or not isinstance(names, list):
            raise Stop(
                "bad_step", why='"upload" needs "file": the name of a file in the files folder'
            )
        if not self.files:
            raise Stop(
                "bad_file", why="This session has no files folder, so nothing can be uploaded."
            )
        home = self.files.resolve()
        paths = []
        for name in names:
            path = (home / str(name)).resolve()
            if home not in path.parents or not path.is_file():
                raise Stop("bad_file", file=name, why=f"Only files inside {home} can be uploaded, and this one is not there.",
                           files_there=sorted(f.name for f in home.iterdir() if f.is_file())[:30])  # fmt: skip
            paths.append(str(path))
        deadline = time.perf_counter() + step.get("timeout", self.timeout)
        while True:
            spot = self.page.ask("fileBox", target)
            if spot["status"] == "ok":
                break
            if spot["status"] == "error":
                raise Stop("bad_target", target=target, why=spot["why"])
            if spot["status"] == "stale":
                raise Stop(
                    "stale_ref",
                    target=target,
                    why='The element that "within" names by its ref no longer exists. Look again.',
                )
            if time.perf_counter() > deadline:
                if spot["status"] == "container":
                    self._no_container(spot, target=target)
                if spot["status"] == "blocked":
                    raise Stop(
                        "blocked",
                        target=target,
                        by=spot["by"],
                        why="A dialog covers the file input.",
                    )
                raise Stop("not_found" if spot["status"] == "none" else "ambiguous", target=target, file_inputs_on_page=spot.get("file_inputs"),
                           why="The target must be one file input, or a part of the page that holds exactly one. "
                               "If the page has none yet, press the control that opens its upload form first.")  # fmt: skip
            time.sleep(self.POLL)
        if len(paths) > 1 and not spot["many"]:
            raise Stop("bad_step", why="This file input takes one file.")
        # A page can send a file off as soon as it has it. The yes is for this input and for what the files hold now.
        about = self._tell(spot["ref"], target)
        held = [hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths]
        shown = ", ".join(Path(path).name for path in paths)
        risky = self._gate(
            {**about, "does": f'Upload (tải lên) {shown} to "{spot["name"]}"',
             "target": json.dumps([about.get("target"), paths, held])},
            step, scope)  # fmt: skip
        if risky:
            self._unchanged(about, "tell", spot["ref"])
        self.page.set_files(spot["ref"], paths)
        got = self.page.ask("fileNames", spot["ref"])
        if sorted(got or []) != sorted(Path(path).name for path in paths):
            raise Stop(
                "upload_failed",
                target=target,
                wanted=[Path(path).name for path in paths],
                input_now_holds=got,
            )
        self.counts["upload"] += 1
        self._after(step, scope, risky)

    def _goto(self, step: dict, scope: dict) -> None:
        address = self.page.address_of(show(fill_in(step["goto"], scope)))
        risky = self._gate(about_address(address), step, scope)
        seconds = (
            float(step["timeout"]) if "timeout" in step else None
        )  # Without one: the page's own limits, 20 s each.
        try:
            note = self.page.goto(
                address, seconds, again=not (risky and risky.final), old_page=seconds
            )
        except SurfaceError as error:
            if not (risky and risky.final):
                raise
            # The address went off and what became of it is not known. Such an address is never opened a second time.
            self.unsettled[risky.key] = {
                "expected": fill_in(step.get("then"), scope),
                "at": time.time(),
            }
            raise Stop(
                "effect_unknown",
                control=address,
                state="result_unknown",
                pressed=True,
                but=str(error),
                why=WHY_UNKNOWN_ADDRESS,
            ) from None
        if note:
            self.loads.append({"address": address, **note})
        self._after(step, scope, risky)
