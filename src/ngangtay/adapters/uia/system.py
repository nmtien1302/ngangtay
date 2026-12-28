"""The only part that talks to Windows: UI Automation, windows, and the keyboard."""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from ...safety import box
from ..windows import INPUT_KEYBOARD, KEYEVENTF_KEYUP, Input, WindowsTyper, _Keyboard, _Union
from .apps import App, NotOurs, PersonBusy, Place, WindowError
from .tree import Node

# Numbers from UIAutomationClient.h.
RUNTIME_ID, BOX, KIND, NAME, FOCUSED, ENABLED = 30000, 30001, 30003, 30005, 30008, 30010
AUTOMATION_ID, CLASS, PASSWORD, WINDOW, OFFSCREEN = 30011, 30012, 30019, 30020, 30022
HAS_EXPAND, HAS_INVOKE, HAS_SCROLL, HAS_SCROLL_ITEM = 30028, 30031, 30034, 30035
HAS_SELECT, HAS_TEXT, HAS_TOGGLE, HAS_VALUE = 30036, 30040, 30041, 30043
VALUE, READONLY, SHOWS, SCROLLS, EXPANDED = 30045, 30046, 30056, 30058, 30070
MODAL, SELECTED, TOGGLED, IS_DIALOG = 30077, 30079, 30086, 30174
PROPERTIES = (
    RUNTIME_ID, BOX, KIND, NAME, FOCUSED, ENABLED, AUTOMATION_ID, CLASS, PASSWORD, WINDOW, OFFSCREEN,
    HAS_EXPAND, HAS_INVOKE, HAS_SCROLL, HAS_SCROLL_ITEM, HAS_SELECT, HAS_TEXT, HAS_TOGGLE, HAS_VALUE,
    VALUE, READONLY, SHOWS, SCROLLS, EXPANDED, MODAL, SELECTED, TOGGLED, IS_DIALOG,
)  # fmt: skip
PATTERNS = {
    "invoke": (10000, "IUIAutomationInvokePattern"), "value": (10002, "IUIAutomationValuePattern"),
    "expand": (10005, "IUIAutomationExpandCollapsePattern"),
    "select": (10010, "IUIAutomationSelectionItemPattern"),
    "text": (10014, "IUIAutomationTextPattern"), "toggle": (10015, "IUIAutomationTogglePattern"),
    "scroll_to": (10017, "IUIAutomationScrollItemPattern"),
}  # fmt: skip
OFFERS = {HAS_INVOKE: "invoke", HAS_VALUE: "value", HAS_EXPAND: "expand", HAS_SELECT: "select",
          HAS_TEXT: "text", HAS_TOGGLE: "toggle", HAS_SCROLL_ITEM: "scroll_to"}  # fmt: skip
ROLES = dict(enumerate(
    ["button", "calendar", "checkbox", "combobox", "textbox", "link", "img", "listitem", "list", "menu", "menubar", "menuitem", "progress", "radio", "scrollbar", "slider", "spinbutton", "status", "tabs", "tab", "text", "toolbar", "tooltip", "tree", "treeitem", "custom", "group", "thumb", "grid", "row", "textbox", "button", "window", "pane", "header", "columnheader", "table", "titlebar", "separator", "zoom", "appbar"], 50000))  # fmt: skip
SKIP = {"scrollbar", "thumb", "titlebar", "separator", "tooltip"}
LONGEST_TEXT = 100_000

KEYS = {"enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
        "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26,
        "right": 0x27, "down": 0x28, "f2": 0x71, "f5": 0x74, "ctrl": 0x11, "shift": 0x10,
        "alt": 0x12}  # fmt: skip
EXTENDED = {"delete", "pageup", "pagedown", "end", "home", "left", "up", "right", "down"}
HANDS_OFF = 1.0
"""So many seconds the person must have left mouse and keyboard alone before a key is pressed."""


def _library(name: str, functions: dict[str, tuple]) -> Any:
    """Declare how each function is called. Without this, 64-bit handles are cut in half."""
    library = ctypes.WinDLL(name, use_last_error=True)
    for function, (result, *args) in functions.items():
        found = getattr(library, function)
        found.restype, found.argtypes = result, args
    return library


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


