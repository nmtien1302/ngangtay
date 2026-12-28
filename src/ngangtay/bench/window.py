"""Finds the practice page on the screen, for the self-test only."""

from __future__ import annotations

import sys

import cv2
import numpy as np
from PIL import Image

TITLE = "NgangTay bench"
MARK = 8
"""CSS pixels from the page's edges to the middle of each mark. See `mark` in page.html."""
LEFT, RIGHT = (255, 0, 255), (0, 255, 255)


def _find(pixels: np.ndarray, color: tuple[int, int, int]) -> tuple[float, float] | None:
    mask = (np.abs(pixels.astype(np.int16) - color).max(axis=2) < 40).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    squares = [
        (x + w / 2, y + h / 2)
        for x, y, w, h, area in stats[1:count]
        if 5 <= w <= 60 and abs(w - h) <= 2 and area > 0.7 * w * h
    ]
    return squares[0] if len(squares) == 1 else None


def locate(screen: Image.Image, page_width: float) -> tuple[float, float, float] | None:
    """Screenshot position of the page's corner, and screenshot pixels per CSS pixel.

    Reading it off the screen works with any browser zoom, toolbar or display scaling. None means
    that something covers the page.
    """
    pixels = np.asarray(screen.convert("RGB"))
    left, right = _find(pixels, LEFT), _find(pixels, RIGHT)
    if not left or not right or right[0] <= left[0] or abs(right[1] - left[1]) > 3:
        return None
    zoom = (right[0] - left[0]) / (page_width - 2 * MARK)
    return left[0] - MARK * zoom, left[1] - MARK * zoom, zoom


def bring_to_front() -> None:
    """Windows opens a page behind other windows when a background program asks for it."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    for function in (user32.IsWindowVisible, user32.IsIconic, user32.SetForegroundWindow):
        function.argtypes = (wintypes.HWND,)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    found = []

    def visit(window, _):
        text = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(window, text, 256)
        if user32.IsWindowVisible(window) and text.value.startswith(TITLE):
            found.append(window)
        return True

    user32.EnumWindows(callback(visit), 0)
    if not found:
        return
    if user32.IsIconic(found[0]):
        user32.ShowWindow(found[0], 9)  # SW_RESTORE
    # Windows only lets the program that got the last key press change the front window.
    menu_key, key_up = 0x12, 0x0002
    user32.keybd_event(menu_key, 0, 0, 0)
    user32.SetForegroundWindow(found[0])
    user32.keybd_event(menu_key, 0, key_up, 0)
