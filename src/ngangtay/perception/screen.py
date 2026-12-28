"""Screen checks that run on this computer in milliseconds, with no model call."""

from __future__ import annotations

import itertools
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

NOISE_LEVEL = 24
MIN_CHANGED_PIXELS = 60
"""Below this, the difference is a blinking caret, not a response to an action."""

PLAIN = 4
"""Standard deviation of brightness below which a patch has no pattern to match."""

MAX_SHADE = 25
"""Largest difference in average brightness between two patches that are the same thing."""

ANCHOR = (320, 56)
"""Wide and low, so that it takes in the label beside a field or the text of a table row."""

SAME = 0.9
"""Lowest correlation at which two patches count as the same thing on the screen."""
SAME_PART = 0.5
"""The same for the least similar tile of the two patches."""
MOVED_PART = 0.9
"""Stricter, for a target found in another place, where a lookalike is the likely mistake."""
RESCALED, RESCALED_PART = 0.8, 0.5
"""SAME and SAME_PART for a patch that was resized for another screen, which blurs it."""
CLEAR_WIN = 0.05
"""Other places that score this close to the best one are checked as well."""
MAX_LOOKALIKES = 8


def fit(width: int, height: int, max_edge: int = 1456, max_tokens: int = 1568) -> tuple[int, int]:
    """Largest aspect-preserving size within the limits. Never enlarges.

    The defaults are the limits of common vision models, where an image costs
    ceil(w/28) * ceil(h/28) tokens, so that no model shrinks the image and shifts coordinates.
    """

    def ok(w: int, h: int) -> bool:
        return max(w, h) <= max_edge and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens

    if ok(width, height):
        return width, height
    long, short = max(width, height), min(width, height)
    lo, hi = 1, long
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if ok(mid, max(round(mid * short / long), 1)):
            lo = mid
        else:
            hi = mid
    other = max(round(lo * short / long), 1)
    return (lo, other) if width >= height else (other, lo)


def gray(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("L"))


@dataclass(frozen=True)
class Change:
    pixels: int
    box: tuple[int, int, int, int] | None = None

    @property
    def visible(self) -> bool:
        return self.pixels >= MIN_CHANGED_PIXELS


def compare(before: Image.Image, after: Image.Image) -> Change:
    if before.size != after.size:
        return Change(after.width * after.height, (0, 0, after.width, after.height))
    mask = cv2.absdiff(gray(before), gray(after)) > NOISE_LEVEL
    pixels = int(np.count_nonzero(mask))
    if not pixels:
        return Change(0)
    x, y, w, h = cv2.boundingRect(mask.astype(np.uint8))
    return Change(pixels, (x, y, x + w, y + h))


def settle(
    grab: Callable[[], Image.Image],
    before: Image.Image,
    react: float = 0.25,
    timeout: float = 1.5,
    interval: float = 0.03,
) -> Image.Image:
    """Give the app `react` seconds to start changing, then return once it stops changing."""
    start = time.monotonic()
    last = grab()
    started = compare(before, last).visible
    while (now := time.monotonic() - start) < timeout:
        if not started and now >= react:
            break
        time.sleep(interval)
        frame = grab()
        if started and not compare(last, frame).visible:
            return frame
        started = started or compare(before, frame).visible
        last = frame
    return last


def anchor_box(point: tuple[int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The patch around a target, moved inward at the screen edges."""
    w, h = min(ANCHOR[0], size[0]), min(ANCHOR[1], size[1])
    x = min(max(point[0] - w // 2, 0), size[0] - w)
    y = min(max(point[1] - h // 2, 0), size[1] - h)
    return x, y, x + w, y + h


def is_plain(patch: np.ndarray) -> bool:
    return float(patch.std()) < PLAIN


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """1.0 for the same picture, about 0 for unrelated ones."""
    if is_plain(a) != is_plain(b):
        return 0.0  # Something was there and is gone, or the other way round.
    if abs(float(a.mean()) - float(b.mean())) > MAX_SHADE:
        return 0.0  # A dimmed page has the same pattern, but a popup is in front of it.
    if is_plain(a):
        return 1.0 - float(cv2.absdiff(a, b).mean()) / 32
    return float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0])


def _scores(patch: np.ndarray, screen: np.ndarray) -> np.ndarray:
    """Correlation at every place. OpenCV gives plain areas a perfect score, so clear those."""
    scores = cv2.matchTemplate(screen, patch, cv2.TM_CCOEFF_NORMED)
    h, w = patch.shape
    mean, square = cv2.integral2(screen)
    count = h * w

    def window(table: np.ndarray) -> np.ndarray:
        return (table[h:, w:] - table[:-h, w:] - table[h:, :-w] + table[:-h, :-w]) / count

    variance = window(square) - window(mean.astype(np.float64)) ** 2
    scores[variance < PLAIN**2] = 0
    return scores


def worst_part(a: np.ndarray, b: np.ndarray) -> float:
    """Similarity of the least similar tile.

    Two form fields, or two rows of a table, differ only in a word. That word hardly moves the
    overall score, but it ruins its own tile.
    """
    h, w = a.shape
    rows, columns = max(round(h / 28), 1), max(round(w / 40), 1)
    ys, xs = np.linspace(0, h, rows + 1, dtype=int), np.linspace(0, w, columns + 1, dtype=int)
    worst = 1.0
    for y0, y1 in itertools.pairwise(ys):
        for x0, x1 in itertools.pairwise(xs):
            worst = min(worst, similarity(a[y0:y1, x0:x1], b[y0:y1, x0:x1]))
    return worst


def find(
    patch: np.ndarray, screen: np.ndarray, expected: tuple[int, int], rescaled: bool = False
) -> tuple[int, int] | None:
    """Top-left corner of `patch` on `screen`, or None when it is missing or ambiguous."""
    h, w = patch.shape
    enough, enough_part = (RESCALED, RESCALED_PART) if rescaled else (SAME, SAME_PART)

    def matches(x: int, y: int, part: float = enough_part) -> bool:
        there = screen[y : y + h, x : x + w]
        return (
            there.shape == patch.shape
            and similarity(patch, there) >= enough
            and worst_part(patch, there) >= part
        )

    if matches(*expected):
        return expected
    if is_plain(patch) or h > screen.shape[0] or w > screen.shape[1]:
        return None
    scores = _scores(patch, screen)
    top, found = float(scores.max()), []
    for _ in range(MAX_LOOKALIKES):
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < max(enough, top - CLEAR_WIN):
            return found[0] if len(found) == 1 else None
        if matches(x, y, enough_part if rescaled else MOVED_PART):
            found.append((x, y))
        scores[max(y - h // 2, 0) : y + h // 2 + 1, max(x - w // 2, 0) : x + w // 2 + 1] = 0
    return None  # A screen full of lookalikes. Let the model decide.


def thumbnail(image: Image.Image) -> np.ndarray:
    return cv2.resize(gray(image), (64, 36), interpolation=cv2.INTER_AREA)


def same_place(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two thumbnails show roughly the same window, ignoring small differences."""
    return float(np.mean(cv2.absdiff(a, b) > 40)) < 0.15