class Windows:
    def __init__(self):
        if sys.platform != "win32":
            raise WindowError("Windows apps can only be controlled on Windows")
        w, pointer = wintypes, ctypes.POINTER
        self._each = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self._user = _library("user32", {
            "EnumWindows": (w.BOOL, self._each, w.LPARAM),
            "EnumChildWindows": (w.BOOL, w.HWND, self._each, w.LPARAM),
            "IsWindow": (w.BOOL, w.HWND), "IsWindowVisible": (w.BOOL, w.HWND),
            "IsWindowEnabled": (w.BOOL, w.HWND), "IsIconic": (w.BOOL, w.HWND),
            "GetClassNameW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            "FindWindowW": (w.HWND, w.LPCWSTR, w.LPCWSTR),
            "GetWindowTextW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            "GetWindow": (w.HWND, w.HWND, w.UINT), "GetAncestor": (w.HWND, w.HWND, w.UINT),
            "GetWindowThreadProcessId": (w.DWORD, w.HWND, pointer(w.DWORD)),
            "GetForegroundWindow": (w.HWND,), "SetForegroundWindow": (w.BOOL, w.HWND),
            "BringWindowToTop": (w.BOOL, w.HWND), "ShowWindow": (w.BOOL, w.HWND, ctypes.c_int),
            "AttachThreadInput": (w.BOOL, w.DWORD, w.DWORD, w.BOOL),
            "PostMessageW": (w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
            "GetLastInputInfo": (w.BOOL, pointer(_LastInput)),
            "MapVirtualKeyW": (w.UINT, w.UINT, w.UINT),
            "SendInput": (w.UINT, w.UINT, pointer(Input), ctypes.c_int),
        })  # fmt: skip
        self._kernel = _library("kernel32", {
            "GetTickCount": (w.DWORD,), "GetCurrentThreadId": (w.DWORD,),
            "OpenProcess": (w.HANDLE, w.DWORD, w.BOOL, w.DWORD), "CloseHandle": (w.BOOL, w.HANDLE),
            "QueryFullProcessImageNameW": (w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, pointer(w.DWORD)),
        })  # fmt: skip
        self._dwm = _library("dwmapi", {
            "DwmGetWindowAttribute": (ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD),
        })  # fmt: skip
        self._typer = WindowsTyper()
        self._my_last_input = -1
        self._start_uia()

    def _start_uia(self) -> None:
        # Calls to other programs must not wait for a message loop that this thread doesn't have.
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # This thread was set up before.
        self._client = comtypes.client
        self._com_error = comtypes.COMError
        self.uia = self._load(comtypes.client)
        try:
            self.automation = comtypes.client.CreateObject(
                "{e22ad333-b25f-460c-83d0-0581107395c9}", interface=self.uia.IUIAutomation2
            )
            # A window that doesn't answer must not hold the program for longer than this.
            self.automation.ConnectionTimeout = 3000
            self.automation.TransactionTimeout = 6000
        except (OSError, AttributeError, comtypes.COMError):
            self.automation = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=self.uia.IUIAutomation
            )
        self._request = self._fetch(7)  # The element and everything below it.
        self._alone = self._fetch(1)

    def _fetch(self, scope: int) -> Any:
        """What one question to a window brings back at once. Asking per element would be far slower."""
        request = self.automation.CreateCacheRequest()
        for number in PROPERTIES:
            try:
                request.AddProperty(number)
            except (OSError, self._com_error):
                continue  # An older Windows doesn't know the newest ones.
        request.TreeScope = scope
        return request

    @staticmethod
    def _load(client: Any) -> Any:
        return client.GetModule(str(Path(os.environ["SystemRoot"], "System32", "UIAutomationCore.dll")))  # fmt: skip

    # ---------- windows ----------
    def _text(self, function: str, window: int) -> str:
        room = ctypes.create_unicode_buffer(1024)
        getattr(self._user, function)(window, room, 1024)
        return room.value

    def _tops(self) -> list[int]:
        found: list[int] = []
        self._user.EnumWindows(self._each(lambda window, _: bool(found.append(window) or True)), 0)
        return [w for w in found if self._user.IsWindowVisible(w) and not self._cloaked(w)]

    def _cloaked(self, window: int) -> bool:
        """Apps that Windows has put to sleep keep a window that nobody can see."""
        state = wintypes.DWORD(0)
        failed = self._dwm.DwmGetWindowAttribute(window, 14, ctypes.byref(state), 4)
        return not failed and bool(state.value)

    def _program(self, window: int) -> str:
        number, room, size = (
            wintypes.DWORD(),
            ctypes.create_unicode_buffer(1024),
            wintypes.DWORD(1024),
        )
        self._user.GetWindowThreadProcessId(window, ctypes.byref(number))
        process = self._kernel.OpenProcess(0x1000, False, number.value)
        if not process:
            return ""
        self._kernel.QueryFullProcessImageNameW(process, 0, room, ctypes.byref(size))
        self._kernel.CloseHandle(process)
        return os.path.basename(room.value).lower()

    def _is_settings(self, window: int) -> bool:
        """The frame around Settings is the same program as around every app from the Store."""
        inner: list[int] = []
        self._user.EnumChildWindows(
            window, self._each(lambda child, _: bool(inner.append(child) or True)), 0
        )
        return any(self._program(child) == "systemsettings.exe" for child in inner)

    def windows(self, app: App) -> set[int]:
        found = {w for w in self._tops() if self._text("GetClassNameW", w) == app.window_class}
        return {w for w in found if self._is_settings(w)} if app.name == "settings" else found

    def open(self, place: Place) -> None:
        root = os.environ["SystemRoot"]
        if place.app.name == "settings":
            os.startfile(f"ms-settings:{place.page}")
        elif place.app.name == "explorer":
            subprocess.Popen(f'"{root}\\explorer.exe" /n,"{place.path}"')
        else:
            subprocess.Popen([f"{root}\\System32\\notepad.exe", str(place.path)])

    def alive(self, window: int) -> bool:
        return bool(self._user.IsWindow(window))

    def title(self, window: int) -> str:
        return self._text("GetWindowTextW", window)

    def close(self, window: int) -> None:
        self._user.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE, as the X of the window sends it.

    def folders(self, window: int) -> list[Path] | None:
        found: list[Path] = []
        try:
            shell = self._client.CreateObject("Shell.Application", dynamic=True)
            shown = shell.Windows()
            for number in range(shown.Count):
                item = shown.Item(number)
                if item is None or int(item.HWND) != window:
                    continue
                address = str(item.LocationURL)
                if not address.lower().startswith("file:///"):
                    raise NotOurs(
                        "The window shows something that is not a folder on this computer"
                    )
                found.append(Path(unquote(urlparse(address).path).lstrip("/")))
        except (OSError, AttributeError, TypeError, ValueError, self._com_error):
            return None
        return found or None

    # ---------- the UI tree ----------
    def tree(self, window: int) -> tuple[Node, list[Node]]:
        try:
            main = self._node(self.automation.ElementFromHandleBuildCache(window, self._request))
            dialogs = [self._node(self.automation.ElementFromHandleBuildCache(w, self._request))
                       for w in self._dialogs(window)]  # fmt: skip
        except (OSError, ValueError, self._com_error) as error:
            raise WindowError(f"The window did not answer: {error}") from None
        if main is None:
            raise WindowError("The window has no UI tree")
        if not dialogs:
            self._add_focused(window, main)
        return main, [d for d in dialogs if d]

    def _dialogs(self, window: int) -> list[int]:
        blocked, found = not self._user.IsWindowEnabled(window), []
        for other in self._tops():
            owner, steps = self._user.GetWindow(other, 4), 0
            while owner and owner != window and steps < 5:
                owner, steps = self._user.GetWindow(owner, 4), steps + 1
            if self._text("GetWindowTextW", other) == box.TITLE:
                continue  # It asks the person, so it is never shown to a program.
            if owner == window and (blocked or self._text("GetClassNameW", other) == "#32770"):
                found.append(other)
        return found[::-1]

    def _add_focused(self, window: int, main: Node) -> None:
        """A field that appears for a moment, such as the one for a new name, can be missing from the
        tree of its window. Windows still says that it has the focus."""
        if any(n.focused and n.role == "textbox" for n in main.walk()):
            return
        try:
            element = self.automation.GetFocusedElementBuildCache(self._alone)
            node = self._node(element, deep=False)
            handle = element.GetCachedPropertyValue(WINDOW)
        except (OSError, ValueError, self._com_error):
            return
        if not node or node.role != "textbox" or not handle or any(n.key == node.key for n in main.walk()):  # fmt: skip
            return
        if self._user.GetAncestor(handle, 2) != window:
            return
        x, y = node.box[0] + node.box[2] / 2, node.box[1] + node.box[3] / 2
        for around in main.walk():  # Only where the files are listed, not in the address bar.
            left, top, width, height = around.box
            if around.role == "list" and left <= x <= left + width and top <= y <= top + height:
                node.focused = True
                around.add(node)
                return

    def _node(self, element: Any, deep: bool = True) -> Node | None:
        if not element:
            return None
        get = element.GetCachedPropertyValue
        role = ROLES.get(get(KIND), "custom")
        if role in SKIP:
            return None
        can = {word for number, word in OFFERS.items() if get(number) is True}
        left, top, width, height = (
            round(v) if abs(v) < 1e6 else 0 for v in get(BOX) or (0, 0, 0, 0)
        )
        node = Node(
            role=role, name=get(NAME) or "", id=get(AUTOMATION_ID) or "", cls=get(CLASS) or "",
            key=tuple(get(RUNTIME_ID) or ()), box=(left, top, width, height),
            enabled=bool(get(ENABLED)), offscreen=bool(get(OFFSCREEN)), focused=bool(get(FOCUSED)),
            dialog=get(IS_DIALOG) is True or (role == "window" and get(MODAL) is True),
            can=frozenset(can), handle=element,
        )  # fmt: skip
        if "toggle" in can:
            node.checked = get(TOGGLED) == 1
        elif "select" in can:
            node.checked = bool(get(SELECTED))
        if "expand" in can and get(EXPANDED) in (0, 1, 2):
            node.expanded = get(EXPANDED) != 0
        if get(HAS_SCROLL) is True and get(SCROLLS) is True:
            node.shows = float(get(SHOWS))
        if role == "textbox" or "value" in can:
            node.readonly = "value" in can and bool(get(READONLY))
            node.value = "(hidden)" if get(PASSWORD) else self._value(node, get)
            if role == "textbox" and node.readonly and "text" not in can:
                node.role = "text"  # A cell of a table that calls itself a field.
        if deep:
            children = element.GetCachedChildren()
            for number in range(children.Length if children else 0):
                if child := self._node(children.GetElement(number)):
                    node.add(child)
        return node

    def _value(self, node: Node, get: Any) -> str:
        if "text" in node.can:
            try:
                said = self._use(node, "text").DocumentRange.GetText(LONGEST_TEXT) or ""
                return said.replace("\r\n", "\n").replace("\r", "\n")
            except (OSError, ValueError, WindowError, self._com_error):
                pass
        return get(VALUE) or "" if "value" in node.can else ""

    # ---------- using a control through its own commands ----------
    def _use(self, node: Node, what: str) -> Any:
        number, interface = PATTERNS[what]
        pattern = node.handle.GetCurrentPattern(number)
        if not pattern:
            raise WindowError(f"this {node.role} doesn't offer {what!r} any more")
        return pattern.QueryInterface(getattr(self.uia, interface))

    def _try(self, work: Any, what: str) -> Any:
        try:
            return work()
        except (OSError, ValueError, self._com_error) as error:
            raise WindowError(f"Windows refused to {what}: {error}") from None

    def press(self, node: Node, count: int) -> None:
        def work() -> None:
            if node.offscreen and "scroll_to" in node.can:
                self._use(node, "scroll_to").ScrollIntoView()
            if node.role in ("listitem", "treeitem", "tab", "radio") and "select" in node.can and count == 1:  # fmt: skip
                self._use(node, "select").Select()
                node.handle.SetFocus()
            elif node.expanded is not None and node.role != "listitem":
                pattern = self._use(node, "expand")
                pattern.Collapse() if node.expanded else pattern.Expand()
            elif "toggle" in node.can:
                self._use(node, "toggle").Toggle()
            elif "invoke" in node.can:
                self._use(node, "invoke").Invoke()
            else:
                raise WindowError(f"this {node.role} can't be pressed without the mouse, which is not used")  # fmt: skip

        self._try(work, "press it")

    def focus(self, node: Node) -> None:
        self._try(lambda: node.handle.SetFocus(), "put the cursor there")

    def set_text(self, node: Node, text: str) -> None:
        self._try(lambda: self._use(node, "value").SetValue(text), "take the text")

    # ---------- the keyboard ----------
    def _hands_off(self, longest: float = 8.0) -> None:
        """Wait until the person has let go of mouse and keyboard, or give up."""
        info, deadline = _LastInput(ctypes.sizeof(_LastInput), 0), time.monotonic() + longest
        while True:
            self._user.GetLastInputInfo(ctypes.byref(info))
            mine = self._my_last_input >= 0 and info.time <= self._my_last_input + 30
            if mine or (self._kernel.GetTickCount() - info.time) % 2**32 >= HANDS_OFF * 1000:
                return
            if time.monotonic() > deadline:
                raise PersonBusy("The mouse or keyboard is in use, so typing stopped. Ask the person to let go for a moment, then run the rest.")  # fmt: skip
            time.sleep(0.1)

    def _to_front(self, window: int) -> None:
        """Keys go to the window in front, so it must be ours, or nothing is pressed."""
        user = self._user
        if user.IsIconic(window):
            user.ShowWindow(window, 9)
        deadline = time.monotonic() + 2.0
        while user.GetForegroundWindow() != window:
            if time.monotonic() > deadline:
                raise WindowError("Windows did not let the window come to the front, so nothing was typed. Ask the person to click it once.")  # fmt: skip
            front = user.GetForegroundWindow()
            theirs = user.GetWindowThreadProcessId(front, None) if front else 0
            me = self._kernel.GetCurrentThreadId()
            joined = bool(theirs and theirs != me and user.AttachThreadInput(me, theirs, True))
            user.BringWindowToTop(window)
            user.SetForegroundWindow(window)
            if joined:
                user.AttachThreadInput(me, theirs, False)
            time.sleep(0.05)

    def _not_while_asking(self) -> None:
        """A key can go astray to a window that has just come up. This one must hear only the person,
        so no key is pressed at all while it is open, whichever NgangTay opened it."""
        if self._user.FindWindowW(box.WINDOW_CLASS, box.TITLE):
            raise NotOurs("A permission question of NgangTay is open. Only the person may answer it, and no key is pressed before that.")  # fmt: skip

    def _send(self, *names: str) -> None:
        """Press keys together: down in this order, up in the opposite one."""
        self._not_while_asking()
        down = [self._stroke(name, 0) for name in names]
        block = [*down, *(self._stroke(name, KEYEVENTF_KEYUP) for name in reversed(names))]
        array = (Input * len(block))(*block)
        if self._user.SendInput(len(block), array, ctypes.sizeof(Input)) != len(block):
            raise WindowError("Windows refused the key")
        self._mine()

    def _stroke(self, name: str, flags: int) -> Input:
        code = KEYS.get(name) or ord(name.upper())
        flags |= 1 if name in EXTENDED else 0
        return Input(INPUT_KEYBOARD, _Union(ki=_Keyboard(code, self._user.MapVirtualKeyW(code, 0), flags, 0, 0)))  # fmt: skip

    def _mine(self) -> None:
        self._my_last_input = self._kernel.GetTickCount()

    def key(self, window: int, combo: str, allowed: Callable[[], None]) -> None:
        names = combo.split("+")
        if any(name not in KEYS and not re.fullmatch(r"[a-z0-9]", name) for name in names):
            raise WindowError(f"unknown key {combo!r}")
        self._hands_off()
        dialogs = self._dialogs(window)
        self._to_front(dialogs[-1] if dialogs else window)
        allowed()
        self._send(*names)
        time.sleep(0.05)

    def letter(self, window: int, char: str) -> None:
        self._hands_off(0)
        if not self.in_front(window):
            raise WindowError("Another window came to the front while typing, so it stopped.")
        if char == "\n":
            self._send("enter")
        else:
            self._not_while_asking()
            self._typer.type(char, 0)
            self._mine()

    def in_front(self, window: int) -> bool:
        return self._user.GetForegroundWindow() == window

    def text(self, node: Node) -> str:
        what = "text" if "text" in node.can else "value"

        def ask() -> str:
            pattern = self._use(node, what)
            return (pattern.DocumentRange.GetText(LONGEST_TEXT) if what == "text" else pattern.CurrentValue) or ""  # fmt: skip

        return self._try(ask, "show the text").replace("\r\n", "\n").replace("\r", "\n")

    def focused(self, node: Node) -> bool:
        return bool(self._try(lambda: node.handle.CurrentHasKeyboardFocus, "say where the cursor is"))  # fmt: skip

    def selected(self, node: Node) -> bool | None:
        try:
            return bool(self._use(node, "select").CurrentIsSelected)
        except (OSError, ValueError, WindowError, self._com_error):
            return None
