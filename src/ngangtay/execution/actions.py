"""Checks model-written actions before they reach a real mouse and keyboard."""

from __future__ import annotations

from typing import Any

from ..core import ActionError

CLICKS = {"left_click", "right_click", "middle_click", "double_click", "triple_click"}
MODIFIERS = {"shift", "ctrl", "alt", "super"}
NAMES = (*sorted(CLICKS), "drag", "move", "scroll", "type", "key", "wait", "open")
MAX_WAIT = 30

_FIELDS = {
    **{name: {"at", "hold"} for name in CLICKS},
    "drag": {"from", "at", "hold"},
    "move": {"at"},
    "scroll": {"at", "direction", "amount", "hold"},
    "type": {"text"},
    "open": {"text"},
    "key": {"text", "repeat"},
    "wait": {"seconds"},
}


def _point(args: dict, field: str, size: tuple[int, int]) -> tuple[int, int]:
    value = args.get(field)
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        raise ActionError(f"'{field}' must be [x, y]")
    x, y = round(value[0]), round(value[1])
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise ActionError(f"'{field}' {[x, y]} is outside the {size[0]}x{size[1]} screenshot")
    return x, y


def _number(args: dict, field: str, default: float, low: float, high: float) -> float:
    value = args.get(field, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ActionError(f"'{field}' must be a number from {low} to {high}")
    return value


def _hold(args: dict) -> list[str]:
    value = args.get("hold")
    if value is None:
        return []
    names = [part.strip().lower() for part in str(value).split("+")]
    if unknown := [n for n in names if n not in MODIFIERS]:
        raise ActionError(f"'hold' has unknown keys: {unknown}")
    return names


def validate(action: Any, size: tuple[int, int]) -> tuple[str, dict[str, Any]]:
    """Return the action's name and clean arguments, or raise ActionError."""
    if not isinstance(action, dict) or action.get("do") not in NAMES:
        raise ActionError(f"each action needs a 'do' that is one of: {', '.join(NAMES)}")
    name = action["do"]
    args = {k: v for k, v in action.items() if k not in ("do", "unseen")}
    if extra := set(args) - _FIELDS[name]:
        raise ActionError(f"{name} doesn't take {sorted(extra)}")
    clean: dict[str, Any] = {}
    if name in CLICKS or name in ("drag", "move", "scroll"):
        clean["at"] = _point(args, "at", size)
    if name in CLICKS or name in ("drag", "scroll"):
        clean["hold"] = _hold(args)
    if name == "drag":
        clean["from"] = _point(args, "from", size)
    elif name == "scroll":
        if args.get("direction") not in ("up", "down", "left", "right"):
            raise ActionError("'direction' must be up, down, left or right")
        clean["direction"] = args["direction"]
        clean["amount"] = round(_number(args, "amount", 5, 1, 100))
    elif name in ("type", "key", "open"):
        if not isinstance(args.get("text"), str) or not args["text"]:
            raise ActionError("'text' must be a non-empty string")
        clean["text"] = args["text"]
        if name == "key":
            clean["repeat"] = round(_number(args, "repeat", 1, 1, 100))
    elif name == "wait":
        clean["seconds"] = _number(args, "seconds", 1, 0, MAX_WAIT)
    return name, clean
