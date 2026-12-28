"""Fast path 2: repeat a task that already worked, with new values and no model call per step.

A skill is a list of steps. Each click remembers a picture of its target, and each key press
remembers the window it was meant for. On replay a step waits until that picture is on the screen,
follows it if it moved, and hands back to the model if it never shows up.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from ..core import ActionError, Computer, home_folder
from ..perception.screen import anchor_box, find, gray, same_place, thumbnail
from .executor import Executor, Report, Step, targets

VERSION = 1
SHORTEST_PART = 3
"""A shorter value is only recognised when it is the whole typed text."""


def default_folder() -> Path:
    return home_folder() / "skills"


def _encode(image: np.ndarray) -> str:
    return base64.b64encode(cv2.imencode(".png", image)[1].tobytes()).decode()


def _decode(text: str) -> np.ndarray:
    data = np.frombuffer(base64.b64decode(text), np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def split_text(text: str, values: dict[str, str]) -> list[dict[str, str]]:
    """Turn typed text into fixed parts {"text"} and slots {"value"}."""
    for name, value in values.items():
        if value and text == value:
            return [{"value": name}]
    parts: list[dict[str, str]] = [{"text": text}]
    for name, value in sorted(values.items(), key=lambda kv: -len(kv[1])):
        if len(value) < SHORTEST_PART:
            continue
        result = []
        for part in parts:
            pieces = part["text"].split(value) if "text" in part else []
            if len(pieces) < 2:
                result.append(part)
                continue
            for i, piece in enumerate(pieces):
                if i:
                    result.append({"value": name})
                if piece:
                    result.append({"text": piece})
        parts = result
    return parts


@dataclass
class Skill:
    goal: str
    size: tuple[int, int]
    scale: float
    fixed: dict[str, str]
    """Values that no step typed. A click may depend on them, so the skill only fits these."""
    slots: list[str]
    steps: list[dict[str, Any]]

    @classmethod
    def from_history(
        cls, goal: str, values: dict[str, str], history: list[Step], computer: Computer
    ) -> Skill:
        steps, used = [], set()
        for step in history:
            if step.name in ("wait", "move"):
                continue  # Replay waits for the target itself. See `_locate`.
            args = dict(step.args)
            if step.name == "type":
                args["text"] = split_text(args["text"], values)
                used |= {part["value"] for part in args["text"] if "value" in part}
            steps.append(
                {
                    "name": step.name,
                    "args": args,
                    "anchors": {k: _encode(v) for k, v in step.anchors.items()},
                    "before": _encode(step.before),
                }
            )
        if not steps:
            raise ActionError("There are no actions to remember.")
        fixed = {k: v for k, v in values.items() if k not in used}
        return cls(goal, computer.size, computer.scale, fixed, sorted(used), steps)

    def fits(self, goal: str, values: dict[str, str]) -> bool:
        return (
            _key(goal) == _key(self.goal)
            and set(values) == set(self.fixed) | set(self.slots)
            and all(values[k] == v for k, v in self.fixed.items())
        )

    def fill(self, index: int, values: dict[str, str]) -> dict[str, Any]:
        step = self.steps[index]
        args = {k: tuple(v) if k in ("at", "from") else v for k, v in step["args"].items()}
        if step["name"] == "type":
            args["text"] = "".join(p["text"] if "text" in p else values[p["value"]]
                                   for p in args["text"])  # fmt: skip
        return args


def _key(goal: str) -> str:
    return " ".join(goal.casefold().split())


class SkillStore:
    """One JSON file per skill, readable only by this user where the system supports that."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder or default_folder()

    def _path(self, skill: Skill) -> Path:
        # Slots are part of the identity too: the same goal can be called with other names.
        identity = [_key(skill.goal), list(skill.size), skill.fixed, skill.slots]
        text = json.dumps(identity, sort_keys=True, ensure_ascii=False)
        return self.folder / f"{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"

    def save(self, skill: Skill) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(skill)
        temporary = path.with_suffix(".tmp")
        data = {"version": VERSION, **vars(skill)}
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(path)
        return path

    def all(self) -> list[tuple[Path, Skill]]:
        found = []
        for path in sorted(self.folder.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.pop("version", None) == VERSION:
                found.append((path, Skill(**data)))
        return found

    def match(self, goal: str, values: dict[str, str], computer: Computer) -> Skill | None:
        """The skill for this task, preferably one learned on a screen of the same size."""
        fitting = [s for _, s in self.all() if s.fits(goal, values)]
        return min(fitting, key=lambda s: tuple(s.size) != tuple(computer.size), default=None)


def replay(
    executor: Executor,
    skill: Skill,
    values: dict[str, str],
    first: int = 0,
    patience: float = 5.0,
) -> Report:
    """Run a skill from step `first` (counted from 0) until it ends or a step doesn't fit."""
    if not 0 <= first < len(skill.steps):
        raise ActionError(f"This skill has steps 1 to {len(skill.steps)}.")
    started = time.monotonic()
    lines, done = [], first
    for index in range(first, len(skill.steps)):
        name = skill.steps[index]["name"]
        args = skill.fill(index, values)
        try:
            now = _locate(executor, skill, index, args, patience)
            if now is None:
                lines.append(f"{index + 1}. {name}: not run. The screen doesn't look as expected.")
                break
            lines.append(f"{index + 1}. {name}: {executor.step(name, args, now)}")
        except ActionError as error:
            lines.append(f"{index + 1}. {name}: failed. {error}")
            break
        done = index + 1
    total = len(skill.steps)
    return Report(lines, executor.look(), done, total, time.monotonic() - started)


def _locate(
    executor: Executor, skill: Skill, index: int, args: dict[str, Any], patience: float
) -> Image.Image | None:
    """Wait for the step's targets, point `args` at them, and return the screen, or None."""
    deadline = time.monotonic() + patience
    step, computer = skill.steps[index], executor.computer
    if step["name"] == "open":  # It doesn't depend on what is on the screen.
        return computer.screenshot()
    before = _decode(step["before"])
    rescaled = skill.scale != computer.scale
    goals = {
        key: _aim(_decode(step["anchors"][key]), args[key], skill, computer)
        for key in targets(args)
    }
    while True:
        now = computer.screenshot()
        if goals:
            screen = gray(now)
            corners = {
                k: find(patch, screen, corner, rescaled) for k, (patch, corner, _) in goals.items()
            }
            if all(corners.values()):
                for key, (x, y) in corners.items():
                    dx, dy = goals[key][2]
                    args[key] = (x + dx, y + dy)
                return now
        elif same_place(before, thumbnail(now)):
            return now
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.05)


def _aim(patch: np.ndarray, point: tuple[int, int], skill: Skill, computer: Computer):
    """The patch, where its corner should be, and where in it to click, on this screen's scale."""
    x0, y0, _, _ = anchor_box(point, skill.size)
    offset = (point[0] - x0, point[1] - y0)
    if tuple(skill.size) == tuple(computer.size) and skill.scale == computer.scale:
        return patch, (x0, y0), offset
    # Apps draw a button with the same number of real pixels on a larger screen, so only the
    # screenshot's own scale matters for its size. Its place is a guess that `find` corrects.
    zoom = computer.scale / skill.scale
    size = (max(round(patch.shape[1] * zoom), 1), max(round(patch.shape[0] * zoom), 1))
    patch = cv2.resize(patch, size, interpolation=cv2.INTER_AREA if zoom < 1 else cv2.INTER_CUBIC)
    x = round(point[0] * computer.size[0] / skill.size[0] - offset[0] * zoom)
    y = round(point[1] * computer.size[1] / skill.size[1] - offset[1] * zoom)
    return patch, (max(x, 0), max(y, 0)), (round(offset[0] * zoom), round(offset[1] * zoom))
