"""Checks mouse, keyboard, screen and skill replay on this computer, without any AI.

A script that is told where each button is does every task once and learns it. Then the skill runs
again with new values. The times show how fast the hands are, not how fast a model thinks.
"""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from ..core import Computer
from ..execution.executor import Executor
from ..execution.skills import Skill, SkillStore, replay
from .report import expert_estimate
from .serve import Result, Session
from .tasks import KINDS, Task, make
from .window import bring_to_front, locate


def _wait(condition: Callable[[], object], what: str, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise RuntimeError(f"Timed out waiting for {what}.")
        time.sleep(0.05)


class _Script:
    def __init__(self, executor: Executor, session: Session):
        self.executor, self.session = executor, session

    def at(self, key: str) -> list[int]:
        _wait(lambda: key in self.session.spots, f"{key!r} on the page")
        time.sleep(0.25)  # Let the page report where things are after the last change.
        x, y = self.session.spots[key]
        left, top, zoom = self._page()
        return [round(left + x * zoom), round(top + y * zoom)]

    def _page(self) -> tuple[float, float, float]:
        for _ in range(10):
            place = locate(self.executor.computer.screenshot(), self.session.width)
            if place:
                return place
            if not self.executor.computer.opens_pages:
                bring_to_front()
            time.sleep(0.5)
        raise RuntimeError(
            "The practice page opened, but it can't be seen on the main screen. Move it there, "
            "in front of other windows, and run this again."
        )

    def act(self, *actions: dict) -> None:
        self.executor.look()
        report = self.executor.run(list(actions))
        if not report.complete:
            raise RuntimeError("\n".join(report.lines))

    def click(self, key: str, do: str = "left_click") -> None:
        self.act({"do": do, "at": self.at(key)})

    def solve(self, task: Task) -> None:
        if task.kind == "form":
            batch = []
            for key in ("name", "email", "note"):
                batch += [{"do": "left_click", "at": self.at(key)},
                          {"do": "type", "text": task.values[key]}]  # fmt: skip
            self.act(*batch)
        elif task.kind == "invoice":
            code = task.values["code"]
            table = self.at("table")
            for _ in range(20):
                if abs(self.at(code)[1] - table[1]) < 130:
                    break
                down = self.at(code)[1] > table[1]
                self.act({"do": "scroll", "at": table, "direction": "down" if down else "up",
                          "amount": 2})  # fmt: skip
            self.click(code)
        elif task.kind == "board":
            self.act({"do": "drag", "from": self.at(task.values["card"]), "at": self.at("done")})
        elif task.kind == "rename":
            self.click("bao-cao.docx", "right_click")
            self.click("rename")
            self.act({"do": "type", "text": task.values["new"]}, {"do": "key", "text": "Return"})
        self.click("save")


def run(
    computer: Computer, browser: str | None = None, say: Callable[[str], None] = print
) -> list[dict]:
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        store = SkillStore(Path(folder))
        for kind in KINDS:
            # Only typed values can change between runs, so the other tasks repeat the same seed.
            for seed, learned in ((1, False), (2 if kind in ("form", "rename") else 1, True)):
                task = make(kind, seed)
                row = _one(computer, store, task, learned, browser)
                rows.append(row)
                say(
                    f"{kind:8} {'replay' if learned else 'first ':6} "
                    f"{'passed' if row['passed'] else 'FAILED'}  {row['seconds']:5.1f} s  "
                    f"(hands {row['hands']:.1f}, screen settling {row['settling']:.1f}, "
                    f"finding targets {row['seconds'] - row['hands'] - row['settling']:.1f}; "
                    f"browser opened in {row['opening']:.1f})  "
                    f"practised person, estimated: {row['expert']:.1f} s"
                )
    return rows


def _one(computer, store: SkillStore, task: Task, learned: bool, browser: str | None) -> dict:
    executor = Executor(computer)
    session = Session(task)
    opened = time.monotonic()
    if computer.opens_pages:
        window = None
        executor.run([{"do": "open", "text": session.url + "#selftest"}])
    else:
        window = session.open(browser, "#selftest")
    script = _Script(executor, session)
    try:
        script.at("start")
        opened = time.monotonic() - opened
        script.click("start")
        _wait(lambda: "save" in session.spots, "the task")
        executor.history.clear()
        if learned:
            skill = store.match(task.goal, task.values, computer)
            if skill is None:
                raise RuntimeError("The skill was not found again.")
            report = replay(executor, skill, task.values)
            if not report.complete:
                raise RuntimeError("\n".join(report.lines))
        else:
            script.solve(task)
            store.save(Skill.from_history(task.goal, task.values, executor.history, computer))
        result = session.wait(5) or Result(False, 0.0, 0)
        steps = [(s.name, s.args) for s in executor.history]
        return {
            "task": task.kind,
            "who": "selftest-replay" if learned else "selftest-first",
            "passed": result.passed,
            "seconds": result.seconds,
            "actions": result.actions,
            "opening": round(opened, 1),
            "hands": round(sum(s.hands for s in executor.history), 2),
            "settling": round(sum(s.settling for s in executor.history), 2),
            "expert": round(expert_estimate(steps), 1),
        }
    finally:
        session.close()
        if window:
            window.terminate()
            window.wait(10)
