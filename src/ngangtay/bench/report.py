"""Turns saved results into a table, with people as the yardstick."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import median
from typing import Any

HUMAN = "human"

# Seconds per operator in the Keystroke-Level Model (Card, Moran and Newell, 1980).
KEY, POINT, BUTTON, HOME, THINK = 0.28, 1.1, 0.1, 0.4, 1.35


def expert_estimate(steps: list[tuple[str, dict[str, Any]]]) -> float:
    """Predicted seconds for a practised person who doesn't need to read or search.

    Only pointing gets thinking time. Typing follows from the click before it, so it gets none.
    """
    total, on_mouse = 0.0, None
    for name, args in steps:
        keyboard = name in ("type", "key")
        if on_mouse is not None and on_mouse == keyboard:
            total += HOME
        on_mouse = not keyboard
        if name == "type":
            total += KEY * len(args["text"])
        elif name == "key":
            total += KEY * args["repeat"] * len(args["text"].split("+"))
        elif name == "drag":
            total += THINK + 2 * POINT + 2 * BUTTON
        else:
            clicks = {"double_click": 2, "triple_click": 3}.get(name, 1)
            total += THINK + POINT + 2 * BUTTON * clicks
    return total


def append(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def table(rows: list[dict[str, Any]]) -> str:
    """Times cover successful runs only. A fast wrong answer is not fast."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["task"], row["who"]), []).append(row)

    def time_of(task: str, who: str) -> float | None:
        good = [r["seconds"] for r in groups.get((task, who), []) if r["passed"]]
        return median(good) if good else None

    lines = [
        "| Task | Who | Passed | Median time | Median actions | Time vs. human |",
        "|---|---|---|---|---|---|",
    ]
    for (task, who), group in sorted(groups.items(), key=lambda g: (g[0][0], g[0][1] != HUMAN)):
        good = [r for r in group if r["passed"]]
        mine, human = time_of(task, who), time_of(task, HUMAN)
        lines.append(
            f"| {task} | {who} | {len(good)}/{len(group)} | "
            + (f"{mine:.1f} s | {median(r['actions'] for r in good):g} | " if good else "- | - | ")
            + (f"{mine / human:.2f}x |" if mine and human else "- |")
        )
    return "\n".join(lines)
