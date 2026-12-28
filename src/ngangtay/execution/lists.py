"""Lists: choose exactly these rows, write down what was put in, take out only that.
A part of `execution.program.Engine`."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from typing import Any

from ..safety.tiers import BOXES
from ..safety.words import (
    HIDDEN,
    NO_ATTEMPTS,
    NOT_HIDDEN,
    SHOWN,
)
from .values import Stop, fill_in, norm, show


class Lists:
    PROOF_AGE = 120.0
    """For how many seconds what "prove" read about a container counts."""

    def _rows(self, reader: dict, timeout: float | None = None) -> list[dict]:
        """Read rows as a step of a program. A container ("within") that is not on the page yet is waited for: a list that
        has not been drawn must never read as a list without rows."""
        deadline = time.perf_counter() + (self.timeout if timeout is None else timeout)
        while True:
            answer = self.page.ask("read", reader)
            if answer["ok"]:
                return answer["rows"]
            if answer.get("stale"):
                raise Stop(
                    "stale_ref",
                    why='The element that "within" names by its ref no longer exists. Look again.',
                )
            if not answer.get("container"):
                raise Stop("bad_reader", why=answer["why"])
            if time.perf_counter() > deadline:
                self._no_container(answer["container"], reader=reader.get("rows", "fields"))
            time.sleep(self.POLL)

    def _whole(self, rows: Any, declared: Any, what: str) -> str | None:
        """A list with more pages is read only when the program says that what is on screen is all of it."""
        deadline = time.perf_counter() + 1.0
        while isinstance(
            sign := self.page.ask("paged", rows), dict
        ):  # The list was just read, and now its container is not there.
            if time.perf_counter() > deadline:
                raise Stop("not_found", container=rows.get("within") if isinstance(rows, dict) else None, container_matches=0,
                           why=f'{what}: the container of the list went away while the list was being read ({sign["open"]}). '
                               "Nothing was done with what was read.")  # fmt: skip
            time.sleep(self.POLL)
        if sign and declared is not True:
            raise Stop("incomplete_list", sign=sign,
                       why=f"{what} reads a list that has more pages ({sign}). Rows on the other pages would be missed or made twice. "
                           'Show every row first (a "show all" control, or a search that narrows the list), then add "complete": true.')  # fmt: skip
        return sign

    def _pick(self, step: dict, scope: dict) -> None:
        """Select exactly the wanted rows of a list, and read the list back before anything acts on the selection."""
        spec = fill_in(step["pick"], scope)
        want, by = fill_in(step.get("want"), scope), step.get("by", "id")
        if (
            not isinstance(spec, dict)
            or "rows" not in spec
            or "key" not in spec
            or by not in ("id", "text")
            or not (want == "all" or isinstance(want, list))
        ):
            raise Stop("bad_step", why='"pick" takes {"rows": T, "key": field, "box": T inside a row (default: its checkbox), "complete": true if the '
                       'list has pages}, with "want": [identifiers] or "all", and "by": "id" (default) or "text"')  # fmt: skip
        box = spec.get("box", {"css": "input[type=checkbox]"})
        box = {"css": box} if isinstance(box, str) else box
        fields = {"key": spec["key"], "on": {**box, "get": "checked"}, "box": {**box, "get": "ref"}}
        timeout = float(step.get("timeout", self.timeout))

        def listed() -> list[dict]:
            rows = self._rows({"rows": spec["rows"], "fields": fields}, timeout)
            for row in rows:
                row["key"] = "" if row["key"] is None else norm(show(row["key"]))
            return rows

        self.settle(0.15, min(timeout, 3.0))
        rows = self._until(listed, bool, timeout)
        self._whole(spec["rows"], spec.get("complete"), '"pick"')
        keys = [row["key"] for row in rows]
        if by == "id":  # An identifier is what only one row has.
            twice = sorted({k for k in keys if keys.count(k) > 1})
            if twice or not all(keys):
                raise Stop("pick_mismatch", nothing_selected=True, not_identifiers=twice[:5] or ["a row has no key"],
                           why='"key" does not read a different identifier for every row, so rows can\'t be told apart by it. '
                               'Read an id attribute, or use "by": "text".')  # fmt: skip
        if want == "all":
            chosen = list(range(len(rows)))
        else:
            wanted = list(dict.fromkeys(norm(show(w)) for w in want))
            fits = {w: [i for i, k in enumerate(keys) if k == w] for w in wanted}
            missing = [w for w in wanted if not fits[w]]
            several = [{"want": w, "rows": len(fits[w])} for w in wanted if len(fits[w]) > 1]
            if missing or several:
                raise Stop("pick_mismatch", nothing_selected=True, missing=missing[:10], fits_several_rows=several[:10], rows_in_list=len(rows),
                           why="Not every wanted row was found exactly once, so nothing was selected. Between two rows that fit, the machine "
                               "does not choose: use an identifier that only one row has.")  # fmt: skip
            chosen = [fits[w][0] for w in wanted]
        aim_at = set(chosen)
        self.picking = True
        try:
            self._ask_for_all(rows, aim_at, step, scope)
            for i, row in enumerate(rows):
                if row["on"] is None or row["box"] is None:
                    if i in aim_at:
                        raise Stop(
                            "bad_reader",
                            why=f'the row {row["key"]!r} has no box to select it by; say where it is with "box"',
                        )
                    continue
                if bool(row["on"]) != (i in aim_at):
                    self._check(
                        {"check" if i in aim_at else "uncheck": {"ref": row["box"]}},
                        scope,
                        want=i in aim_at,
                    )
        finally:
            self.picking = False
            self.agreed = set()
        again = listed()
        on_now, should = (
            Counter(row["key"] for row in again if row["on"]),
            Counter(keys[i] for i in chosen),
        )
        if on_now != should or len(again) != len(rows):
            raise Stop("pick_mismatch", extra=sorted((on_now - should).elements())[:10], missing=sorted((should - on_now).elements())[:10],
                       why="After selecting, the list does not hold exactly the wanted rows. Nothing was done with the selection.")  # fmt: skip
        self.ticked.update(row["box"] for row in again if row["on"] and row["box"])
        self.picked = [keys[i] for i in chosen]
        self.notes.append({"pick": len(chosen), "of": len(rows)})

    def _ask_for_all(self, rows: list[dict], aim_at: set[int], step: dict, scope: dict) -> None:
        """One question for the whole selection. It names the rows, and the yes is for exactly these boxes."""
        change = [i for i, row in enumerate(rows) if row["box"] and row["on"] is not None and bool(row["on"]) != (i in aim_at)]  # fmt: skip
        about = [self.page.ask("tell", rows[i]["box"]) or {} for i in change]
        if not change or any(a.get("role") not in BOXES or not a.get("target") for a in about):
            return  # Nothing to do, or no plain boxes: then every press goes through the gate by itself.
        on = [rows[i]["key"] for i in change if i in aim_at]
        off = [rows[i]["key"] for i in change if i not in aim_at]
        does = f"Select (chọn) {len(on)}: {', '.join(on)}" + (f"; clear (bỏ chọn) {len(off)}: {', '.join(off)}" if off else "")  # fmt: skip
        whole = json.dumps([[a["target"], i in aim_at] for a, i in zip(about, change, strict=True)])
        step = {k: v for k, v in step.items() if k != "then"}
        self._gate({**about[0], "does": does, "target": whole, "near": "", "ref": None}, step, scope)  # fmt: skip
        self.agreed = {a["target"] for a in about}

    def _list(self, spec: Any, what: str) -> dict[str, dict]:
        """The rows of a list by identifier. Two rows with one identifier means the key is not an identifier."""
        if not isinstance(spec, dict) or "rows" not in spec or "key" not in spec:
            raise Stop("bad_step", why=f'{what} needs a list: {{"rows": T, "key": field that reads each row\'s identifier, "fields": {{...}}, '
                       '"complete": true if it has pages}')  # fmt: skip
        read = self._rows(
            {
                "rows": spec["rows"],
                "fields": {**spec.get("fields", {}), "_key": spec["key"], "_text": {"get": "text"}},
            }
        )
        self._whole(spec["rows"], spec.get("complete"), what)
        rows: dict[str, dict] = {}
        for number, row in enumerate(read, 1):
            raw = row.pop("_key", None)
            key = "" if raw is None else norm(show(raw))
            if not key:
                raise Stop(
                    "bad_reader",
                    why=f'{what}: row {number} of the list has no identifier; "key" must read one for every row',
                )
            if key in rows:
                raise Stop(
                    "ambiguous",
                    why=f"{what}: two rows share the identifier {key!r}. Read something only one row has, such as an id attribute.",
                )
            rows[key] = row
        return rows

    @staticmethod
    def _mark(row: dict, spec: dict) -> str:
        """A fingerprint of what a row holds: the fields of its reader, or its whole text when the reader names none."""
        held = {f: row.get(f) for f in spec.get("fields", {})} or {"_text": row.get("_text")}
        return hashlib.sha256(
            json.dumps(held, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]

    def _steady(self, spec: Any, what: str, timeout: float) -> dict[str, dict]:
        """Read a list once it has stopped changing: a row that is still arriving must not look like a new one later."""
        self.settle(0.15, min(timeout, 3.0))
        rows = self._list(spec, what)
        deadline = time.perf_counter() + 1.0
        while time.perf_counter() < deadline:
            time.sleep(0.06)
            again = self._list(spec, what)
            if list(again) == list(rows):
                return again
            rows = again
        return rows

    def _until(self, read, done, seconds: float) -> list[dict]:
        deadline = time.perf_counter() + seconds
        while True:
            have = read()
            if done(have) or time.perf_counter() > deadline:
                return have
            time.sleep(self.POLL)

    def _record(self, step: dict, scope: dict) -> None:
        """Write down which rows of a list appear through these steps. Only rows written down here, and only those that
        were picked from another list, can later be taken out again without asking."""
        name = norm(show(fill_in(step["record"], scope)))
        spec = fill_in(step.get("list"), scope)
        timeout = float(step.get("timeout", self.timeout))
        before = self._steady(spec, '"record"', timeout)
        self.picked = None
        self.block(step.get("do", []), scope)
        picked, self.picked = self.picked, None
        after = self._steady(spec, '"record"', timeout)
        if picked is not None:  # Rows that were picked elsewhere take a moment to arrive here.
            after = self._until(
                lambda: self._list(spec, '"record"'),
                lambda rows: len(rows) - len(before) >= len(picked),
                timeout,
            )
        new = [key for key in after if key not in before]
        if picked is not None and len(new) != len(picked):
            raise Stop(
                "pick_mismatch",
                picked=len(picked),
                appeared=len(new),
                new_rows=new[:10],
                why="The rows that appeared in the list are not as many as were picked. Look before doing anything else.",
            )
        book = self.ledger.setdefault(name, {"items": {}})
        book["list"] = spec
        for key in new:
            book["items"][key] = {"mark": self._mark(after[key], spec), "at": time.time(), "from": picked,
                                  "origin": "linked" if picked is not None else "made"}  # fmt: skip
        self.notes.append(
            {
                "record": name,
                "appeared": new[:50],
                "how": "picked from another list" if picked is not None else "made here",
            }
        )

    def _evidence(self, spec: Any) -> dict:
        """What the page itself says about a container: the text that shows it is hidden or a draft, and the text that
        shows how often it was attempted."""
        if not isinstance(spec, dict) or "state" not in spec or "attempts" not in spec:
            raise Stop("bad_step", why='proof is {"state": field that reads where the page says hidden or draft, '
                       '"attempts": field that reads where the page says how often it was attempted}')  # fmt: skip
        row = self._rows({"fields": {"state": spec["state"], "attempts": spec["attempts"]}})[0]
        return {"state": row["state"], "attempts": row["attempts"]}

    @staticmethod
    def _judge(evidence: dict) -> list[str]:
        """Does the evidence say: hidden or draft, and never attempted? The words that count are fixed here, not chosen by the program."""
        lacking = []
        state, attempts = evidence.get("state"), evidence.get("attempts")
        text = norm(state) if isinstance(state, str) else ""
        if not text:
            lacking.append(
                "(a) no text read from the page shows that the container is hidden or a draft"
            )
        elif (
            NOT_HIDDEN.search(text)
            or not HIDDEN.search(text)
            or SHOWN.search(HIDDEN.sub(" ", text))
        ):
            lacking.append(f"(a) the container does not read as hidden or draft: {text[:60]!r}")
        text = norm(attempts) if isinstance(attempts, str) else ""
        numbers = re.findall(r"\d+", text)
        if not text:
            lacking.append("(a) no text read from the page shows how often it was attempted")
        elif not (
            (len(numbers) == 1 and int(numbers[0]) == 0)
            or (not numbers and NO_ATTEMPTS.search(text))
        ):
            lacking.append(f"(a) it does not read as never attempted: {text[:60]!r}")
        return lacking

    def _prove(self, step: dict, scope: dict) -> None:
        """Read the evidence about a container on the page where it shows, for a "remove" later in the same run."""
        name = norm(show(fill_in(step["prove"], scope)))
        found = self._evidence(
            fill_in({k: v for k, v in step.items() if k in ("state", "attempts")}, scope)
        )
        self.proofs[name] = {**found, "run": self.runs, "at": time.time()}

    def _remove(self, step: dict, scope: dict) -> None:
        """Take rows out of a list without asking, but only rows this session put there and only while that is safe:
        (a) the container reads as hidden or draft and as never attempted, (b) the rows were linked in from another list
        and the page does not say the step can't be undone, (c) each identifier is in this session's ledger, (d) each row
        still holds what it held when it came in. Anything else is for the person, asked once."""
        name = norm(show(fill_in(step["remove"], scope)))
        keys = fill_in(step.get("keys"), scope)
        if not isinstance(keys, list) or not keys or not isinstance(step.get("how"), list):
            raise Stop("bad_step", why='"remove" takes the name given to "record", "keys": [identifiers], "how": [the steps that take one row out; '
                       '$item is that row, $item._ref its ref], and "proof" (or an earlier "prove" in the same run)')  # fmt: skip
        keys = list(dict.fromkeys(norm(show(k)) for k in keys))
        timeout = float(step.get("timeout", self.timeout))
        book, lacking = self.ledger.get(name), []
        items = book["items"] if book else {}
        if book is None:
            lacking.append(f'(c) nothing was recorded under "{name}" in this session')
        else:
            foreign = [k for k in keys if k not in items]
            if foreign:
                lacking.append(f"(c) not put there by this session: {foreign[:5]}")
            made = [k for k in keys if k in items and items[k]["origin"] != "linked"]
            if made:
                lacking.append(
                    f"(b) made here, not linked in from another list, so taking them out would delete them: {made[:5]}"
                )
        kept = self.proofs.get(name)
        if "proof" in step:
            evidence = self._evidence(fill_in(step["proof"], scope))
        else:
            evidence = (
                kept
                if kept and kept["run"] == self.runs and time.time() - kept["at"] <= self.PROOF_AGE
                else {}
            )
        lacking += self._judge(evidence)
        if book is not None:
            rows = self._steady(book["list"], '"remove"', timeout)
            changed = [
                k
                for k in keys
                if k in items
                and k in rows
                and self._mark(rows[k], book["list"]) != items[k]["mark"]
            ]
            if changed:
                lacking.append(f"(d) changed since this session put them there: {changed[:5]}")
        why = ("These rows are not taken out without the person's yes: not every condition for doing it unasked holds. "
               "Finish what else can be done, then ask the person once, at the end, about all of them.")  # fmt: skip
        if lacking:
            raise Stop(
                "needs_permission", remove=keys[:20], lacking=lacking, nothing_removed=True, why=why
            )
        done, gone = [], []
        for key in keys:
            rows = self._list(book["list"], '"remove"')
            if key not in rows:
                gone.append(key)
                continue
            if self._mark(rows[key], book["list"]) != items[key]["mark"]:
                raise Stop(
                    "needs_permission",
                    remove=[key],
                    lacking=["(d) changed since this session put it there"],
                    removed=done,
                    why=why,
                )
            others = set(rows) - {key}
            layer = self.page.ask("layer")
            self.removing = {
                "row": rows[key]["_ref"],
                "layer": layer["ref"] if layer else None,
                "key": key,
            }
            self.last_risky = None
            self.path.append(f"item {key}")
            try:
                self.block(step["how"], {**scope, "item": {**rows[key], "key": key}})
            finally:
                self.removing = None
            self.path.pop()
            left = self._until(
                lambda: self._list(book["list"], '"remove"'),
                lambda now, key=key: key not in now,
                timeout,
            )
            if key in left or set(left) != others:
                if self.last_risky:
                    self.unsettled[self.last_risky.key] = {
                        "expected": f"{key} gone from the list",
                        "at": time.time(),
                    }
                raise Stop("effect_unknown", state="result_unknown", item=key, removed=done,
                           why="The steps that take this row out ran once, and afterwards the list does not read as expected: the row is "
                               "still there, or other rows changed. The result is not known (chưa xác định kết quả). Nothing is repeated. "
                               "Look before doing anything else.")  # fmt: skip
            items.pop(key)
            book.setdefault("removed", []).append(key)
            done.append(key)
            self.counts["removed"] += 1
        self.notes.append({"remove": name, "removed": done, "already_gone": gone})
