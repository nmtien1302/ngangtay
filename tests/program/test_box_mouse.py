"""The Yes/No window is answered by the mouse only, and not in its first second. The messages of Windows are played by a
stand-in, in the order and with the times that Windows gives them."""

import ctypes
import threading
from ctypes import wintypes as w
from types import SimpleNamespace

import pytest

from ngangtay.safety import box

KEY_DOWN, KEY_UP, CHAR, ALT_DOWN, ALT_CHAR, IME = 0x100, 0x101, 0x102, 0x104, 0x106, 0x10F
MOVE, LEFT_DOWN, LEFT_UP, WHEEL, TIMER, PAINT = 0x200, 0x201, 0x202, 0x20A, 0x113, 0xF
FRAME_DOWN = 0xA1
START = 5_000


def rule(seen=START):
    made = box.MouseOnly()
    assert made.lets_through(TIMER, seen, lambda: True, lambda: seen)
    return made


def judged(made, message, at):
    return made.lets_through(message, at, lambda: True, lambda: at)


@pytest.mark.parametrize("message", [KEY_DOWN, KEY_UP, CHAR, ALT_DOWN, ALT_CHAR, IME])
def test_no_key_gets_through_early_or_late(message):
    made = rule()
    assert not any(judged(made, message, START + after) for after in (0, 500, 1000, 60_000))
    assert not made.clicked


@pytest.mark.parametrize("message", [LEFT_DOWN, LEFT_UP, WHEEL, FRAME_DOWN])
def test_the_mouse_counts_after_the_first_second(message):
    made = rule()
    assert not judged(made, message, START + 999) and not made.clicked
    assert judged(made, message, START + 1000)
    assert made.clicked == (message == LEFT_UP)


def test_the_window_still_draws_and_follows_the_mouse_at_once():
    made = rule()
    assert all(judged(made, message, START) for message in (MOVE, PAINT, TIMER))


def test_a_press_is_judged_by_when_it_was_made_not_by_when_it_is_handled():
    made = rule()
    # The window hung for three seconds. The press from its first half second is taken out of the queue only now.
    assert not made.lets_through(LEFT_UP, START + 500, lambda: True, lambda: START + 3500)
    assert not made.clicked


def test_the_second_starts_when_the_window_is_seen():
    made = box.MouseOnly()
    assert not made.lets_through(LEFT_UP, START, lambda: False, lambda: START)
    assert not made.lets_through(LEFT_UP, START + 4000, lambda: True, lambda: START + 4000)
    assert judged(made, LEFT_UP, START + 5000)


def test_the_clock_of_windows_may_start_again():
    made = rule(0xFFFFFFFF - 200)
    assert not judged(made, LEFT_UP, 500)
    assert judged(made, LEFT_UP, 900)


# ---------- the whole call, with the queue of Windows played ----------
class Queue:
    """user32 and kernel32: MessageBoxW hands `played` to the hook, and a button is pressed by what is left of it."""

    def __init__(self, played, hooks=True, button=box.PRESSED_YES):
        self.played, self.hooks, self.button = played, hooks, button
        self.tick, self.opened, self.unhooked, self.thread = START, 0, 0, None
        for name in ("SetTimer", "KillTimer", "CallNextHookEx"):
            setattr(self, name, self._made(lambda *_: 0))
        self.GetTickCount = self._made(lambda: self.tick)
        self.SetWindowsHookExW = self._made(self._hook)
        self.UnhookWindowsHookEx = self._made(self._unhook)
        self.MessageBoxW = self._made(self._message_box)

    def _made(self, work):
        def function(*args):  # As in ctypes, it can be given a result type.
            return work(*args)

        return function

    def _hook(self, kind, look, module, thread):
        assert kind == 3 and module is None
        self.look, self.thread = look, thread
        return 8 if self.hooks else 0

    def _unhook(self, hook):
        self.unhooked += 1

    def _message_box(self, owner, text, title, flags):
        self.opened += 1
        self.left = []
        for after, message, key in [(0, TIMER, 0), *self.played]:
            self.tick = START + after
            sent = w.MSG(message=message, wParam=key, time=self.tick)
            self.look(0, 1, ctypes.addressof(sent))
            self.left.append((sent.message, sent.wParam))
            if sent.message in (LEFT_UP, KEY_DOWN, CHAR):
                return self.button
        return self.button if self.button == 0 or "program" in text else 99


def ask(monkeypatch, queue, text="x"):
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: queue, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    monkeypatch.setattr(box, "_User32", lambda: SimpleNamespace(window_of=lambda thread: 5))
    return box._message_box()(None, text, box.TITLE, 0)


TYPING = [
    (after, message, key)
    for after in range(0, 3000, 40)
    for key in b"NY\r \x1b"
    for message in (KEY_DOWN, CHAR, KEY_UP, ALT_DOWN, ALT_CHAR)
]


def test_somebody_is_typing_when_the_window_appears(monkeypatch):
    queue = Queue([*TYPING, (3100, LEFT_DOWN, 0), (3150, LEFT_UP, 0)])
    assert (
        ask(monkeypatch, queue) == box.PRESSED_YES
    )  # The press of the mouse, not one of the keys.
    assert queue.left[1:-2] == [(0, 0)] * len(TYPING)
    assert queue.unhooked == 1 and queue.thread == threading.get_native_id()


@pytest.mark.parametrize("button", [box.PRESSED_YES, box.PRESSED_NO])
def test_a_click_in_the_first_second_leaves_the_window_open(monkeypatch, button):
    early = [(300, LEFT_DOWN, 0), (350, LEFT_UP, 0)]
    queue = Queue([*early, (2000, LEFT_DOWN, 0), (2050, LEFT_UP, 0)], button=button)
    assert ask(monkeypatch, queue) == button
    assert queue.left[1:3] == [(0, 0)] * 2 and len(queue.left) == 5


@pytest.mark.parametrize("button", [box.PRESSED_YES, box.PRESSED_NO])
def test_a_button_that_no_mouse_pressed_is_no_answer(monkeypatch, button):
    pressed = ask(monkeypatch, Queue(TYPING, button=button), "a program presses it")
    assert pressed == box.PRESSED_WITHOUT_MOUSE
    monkeypatch.setattr(box, "READS", 0.0)
    assert box.show(lambda *_: pressed, "x") == box.UNREAD


def test_no_window_opens_when_the_keys_cannot_be_kept_away(monkeypatch):
    queue = Queue([], hooks=False)
    assert ask(monkeypatch, queue) == 0 and queue.opened == 0
    assert box.show(lambda *_: 0, "x") == box.FAILED


def test_a_message_that_cannot_be_judged_does_not_get_through(monkeypatch):
    def broken(*_):
        raise OSError

    monkeypatch.setattr(box.MouseOnly, "lets_through", broken)
    queue = Queue([(2000, LEFT_UP, 0)], button=0)
    assert ask(monkeypatch, queue) == 0
    assert queue.left == [(0, 0)] * 2
