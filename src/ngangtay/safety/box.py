"""The person's yes or no, asked in a small Yes/No window of Windows itself.

It is for AI apps that say they can show a question and then don't (`ngangtay serve --ask dialog`). It changes only
where the question is shown: what is asked about, and what a yes covers, is decided in `gate` and `tiers`.

The window runs in a process of its own, which is this very file. So it can always be closed: when the time is up,
when the call is cancelled, and when the server ends. Anything but a "yes" that a person had the time to read and
press opens nothing.

Only the mouse answers it. The person may be typing when the window appears, and Windows sometimes gives it the keyboard,
so `MouseOnly` takes every key out of its queue, and in the first second the presses of the mouse as well.

The window must be noticed without taking the keyboard, so `Notice` puts it in the middle of the main screen, above the
other windows, lets its button in the taskbar flash, and beeps.

    python -m ngangtay.safety.box      shows one harmless sample, to see whether the window appears and where
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from typing import Any

TITLE = "NgangTay hỏi quyền"
"""Also how `adapters.uia.system` knows this window, to keep its keys away from it."""
WINDOW_CLASS = "#32770"
YES, NO, LATE, UNREAD, FAILED = "yes", "no", "late", "unread", "failed"
"""LATE: nobody answered in time. UNREAD: the yes came faster than anybody reads, or no mouse pressed the button.
FAILED: the window could not be shown."""
READS = 1.0
"""How long the window must have been there before a press counts, in seconds."""

YES_NO, WARNING, NO_FIRST, ON_TOP = 0x4, 0x30, 0x100, 0x40000
"""MB_YESNO, MB_ICONWARNING, MB_DEFBUTTON2 and MB_TOPMOST. MB_SETFOREGROUND is left out on purpose: the window must not
take the keys that the person is typing elsewhere."""
PRESSED_YES, PRESSED_NO = 6, 7
PRESSED_WITHOUT_MOUSE = -1
"""Windows says that a button was pressed, but no mouse did it. Not a value of Windows."""
BEEPS = ((660, 180), (880, 180), (1100, 260))
"""Pitch in hertz and length in milliseconds. Tones of our own, because the sounds of Windows can be switched off."""


class Box:
    """One question on the screen."""

    command = (sys.executable, "-I", __file__, "--show")

    def __init__(self, text: str, seconds: float):
        self._closes = time.monotonic() + seconds
        try:
            self._process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            self._process = None
            return
        self._timer = threading.Timer(seconds, self._process.kill)
        self._timer.daemon = True
        self._timer.start()
        try:  # The pipe stays open: when it closes, the window goes away.
            self._process.stdin.write(json.dumps([text, seconds]).encode() + b"\n")
            self._process.stdin.flush()
        except OSError:
            pass  # It has ended already, and `answer` will say so.

    def answer(self) -> str:
        """Wait for the person. Every way for this to go wrong ends in something that is not YES."""
        if not self._process:
            return FAILED
        said = self._process.stdout.readline().decode("ascii", "replace").strip()
        if time.monotonic() >= self._closes:
            return LATE
        return said if said in (YES, NO, UNREAD) else FAILED

    def details(self) -> str:
        """After `answer`: where the window was, as JSON, or "" when that isn't known."""
        if not self._process:
            return ""
        return self._process.stdout.readline().decode("ascii", "replace").strip()

    def close(self) -> None:
        if not self._process:
            return
        self._timer.cancel()
        self._process.kill()
        self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            try:
                pipe.close()
            except OSError:
                pass


def show(message_box: Any, text: str) -> str:
    started = time.monotonic()
    pressed = message_box(None, text, TITLE, YES_NO | WARNING | NO_FIRST | ON_TOP)
    if pressed == PRESSED_YES:
        return YES if time.monotonic() - started >= READS else UNREAD
    if pressed == PRESSED_WITHOUT_MOUSE:
        return UNREAD
    return NO if pressed == PRESSED_NO else FAILED


class MouseOnly:
    """What may reach the window, judged message by message as its thread takes them out of the queue. A message carries
    the time at which it was made, so a press from before the window could be read is known also when it is handled late."""

    KEYS = range(0x100, 0x110)
    """WM_KEYFIRST to WM_IME_KEYLAST: keys, characters, Alt with a letter, and what an input method types."""
    BUTTONS = (range(0x201, 0x20F), range(0xA1, 0xAE))
    """The buttons and wheel of the mouse, in the window and on its frame. Moving it is not among them."""
    LEFT_UP = 0x202

    def __init__(self):
        self._since: int | None = None
        self.clicked = False
        """Did the left button of the mouse go up in the window after the first second?"""

    def lets_through(self, message: int, made: int, visible: Any, now: Any) -> bool:
        """`made` and `now()` are milliseconds on the clock of Windows, which starts again after 32 bits."""
        if self._since is None and visible():
            self._since = now()
        if message in self.KEYS:
            return False
        if not any(message in some for some in self.BUTTONS):
            return True
        if self._since is None:
            return False
        waited = (made - self._since + 0x80000000) % 0x100000000 - 0x80000000
        if waited < READS * 1000:
            return False
        self.clicked = self.clicked or message == self.LEFT_UP
        return True


