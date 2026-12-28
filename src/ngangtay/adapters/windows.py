"""Types any text on Windows as characters instead of key presses.

A Vietnamese input method such as UniKey rewrites key presses, so "add" would come out as "ađ".
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

INPUT_KEYBOARD, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 1, 0x0002, 0x0004


class _Mouse(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _Keyboard(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _Union(ctypes.Union):
    # The mouse part is never used, but Windows checks the size of the whole structure.
    _fields_ = [("mi", _Mouse), ("ki", _Keyboard)]


class Input(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def utf16_units(text: str) -> list[int]:
    data = text.encode("utf-16-le")
    return [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]


class WindowsTyper:
    def __init__(self):
        self._send = ctypes.WinDLL("user32", use_last_error=True).SendInput
        self._send.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self._send.restype = wintypes.UINT

    def type(self, text: str, pause: float) -> None:
        for char in text:
            events = [
                Input(INPUT_KEYBOARD, _Union(ki=_Keyboard(0, unit, KEYEVENTF_UNICODE | up, 0, 0)))
                for unit in utf16_units(char)
                for up in (0, KEYEVENTF_KEYUP)
            ]
            block = (Input * len(events))(*events)
            if self._send(len(events), block, ctypes.sizeof(Input)) != len(events):
                raise OSError(ctypes.get_last_error(), "Windows refused the typed text")
            time.sleep(pause)

    def close(self) -> None:
        pass
