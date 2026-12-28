"""Types any text on Linux with X11.

A keyboard layout has no key for most Vietnamese letters, so spare keys are given those letters.
Apps need a moment to notice, and they lose letters that are pressed too early. So all the letters
of a text get their keys first, then there is one pause, and then the whole text is typed.
"""

from __future__ import annotations

import itertools
import time

from Xlib import X
from Xlib.display import Display
from Xlib.ext import xtest

NOTICE_SECONDS = 0.2
FIRST_KEY = 8


def keysym(char: str) -> int:
    code = ord(char)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 | code


class X11Typer:
    def __init__(self):
        self._display = Display()
        self._shift = self._display.keysym_to_keycode(0xFFE1)
        rows = self._display.get_keyboard_mapping(FIRST_KEY, 256 - FIRST_KEY)
        self._width = len(rows[0])
        self._known: dict[int, tuple[int, bool]] = {}
        self._spare = []
        for key, row in enumerate(rows, FIRST_KEY):
            if not any(row):
                self._spare.append(key)
            for shifted in (False, True):
                self._known.setdefault(row[shifted], (key, shifted))
        self._lent: dict[int, int] = {}
        """Letter to spare key, oldest first."""

    def type(self, text: str, pause: float) -> None:
        for part in self._parts(text):
            self._lend({keysym(c) for c in part})
            for char in part:
                self._tap(keysym(char))
                time.sleep(pause)

    def _parts(self, text: str) -> list[str]:
        """Split so that no part needs more keys than there are spare ones."""
        parts, needed = [""], set()
        for char in text:
            if keysym(char) not in self._known:
                if len(needed | {char}) > len(self._spare):
                    parts.append("")
                    needed = set()
                needed.add(char)
            parts[-1] += char
        return parts

    def _lend(self, symbols: set[int]) -> None:
        new = [s for s in sorted(symbols) if s not in self._known and s not in self._lent]
        if not new:
            return
        free = [k for k in self._spare if k not in self._lent.values()]
        old = [s for s in self._lent if s not in symbols]
        if len(new) > len(free):
            time.sleep(NOTICE_SECONDS)  # Let apps finish with the keys that are about to change.
        for symbol in new:
            key = free.pop() if free else self._lent.pop(old.pop(0))
            self._assign(key, symbol)
            self._lent[symbol] = key
        self._display.sync()
        time.sleep(NOTICE_SECONDS)

    def _assign(self, key: int, symbol: int) -> None:
        # The same letter with and without shift, so that caps lock can't change it.
        row = list(itertools.islice(itertools.chain([symbol, symbol], itertools.repeat(0)),
                                    self._width))  # fmt: skip
        self._display.change_keyboard_mapping(key, [row])

    def _tap(self, symbol: int) -> None:
        key, shifted = self._known.get(symbol) or (self._lent[symbol], False)
        if shifted:
            xtest.fake_input(self._display, X.KeyPress, self._shift)
        xtest.fake_input(self._display, X.KeyPress, key)
        xtest.fake_input(self._display, X.KeyRelease, key)
        if shifted:
            xtest.fake_input(self._display, X.KeyRelease, self._shift)
        self._display.sync()

    def close(self) -> None:
        for key in self._lent.values():
            self._assign(key, 0)
        self._display.sync()
        self._display.close()
