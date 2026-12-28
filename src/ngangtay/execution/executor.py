"""Fast path 1: run several actions from one model turn, and stop when the screen surprises us."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image

from ..core import ActionError, Computer
from ..perception.screen import SAME, anchor_box, compare, gray, settle, similarity, thumbnail
from ..safety.rules import risk
from .actions import validate


@dataclass
class Step:
    """One action that ran, with what the screen looked like just before it."""

    name: str
    args: dict[str, Any]
    anchors: dict[str, np.ndarray] = field(default_factory=dict)
    """The patch around each target ('at', and 'from' for a drag)."""
    before: np.ndarray | None = None
    hands: float = 0.0
    """Seconds spent on the mouse and keyboard."""
    settling: float = 0.0
    """Seconds spent waiting for the screen to react and stop changing."""


@dataclass
class Report:
    lines: list[str]
    image: Image.Image
    done: int
    total: int
    seconds: float

    @property
    def complete(self) -> bool:
        return self.done == self.total


def targets(args: dict[str, Any]) -> list[str]:
    return [key for key in ("from", "at") if key in args]


def cut(screen: np.ndarray, point: tuple[int, int]) -> np.ndarray:
    x0, y0, x1, y1 = anchor_box(point, (screen.shape[1], screen.shape[0]))
    return screen[y0:y1, x0:x1]


class Executor:
    def __init__(self, computer: Computer, allow: Callable[[str], bool] = lambda why: False):
        self.computer = computer
        self.allow = allow
        self.history: list[Step] = []
        self._seen: Image.Image | None = None
        """The last full screenshot the model was given."""

    def look(self) -> Image.Image:
        self._seen = self.computer.screenshot()
        return self._seen

    def run(self, actions: list[Any]) -> Report:
        """Run a batch. Nothing runs unless every action in it is well formed."""
        started = time.monotonic()
        checked = [validate(action, self.computer.size) for action in actions]
        unseen = [bool(action.get("unseen")) for action in actions]
        lines, done = [], 0
        for i, (name, args) in enumerate(checked):
            now = self.computer.screenshot()
            # Scrolling does no harm, and moving the page is what it is for.
            problem = None if unseen[i] or name == "scroll" else self._surprise(now, args)
            if problem:
                lines.append(f"{i + 1}. {name}: not run. {problem}")
                break
            try:
                lines.append(f"{i + 1}. {name}: {self.step(name, args, now)}")
            except ActionError as error:
                lines.append(f"{i + 1}. {name}: failed. {error}")
                break
            done += 1
        if done < len(checked):
            lines.append(f"Stopped after {done} of {len(checked)} actions.")
        return Report(lines, self.look(), done, len(checked), time.monotonic() - started)

    def _surprise(self, now: Image.Image, args: dict[str, Any]) -> str | None:
        """The model aimed at what it last saw. Don't click if that is no longer there."""
        if not targets(args):
            return None
        if self._seen is None:
            return "Look at the screen first."
        seen, current = gray(self._seen), gray(now)
        for key in targets(args):
            if similarity(cut(seen, args[key]), cut(current, args[key])) < SAME:
                return f"The screen around {list(args[key])} has changed since you last saw it."
        return None

    def step(self, name: str, args: dict[str, Any], now: Image.Image) -> str:
        """Run one checked action and say what it did."""
        why = risk(name, args)
        if why and not self.allow(why):
            raise ActionError(f"Blocked because it {why}. Ask the person to do this step.")
        screen = gray(now)
        started = time.monotonic()
        note = self.computer.perform(name, args)
        acted = time.monotonic()
        after = settle(self.computer.screenshot, now)
        self.history.append(
            Step(
                name,
                args,
                {key: cut(screen, args[key]).copy() for key in targets(args)},
                thumbnail(now),
                acted - started,
                time.monotonic() - acted,
            )
        )
        change = compare(now, after)
        if change.visible:
            result = f"done, screen changed inside {list(change.box)}"
        else:
            result = "done, but nothing visible changed"
        return f"{result}. {note}" if note else result