class Notice:
    """Makes the window noticed, from a second thread, because the first one waits in MessageBoxW. Nothing here gives the
    window the keyboard. When a part of it fails, the question still stands and can be answered."""

    APPEARS = 10.0
    """How long to look for the window, in seconds."""

    def __init__(self, user: Any, beep: Any, thread: int):
        self._user, self._beep, self._thread = user, beep, thread
        self.told: dict[str, Any] = {}
        """What was done, for the sample."""

    def run(self) -> None:
        deadline = time.monotonic() + self.APPEARS
        while not (window := self._user.window_of(self._thread)):
            if time.monotonic() > deadline:
                return
            time.sleep(0.02)
        for work in (self._to_the_middle, self._flash, self._sound):
            try:
                work(window)
            except Exception as error:  # noqa: BLE001  The next part may still work.
                self.told[work.__name__.strip("_")] = repr(error)
        while self._user.is_open(
            window
        ):  # Another window that stays on top may have come above it.
            self._user.put_on_top(window, None)
            time.sleep(1.0)

    def _to_the_middle(self, window: int) -> None:
        left, top, right, bottom = self._user.main_screen()
        x1, y1, x2, y2 = self._user.place_of(window)
        x = left + max(0, (right - left - (x2 - x1)) // 2)
        y = top + max(0, (bottom - top - (y2 - y1)) // 2)
        self.told.update(was=[x1, y1, x2, y2], main_screen=[left, top, right, bottom])
        self.told["on_top"] = self._user.put_on_top(window, (x, y))
        self.told["now"] = list(self._user.place_of(window))

    def _flash(self, window: int) -> None:
        self._user.flash(window)
        self.told["flash"] = True

    def _sound(self, window: int) -> None:
        for pitch, length in BEEPS:
            self._beep(pitch, length)
        self.told["beeps"] = len(BEEPS)


class _User32:
    """The calls to Windows that `Notice` needs."""

    KEEP_SIZE, KEEP_PLACE, NO_KEYBOARD = 0x1, 0x2, 0x10
    """SWP_NOSIZE, SWP_NOMOVE and SWP_NOACTIVATE."""
    UNTIL_LOOKED_AT = 0x3 | 0xC
    """FLASHW_ALL and FLASHW_TIMERNOFG: title and taskbar button, until the person turns to the window."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w

        class Flash(ctypes.Structure):
            _fields_ = [("size", w.UINT), ("window", w.HWND), ("how", w.DWORD),
                        ("times", w.UINT), ("pause", w.DWORD)]  # fmt: skip

        self._c, self._w, self._Flash = ctypes, w, Flash
        self._each = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self._dll = ctypes.WinDLL("user32", use_last_error=True)
        for name, *args in (
            ("EnumThreadWindows", w.DWORD, self._each, w.LPARAM),
            ("IsWindowVisible", w.HWND),
            ("GetWindowTextW", w.HWND, w.LPWSTR, ctypes.c_int),
            ("GetWindowRect", w.HWND, ctypes.POINTER(w.RECT)),
            ("SystemParametersInfoW", w.UINT, w.UINT, ctypes.c_void_p, w.UINT),
            ("SetWindowPos", w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT),
            ("FlashWindowEx", ctypes.POINTER(Flash)),
        ):
            function = getattr(self._dll, name)
            function.restype, function.argtypes = w.BOOL, args

    def _done(self, result: int) -> None:
        if not result:
            raise self._c.WinError(self._c.get_last_error())

    def window_of(self, thread: int) -> int:
        found: list[int] = []
        self._dll.EnumThreadWindows(thread, self._each(lambda x, _: bool(found.append(x) or True)), 0)  # fmt: skip
        return next((x for x in found if self.is_open(x) and self._title(x) == TITLE), 0)

    def _title(self, window: int) -> str:
        room = self._c.create_unicode_buffer(256)
        self._dll.GetWindowTextW(window, room, 256)
        return room.value

    def is_open(self, window: int) -> bool:
        return bool(self._dll.IsWindowVisible(window))

    def main_screen(self) -> tuple[int, int, int, int]:
        """The main screen without its taskbar (SPI_GETWORKAREA)."""
        area = self._w.RECT()
        self._done(self._dll.SystemParametersInfoW(0x30, 0, self._c.byref(area), 0))
        return area.left, area.top, area.right, area.bottom

    def place_of(self, window: int) -> tuple[int, int, int, int]:
        area = self._w.RECT()
        self._done(self._dll.GetWindowRect(window, self._c.byref(area)))
        return area.left, area.top, area.right, area.bottom

    def put_on_top(self, window: int, corner: tuple[int, int] | None) -> bool:
        """Above all others (HWND_TOPMOST), and at `corner` unless the person may have moved it since."""
        how = self.KEEP_SIZE | self.NO_KEYBOARD | (0 if corner else self.KEEP_PLACE)
        return bool(self._dll.SetWindowPos(window, -1, *(corner or (0, 0)), 0, 0, how))

    def flash(self, window: int) -> None:
        how = self._Flash(self._c.sizeof(self._Flash), window, self.UNTIL_LOOKED_AT, 0, 0)
        self._dll.FlashWindowEx(self._c.byref(how))  # The result is not a success or a failure.


def _notice(thread: int) -> Notice:
    import winsound

    return Notice(_User32(), winsound.Beep, thread)


def _get_noticed(told: dict[str, Any]) -> None:
    """Start `Notice` for the window that this thread is about to open."""
    thread = threading.get_native_id()

    def work() -> None:
        try:
            notice = _notice(thread)
            notice.told = told
            notice.run()
        except Exception as error:  # noqa: BLE001  The question matters more than how it gets noticed.
            told["error"] = repr(error)

    threading.Thread(target=work, daemon=True).start()


def _message_box() -> Any:
    """MessageBoxW, answered by the mouse only. When Windows doesn't let us watch the queue, no window opens at all."""
    import ctypes
    from ctypes import wintypes as w

    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    result = ctypes.c_ssize_t
    procedure = ctypes.WINFUNCTYPE(result, ctypes.c_int, w.WPARAM, w.LPARAM)
    for function, gives, *takes in (
        (user.MessageBoxW, ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT),
        (user.SetWindowsHookExW, w.HHOOK, ctypes.c_int, procedure, w.HINSTANCE, w.DWORD),
        (user.CallNextHookEx, result, w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM),
        (user.UnhookWindowsHookEx, w.BOOL, w.HHOOK),
        (user.SetTimer, ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p),
        (user.KillTimer, w.BOOL, w.HWND, ctypes.c_size_t),
        (kernel.GetTickCount, w.DWORD),
    ):
        function.restype, function.argtypes = gives, takes
    a_message_is_taken, nothing = 3, 0  # WH_GETMESSAGE and WM_NULL.

    def ask(owner: Any, text: str, title: str, flags: int) -> int:
        thread = threading.get_native_id()
        rule, windows = MouseOnly(), _User32()

        def look(code: int, removed: int, address: int) -> int:
            if code >= 0:
                message = w.MSG.from_address(address)
                try:
                    good = rule.lets_through(
                        message.message,
                        message.time,
                        lambda: windows.window_of(thread),
                        kernel.GetTickCount,
                    )
                except Exception:  # noqa: BLE001  What can't be judged doesn't get through.
                    good = False
                if not good:
                    message.message, message.wParam, message.lParam = nothing, 0, 0
            return user.CallNextHookEx(None, code, removed, address)

        kept = procedure(look)  # Windows calls it for as long as the window is open.
        hook = user.SetWindowsHookExW(a_message_is_taken, kept, None, thread)
        if not hook:
            return 0
        # The first second starts when the window is seen, so there is something to look at soon also when nobody moves.
        timer = user.SetTimer(None, 0, 50, None)
        try:
            pressed = user.MessageBoxW(owner, text, title, flags)
        finally:
            user.KillTimer(None, timer)
            user.UnhookWindowsHookEx(hook)
        return pressed if rule.clicked or not pressed else PRESSED_WITHOUT_MOUSE

    return ask


def _window() -> None:
    """The process that holds the window."""
    text, seconds = json.loads(sys.stdin.buffer.readline())
    # The server kills this process when the time is up. This is for when it can't.
    timer = threading.Timer(seconds, os._exit, [0])
    timer.daemon = True
    timer.start()

    def leave_with_the_server() -> None:
        sys.stdin.buffer.read()
        os._exit(0)

    threading.Thread(target=leave_with_the_server, daemon=True).start()
    told: dict[str, Any] = {}
    message_box = _message_box()
    _get_noticed(told)
    sys.stdout.write(show(message_box, text) + "\n" + json.dumps(dict(told)) + "\n")
    sys.stdout.flush()
    os._exit(0)


def _sample() -> None:
    box = Box(
        "Đây là hộp thử của NgangTay. Bấm nút nào cũng không làm gì.\n"
        "This is a sample. Neither button does anything.\n\n"
        "Chỉ nhận chuột, sau 1 giây đầu. / Mouse only, after the first second.",
        30,
    )
    try:
        print(box.answer())
        print(box.details())
    finally:
        box.close()


if __name__ == "__main__":
    _window() if sys.argv[1:] == ["--show"] else _sample()
