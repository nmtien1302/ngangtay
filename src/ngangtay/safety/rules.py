"""Rules that hold back a few actions that are hard to undo.

These rules read only the action itself. They can't tell what a click will do, so they lower the
risk and don't remove it. Use a virtual machine for anything that matters.
"""

from __future__ import annotations

import re
from typing import Any

_RISKY_TEXT = [
    (re.compile(p, re.IGNORECASE), why)
    for p, why in [
        (r"\brm\s+-\w*[rf]", "deletes files"),
        (r"\b(del|erase|rd|rmdir)\s+/[sqf]\b", "deletes files"),
        (r"\bremove-item\b", "deletes files"),
        (r"\bformat\s+[a-z]:", "formats a disk"),
        (r"\b(mkfs|diskpart|dd\s+if=)", "changes a disk"),
        (r"\b(shutdown|reboot|restart-computer|stop-computer)\b", "turns the computer off"),
        (r"\breg\s+(add|delete)\b", "changes the Windows registry"),
        (r"\b(curl|wget|iwr|irm|invoke-webrequest)\b.*\|\s*(sh|bash|iex)\b", "runs a download"),
        (r"\b(sudo|runas)\b", "asks for administrator rights"),
        (r"\bdrop\s+(table|database)\b", "deletes a database"),
    ]
]

_RISKY_KEYS = {
    frozenset({"alt", "f4"}): "closes a window",
    frozenset({"shift", "delete"}): "deletes permanently",
    frozenset({"super", "r"}): "opens the Run box",
    frozenset({"ctrl", "alt", "delete"}): "opens the system menu",
    frozenset({"super", "l"}): "locks the computer",
}
_KEY_ALIASES = {"control": "ctrl", "win": "super", "cmd": "super", "meta": "super", "del": "delete"}


def risk(name: str, args: dict[str, Any]) -> str | None:
    """What makes this action hard to undo, or None."""
    text = args.get("text") or ""
    if name == "type":
        return next((why for pattern, why in _RISKY_TEXT if pattern.search(text)), None)
    if name == "key":
        keys = frozenset(_KEY_ALIASES.get(k, k) for k in text.lower().replace(" ", "").split("+"))
        return _RISKY_KEYS.get(keys)
    return None
