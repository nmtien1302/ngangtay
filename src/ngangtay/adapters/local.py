"""The real mouse, keyboard and screen of this computer."""

from __future__ import annotations

import re
import sys
import time
from contextlib import contextmanager
from typing import Any

import cv2
import mss
import numpy as np
from PIL import Image

from ..core import ActionError, UserTakeover
from ..execution.actions import CLICKS
from ..perception.screen import fit

_NAMED = {
    "return": "enter", "enter": "enter", "escape": "esc", "esc": "esc", "backspace": "backspace",
    "delete": "delete", "del": "delete", "tab": "tab", "space": "space", "up": "up",
    "down": "down", "left": "left", "right": "right", "home": "home", "end": "end",
    "page_up": "page_up", "pageup": "page_up", "prior": "page_up", "page_down": "page_down",
    "pagedown": "page_down", "next": "page_down", "insert": "insert", "caps_lock": "caps_lock",
    "ctrl": "ctrl", "control": "ctrl", "control_l": "ctrl", "alt": "alt", "alt_l": "alt",
    "shift": "shift", "shift_l": "shift", "super": "cmd", "super_l": "cmd", "win": "cmd",
    "cmd": "cmd", "meta": "cmd", "menu": "menu", "print": "print_screen",
}  # fmt: skip
_SYMBOLS = {"plus": "+", "minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/"}


KEY_PAUSE = 0.008


