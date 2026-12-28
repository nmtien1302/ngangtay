"""The window with the question must be noticed: in the middle of the main screen, above the others, flashing, with a
sound, and without taking the keyboard. The calls to Windows are replaced."""

import ctypes
import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from ngangtay.safety import box

MAIN = (0, 0, 1920, 1040)
SIZE = (520, 260)


class Screen:
    """A stand-in for Windows, with the window on the second screen, left of the main one, under another window."""

    def __init__(self, stays=0, breaks=()):
        self.place, self.calls, self.stays = (-1200, 300, -1200 + SIZE[0], 300 + SIZE[1]), [], stays
        self.breaks = breaks
        self.looks = 0

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.breaks:
            raise OSError(name)

    def window_of(self, thread):
        self.looks += 1
        return 5 if self.looks > 2 else 0  # The window needs a moment to appear.

    def is_open(self, window):
        self.stays -= 1
        return self.stays >= 0

    def main_screen(self):
        self._call("main_screen")
        return MAIN

    def place_of(self, window):
        return self.place

    def put_on_top(self, window, corner):
        self._call("put_on_top", corner)
        if corner:
            self.place = (*corner, corner[0] + SIZE[0], corner[1] + SIZE[1])
        return True

    def flash(self, window):
        self._call("flash")


def noticed(monkeypatch, screen, beep=None):
    monkeypatch.setattr(
        box, "time", SimpleNamespace(monotonic=time.monotonic, sleep=lambda _: None)
    )
    beeps = []
    notice = box.Notice(screen, beep or (lambda *tone: beeps.append(tone)), 9)
    notice.run()
    return notice.told, beeps


def test_it_moves_to_the_middle_of_the_main_screen_flashes_and_beeps(monkeypatch):
    screen = Screen()
    told, beeps = noticed(monkeypatch, screen)
    assert screen.place == (700, 390, 1220, 650)
    assert told["was"] == [-1200, 300, -680, 560] and told["now"] == [700, 390, 1220, 650]
    assert [name for name, *_ in screen.calls] == ["main_screen", "put_on_top", "flash"]
    assert beeps == list(box.BEEPS) and len(beeps) == 3


def test_a_window_larger_than_the_screen_keeps_its_top_left_corner_in_view(monkeypatch):
    screen = Screen()
    screen.place = (0, 0, 3000, 2000)
    noticed(monkeypatch, screen)
    assert ("put_on_top", (0, 0)) in screen.calls


def test_it_stays_on_top_but_where_the_person_moved_it(monkeypatch):
    screen = Screen(stays=4)
    noticed(monkeypatch, screen)
    assert [args for name, *args in screen.calls if name == "put_on_top"] == [[(700, 390)], *[[None]] * 4]  # fmt: skip


@pytest.mark.parametrize("broken", ["main_screen", "put_on_top", "flash", "beep"])
def test_when_one_part_fails_the_others_still_work(monkeypatch, broken):
    def no_sound(*tone):
        raise RuntimeError("no sound device")

    screen = Screen(breaks=(broken,))
    told, beeps = noticed(monkeypatch, screen, no_sound if broken == "beep" else None)
    assert ("flash",) in screen.calls and (beeps or broken == "beep")
    assert any("Error" in str(value) for value in told.values())


def test_it_gives_up_when_no_window_appears(monkeypatch):
    screen = Screen()
    screen.window_of = lambda thread: 0
    monkeypatch.setattr(box.Notice, "APPEARS", 0.05)
    assert noticed(monkeypatch, screen) == ({}, [])
    assert screen.calls == []


# ---------- the calls themselves ----------
class Dll:
    """Notes how user32 is called. Attributes stay the same object, as in ctypes."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def function(*args):
            self.calls.append((name, args))
            return 1

        setattr(self, name, function)
        return function


@pytest.fixture
def user(monkeypatch):
    dll = Dll()
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: dll, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    made = box._User32()
    dll.calls.clear()
    return made, dll


def test_windows_is_never_asked_to_give_the_window_the_keyboard(user):
    made, dll = user
    made.put_on_top(5, (700, 390))
    made.put_on_top(5, None)
    (_, first), (_, later) = dll.calls
    topmost, no_size, no_move, no_activate = -1, 0x1, 0x2, 0x10
    assert first == (5, topmost, 700, 390, 0, 0, no_size | no_activate)
    assert later == (5, topmost, 0, 0, 0, 0, no_size | no_move | no_activate)
    made.flash(5)
    assert {name for name, _ in dll.calls} == {"SetWindowPos", "FlashWindowEx"}
    source = open(box.__file__, encoding="utf-8").read()
    for taking in ("SetForegroundWindow(", "SetActiveWindow", "SetFocus", "ShowWindow(", "SendInput"):  # fmt: skip
        assert taking not in source


def test_only_the_window_of_this_process_is_moved(user):
    made, dll = user
    titles = {3: "other", 4: box.TITLE}

    def each(thread, visit, _):
        assert thread == 9
        for window in titles:
            visit(window, 0)
        return 1

    dll.EnumThreadWindows = each
    made._title = titles.get
    assert made.window_of(9) == 4
    titles.pop(4)
    assert made.window_of(9) == 0


# ---------- the whole process ----------
@pytest.mark.parametrize("fails", [False, True])
def test_the_answer_comes_first_and_does_not_depend_on_being_noticed(monkeypatch, fails):
    code = (
        "import runpy, time\n"
        f"space = runpy.run_path({box.__file__!r}, run_name='box')['_window'].__globals__\n"
        "class Fake:\n"
        "    told = {}\n"
        "    def run(self):\n"
        f"        {'raise OSError(1)' if fails else 'self.told.update(beeps=3)'}\n"
        "def pressed(*args):\n    time.sleep(0.5)\n    return 7\n"
        "space.update(_message_box=lambda: pressed, _notice=lambda thread: Fake())\n"
        "space['_window']()\n"
    )
    monkeypatch.setattr(box.Box, "command", (sys.executable, "-I", "-c", code))
    shown = box.Box("x", 30)
    assert shown.answer() == box.NO
    told = json.loads(shown.details())
    assert ("error" in told) if fails else told == {"beeps": 3}
    shown.close()


def test_the_thread_that_opens_the_window_is_the_one_looked_at(monkeypatch):
    looked, done = [], threading.Event()

    def notice(thread):
        looked.append(thread)
        done.set()
        return SimpleNamespace(run=lambda: None)

    monkeypatch.setattr(box, "_notice", notice)
    box._get_noticed({})
    assert done.wait(5) and looked == [threading.get_native_id()]


def test_what_the_person_is_asked_and_how_long_has_not_changed():
    assert (box.TITLE, box.WINDOW_CLASS, box.READS) == ("NgangTay hỏi quyền", "#32770", 1.0)
    assert box.YES_NO | box.WARNING | box.NO_FIRST | box.ON_TOP == 0x40134
