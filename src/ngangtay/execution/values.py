"""The values a program works with: texts, numbers, $variables, and the reason why a run stopped."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

VERBS = ("click", "fill", "select", "check", "uncheck", "press", "upload", "expect", "each", "goto",
         "pick", "record", "prove", "remove")  # fmt: skip
VAR = re.compile(r"\$\$|\$([A-Za-z_]\w*(?:\.\w+|\[\d+\])*)")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class Stop(Exception):
    """The program can't go on. `reason` is a fixed word, `detail` is for the model."""

    def __init__(self, reason: str, **detail: Any):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def norm(text: Any) -> str:
    return re.sub(
        r"[\u00a0\s]+", " ", unicodedata.normalize("NFC", "" if text is None else str(text))
    ).strip()


def show(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False)
        if isinstance(value, (list, dict))
        else str(value)
    )


def lookup(path: str, scope: dict[str, Any]) -> Any:
    parts = re.findall(r"\w+|\[\d+\]", path)
    if parts[0] not in scope:
        raise Stop(
            "bad_variable",
            why=f"${parts[0]} is not defined here; defined: {sorted(k for k in scope if not k.startswith('_'))}",
        )
    value = scope[parts[0]]
    for part in parts[1:]:
        try:
            if part.startswith("["):
                value = value[int(part[1:-1])]
            elif isinstance(value, dict):
                value = value[part]
            else:
                value = value[int(part)]
        except (KeyError, IndexError, ValueError, TypeError):
            raise Stop("bad_variable", why=f"${path}: no {part!r} in {show(value)[:120]}") from None
    return value


def fill_in(value: Any, scope: dict[str, Any]) -> Any:
    """Replace $name, $row.field and $list[0]. A string that is one variable keeps the value's type."""
    if isinstance(value, str):
        whole = VAR.fullmatch(value)
        if whole and whole.group(1):
            return lookup(whole.group(1), scope)
        return VAR.sub(lambda m: show(lookup(m.group(1), scope)) if m.group(1) else "$", value)
    if isinstance(value, list):
        return [fill_in(v, scope) for v in value]
    if isinstance(value, dict):
        return {k: fill_in(v, scope) for k, v in value.items()}
    return value


def same_number(want: str, got: Any) -> bool:
    """Does a field that tidies numbers hold the number that was typed? "0.5" may turn into "0,50 đ"."""
    try:
        number = float(want.replace(",", "."))
    except ValueError:
        return False
    found = re.findall(r"\d+(?:[.,]\d+)?", got) if isinstance(got, str) else []
    if len(found) != 1:  # No number, or several: can't tell which one is meant.
        return False
    sign = -1 if re.search(r"[-−]\s*" + re.escape(found[0]), got) else 1
    return abs(sign * float(found[0].replace(",", ".")) - number) < 1e-9
