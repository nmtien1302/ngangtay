"""Conditions: what "expect" and "then" wait for. A part of `execution.program.Engine`."""

from __future__ import annotations

import time

from .values import Stop, fill_in


class Conditions:
    FAULT = 'the container named in "within" was never one element on this page'

    def holds(self, test: dict, scope: dict) -> tuple[bool, str]:
        """Is this condition met now, and if not, why?"""
        ok, why, _ = self.weigh(test, scope)
        return ok, why

    def weigh(self, test: dict, scope: dict) -> tuple[bool, str, bool]:
        """A test with its answer, the reason, and whether the question is still open. It is open when it is about
        something inside a container ("within") that has not been on the page: what is not there yet can't be told
        from what is gone. An open question is not answered yes, and neither is its opposite."""
        if "all" in test:
            for part in test["all"]:
                ok, why, undecided = self.weigh(part, scope)
                if not ok:
                    return ok, why, undecided
            return True, "", False
        if "any" in test:
            answers = [self.weigh(part, scope) for part in test["any"]]
            if any(a[0] for a in answers):
                return True, "", False
            return False, answers[-1][1] if answers else "empty any", any(a[2] for a in answers)
        if "not" in test:
            ok, why, undecided = self.weigh(test["not"], scope)
            return (False, why, True) if undecided else (not ok, "the opposite holds", False)
        answer = self.page.ask("test", fill_in(test, scope))
        if answer.get("bad"):
            raise Stop("bad_condition", why=answer["why"])
        if answer.get("lost") and not self._at_rest(answer):
            return (
                False,
                'the container named in "within" has just left the page, and the page has not come to rest yet',
                True,
            )
        return answer["ok"], answer.get("why", ""), bool(answer.get("open"))

    def _at_rest(self, answer: dict) -> bool:
        """A container that was there is missing. Is that final? A list that is being drawn again is missing for a moment
        too. It is taken as final once the page has come to rest: no question to its server open or just answered, and
        nothing drawn for CALM seconds (or the container seen missing for a second on a page that never stops drawing).
        After SERVER seconds of it missing, it is taken as final whatever the page does."""
        absent = answer.get("absent", 0) / 1000
        if absent >= self.SERVER:
            return True
        if self.page.waiting_for_server() or self.page.just_answered(self.NEW):
            return False
        calm = answer.get("quiet", 0) >= self.CALM * 1000 and answer.get("calm", True)
        return calm or absent >= 1.0

    def _expect(self, step: dict, scope: dict) -> None:
        test = step["expect"]
        deadline = time.perf_counter() + step.get("timeout", self.timeout)
        while True:
            ok, why, undecided = self.weigh(test, scope)
            if ok:
                return
            if time.perf_counter() > deadline:
                raise Stop(
                    "expect_failed",
                    expected=fill_in(test, scope),
                    but=why,
                    **({"fault": self.FAULT} if undecided else {}),
                )
            time.sleep(self.POLL)