def _use_real_pixels() -> None:
    """Without this, Windows display scaling makes clicks land in the wrong place."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()


class LocalComputer:
    """Controls the main display.

    Moving the mouse yourself while the agent works raises UserTakeover before its next action.
    """

    opens_pages = False

    def __init__(self, stop_on_takeover: bool = True, tolerance: int = 40):
        _use_real_pixels()
        # Imported here because pynput fails at import time when there is no display.
        from pynput import keyboard, mouse

        self._kb, self._ms = keyboard, mouse
        self._keys = keyboard.Controller()
        self._mouse = mouse.Controller()
        self._held: list = []
        self._dragging = False
        self._typer = None
        if sys.platform.startswith("linux"):
            from .x11 import X11Typer

            self._typer = X11Typer()
        elif sys.platform == "win32":
            from .windows import WindowsTyper

            self._typer = WindowsTyper()
        self._screen = mss.MSS()
        # With several monitors, the first in the list can be any of them.
        self._monitor = self._screen.primary_monitor
        self.size = fit(self._monitor["width"], self._monitor["height"])
        self.scale = self.size[0] / self._monitor["width"]
        self._stop_on_takeover = stop_on_takeover
        self._tolerance = tolerance
        self._expected = self._mouse.position

    # Screen

    def _grab(self, area: dict[str, int]) -> Image.Image:
        shot = self._screen.grab(area)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def screenshot(self) -> Image.Image:
        image = self._grab(self._monitor)
        if image.size == self.size:
            return image
        # Several times faster than Pillow's best filter, and this runs before and after each action.
        small = cv2.resize(np.asarray(image), self.size, interpolation=cv2.INTER_AREA)
        return Image.fromarray(small)

    def zoom(self, region: tuple[int, int, int, int]) -> Image.Image:
        (x0, y0), (x1, y1) = self._to_screen(region[:2]), self._to_screen(region[2:])
        image = self._grab(
            {"left": x0, "top": y0, "width": max(x1 - x0, 1), "height": max(y1 - y0, 1)}
        )
        scale = min(self.size[0] / image.width, self.size[1] / image.height)
        size = (max(int(image.width * scale), 1), max(int(image.height * scale), 1))
        return image.resize(size, Image.LANCZOS)

    def _to_screen(self, point) -> tuple[int, int]:
        m = self._monitor
        return (
            m["left"] + round(point[0] * m["width"] / self.size[0]),
            m["top"] + round(point[1] * m["height"] / self.size[1]),
        )

    # Mouse and keyboard

    def perform(self, name: str, args: dict[str, Any]) -> None:
        self._check_takeover()
        try:
            self._perform(name, args)
        finally:
            self._expected = self._mouse.position

    def _check_takeover(self) -> None:
        x, y = self._mouse.position
        ex, ey = self._expected
        if self._stop_on_takeover and max(abs(x - ex), abs(y - ey)) > self._tolerance:
            self._expected = (x, y)
            raise UserTakeover("The person moved the mouse. Ask them before you continue.")

    def _move(self, point) -> None:
        self._mouse.position = self._to_screen(point)
        time.sleep(0.03)

    def _perform(self, name: str, args: dict[str, Any]) -> None:
        button = self._ms.Button
        if name in CLICKS:
            self._move(args["at"])
            which = {"right_click": button.right, "middle_click": button.middle}
            count = {"double_click": 2, "triple_click": 3}.get(name, 1)
            with self._holding(args["hold"]):
                self._mouse.click(which.get(name, button.left), count)
        elif name == "drag":
            self._move(args["from"])
            with self._holding(args["hold"]):
                self._drag(args["from"], args["at"])
        elif name == "move":
            self._move(args["at"])
        elif name == "scroll":
            self._move(args["at"])
            dx, dy = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}[
                args["direction"]
            ]
            with self._holding(args["hold"]):
                for _ in range(args["amount"]):
                    self._mouse.scroll(dx, dy)
                    time.sleep(0.01)
        elif name == "type":
            self._type(args["text"])
        elif name == "key":
            for _ in range(args["repeat"]):
                self._press(args["text"])
        elif name == "open":
            raise ActionError("Open web addresses in a browser window with clicks and keys.")
        elif name == "wait":
            time.sleep(args["seconds"])
        else:
            raise ActionError(f"unknown action {name!r}")

    def _drag(self, start, end) -> None:
        left = self._ms.Button.left
        self._dragging = True
        self._mouse.press(left)
        try:
            # Many apps ignore a drag that jumps, so move like a hand does.
            for i in range(1, 13):
                t = i / 12
                self._mouse.position = self._to_screen(
                    (start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
                )
                time.sleep(0.015)
            time.sleep(0.05)
        finally:
            self._mouse.release(left)
            self._dragging = False

    def _type(self, text: str) -> None:
        for part in re.split(r"(\r\n|\r|\n|\t)", text):
            if part in ("\r\n", "\r", "\n"):
                self._keys.tap(self._kb.Key.enter)
            elif part == "\t":
                self._keys.tap(self._kb.Key.tab)
            elif self._typer and part:
                self._typer.type(part, KEY_PAUSE)
            else:
                for char in part:
                    self._keys.type(char)
                    time.sleep(KEY_PAUSE)

    def _key(self, name: str):
        low = name.lower()
        if low in _NAMED:
            found = getattr(self._kb.Key, _NAMED[low], None)
        elif low[:1] == "f" and low[1:].isdigit():
            found = getattr(self._kb.Key, low, None)
        elif low in _SYMBOLS:
            found = self._char(_SYMBOLS[low])
        else:
            found = self._char(name) if len(name) == 1 else None
        if found is None:
            raise ActionError(f"unknown key {name!r}")
        return found

    def _char(self, char: str):
        if sys.platform.startswith(
            "linux"
        ):  # pynput sends characters in a way that many X11 apps ignore.
            return self._kb.KeyCode.from_vk(ord(char))
        return self._kb.KeyCode.from_char(char)

    def _press(self, combo: str) -> None:
        if len(combo) == 1:
            return self._type(combo)
        names = [part.strip() for part in combo.split("+")]
        # In a shortcut, "ctrl+S" means the S key, not shift+s.
        keys = [self._key(n.lower() if len(names) > 1 else n) for n in names]
        with self._down(keys):
            time.sleep(0.02)

    def _holding(self, names: list[str]):
        return self._down([self._key(n) for n in names])

    @contextmanager
    def _down(self, keys: list):
        """Hold keys. `close` can let go of them even if this never gets to finish."""
        mine = 0
        try:
            for key in keys:
                self._held.append(key)
                mine += 1
                self._keys.press(key)
            yield
        finally:
            for _ in range(mine):
                self._keys.release(self._held.pop())

    def close(self) -> None:
        """Let go of everything. Safe to call from another thread in the middle of an action."""
        for key in reversed(self._held):
            self._keys.release(key)
        if self._dragging:
            self._mouse.release(self._ms.Button.left)
        if self._typer:
            self._typer.close()
        self._screen.close()
