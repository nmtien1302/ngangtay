"""The Windows apps that may be opened, and what may be done in each. Everything else is refused.

The rules are lists of what is allowed, not of what is forbidden: the menus of these apps can open
other folders, run programs and change settings, and their names change with the system's language.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ...core import SurfaceError
from ...execution.values import norm
from .tree import Node

MOVES = {"up", "down", "left", "right", "home", "end", "pageup", "pagedown", "tab", "escape"}


class WindowError(SurfaceError):
    reason = "window"


class NotAllowed(WindowError):
    """This step is outside what this version may do."""

    reason = "not_allowed"


class NotOurs(WindowError):
    """The window shows something that this program did not open."""

    reason = "not_ours"


class PersonBusy(WindowError):
    """The person is using the mouse or the keyboard, so the program lets go."""

    reason = "person_busy"


@dataclass
class Place:
    """Something to open: an app, and a file, a folder or a page in it."""

    app: App
    path: Path | None = None
    page: str = ""
    held_text: bool = False
    """The file was there before, with something in it."""
    ours: set[str] = field(default_factory=set)
    """What this session has saved in the file."""

    def saves(self, text: str) -> None:
        self.ours.add(_plain(text))

    def overwrites(self) -> bool:
        """Would saving now replace a text that this session did not write? The file on the disk is
        asked, because somebody may have changed it since it was opened."""
        if self.held_text:
            return True
        try:
            data = self.path.read_bytes()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        if not data:
            return False
        try:
            text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        except UnicodeError:
            return True
        return _plain(text) not in self.ours


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


class App:
    name = ""
    window_class = ""
    keys: frozenset[str] = frozenset()

    def place(self, rest: str, folder: Path) -> Place:
        raise NotImplementedError

    def parts(self, window: Node) -> list[Node]:
        """What of the window is shown. The rest holds names that are none of the AI's business."""
        return [window]

    def refuse_press(self, node: Node, count: int, here: Path | None) -> str | None:
        return "nothing can be pressed in this app"

    def refuse_text(self, node: Node) -> str | None:
        return "nothing can be typed in this app"

    def key_does(self, key: str, focus: Node | None, place: Place) -> str | None:
        """What a key would do that may not be undoable, in words, or None."""
        return None

    def refuse_key(self, key: str, focus: Node | None, here: Path | None) -> str | None:
        if key not in self.keys:
            return f"the key {key!r} is not used in {self.name}; allowed: {', '.join(sorted(self.keys)) or 'none'}"  # fmt: skip
        return None


def inside(folder: Path, name: str) -> Path:
    path = (folder / name.strip().strip('"')).resolve()
    if path != folder and folder not in path.parents:
        raise NotAllowed(f"only what is inside {folder} can be opened")
    return path


class Notepad(App):
    name = "notepad"
    window_class = "Notepad"
    keys = frozenset(MOVES | {"ctrl+s", "enter", "backspace", "delete", "ctrl+home", "ctrl+end"})
    SUFFIXES = (".txt", ".md", ".csv")

    def place(self, rest: str, folder: Path) -> Place:
        if not rest.strip():
            raise NotAllowed("name the file, such as notepad:note.txt")
        path = inside(folder, rest)
        if path.suffix.lower() not in self.SUFFIXES:
            raise NotAllowed(f"Notepad opens only {', '.join(self.SUFFIXES)} files here")
        return Place(self, path, held_text=path.is_file() and path.stat().st_size > 0)

    def parts(self, window: Node) -> list[Node]:
        return [n for n in window.walk() if n.role == "textbox"]

    def refuse_press(self, node: Node, count: int, here: Path | None) -> str | None:
        return None if node.role == "textbox" else "use the keys instead of the menus, such as ctrl+s to save"  # fmt: skip

    def refuse_text(self, node: Node) -> str | None:
        return None

    def key_does(self, key: str, focus: Node | None, place: Place) -> str | None:
        if key == "ctrl+s" and place.overwrites():
            return f"Overwrite (ghi đè) {place.path.name}"
        return None


class Explorer(App):
    name = "explorer"
    window_class = "CabinetWClass"
    keys = frozenset(MOVES | {"ctrl+shift+n", "f2", "f5", "enter", "delete"})
    LISTS = ("SHELLDLL_DefView", "UIItemsView")

    def place(self, rest: str, folder: Path) -> Place:
        path = inside(folder, rest or ".")
        if not path.is_dir():
            raise NotAllowed(f"there is no folder {path}")
        return Place(self, path)

    def parts(self, window: Node) -> list[Node]:
        """The list of files. The tree beside it and the bars above it name other folders."""
        for wanted in self.LISTS:
            if found := [n for n in window.walk() if n.cls == wanted]:
                return found[:1]
        return []

    def refuse_press(self, node: Node, count: int, here: Path | None) -> str | None:
        if node.role == "textbox":
            return None
        if node.role != "listitem":
            return "only the items of the list can be pressed; use keys for the rest, such as ctrl+shift+n for a new folder and f2 to rename"  # fmt: skip
        if count > 1 and not (here and (here / norm(node.name)).is_dir()):
            return "only folders are opened, not files"
        return None

    def refuse_text(self, node: Node) -> str | None:
        return None

    def key_does(self, key: str, focus: Node | None, place: Place) -> str | None:
        if key == "delete" and not (focus and focus.role == "textbox"):
            what = norm(focus.name) if focus and focus.role == "listitem" else "?"
            return f"Delete (xóa) {what}"
        return None

    def refuse_key(self, key: str, focus: Node | None, here: Path | None) -> str | None:
        if why := super().refuse_key(key, focus, here):
            return why
        if key == "enter" and not (focus and focus.role == "textbox"):
            if not focus or focus.role != "listitem":
                return "Enter works here only on a name being typed or on a folder in the list"
            return self.refuse_press(focus, 2, here)
        return None


class Settings(App):
    """To look only. The one thing that can be pressed is a closed section, to open it."""

    name = "settings"
    window_class = "ApplicationFrameWindow"

    def place(self, rest: str, folder: Path) -> Place:
        page = rest.strip() or "about"
        if not re.fullmatch(r"[a-z][a-z0-9-]*", page):
            raise NotAllowed("name a page of Settings, such as settings:about")
        return Place(self, page=page)

    def refuse_press(self, node: Node, count: int, here: Path | None) -> str | None:
        changes = node.can & {"toggle", "select", "value"} or node.role in ("combobox", "checkbox")
        if node.expanded is False and not changes:
            return None
        return "Settings can only be looked at in this version. Tell the person what to change"

    def refuse_text(self, node: Node) -> str | None:
        return "Settings can only be looked at in this version"


APPS: dict[str, App] = {app.name: app for app in (Notepad(), Explorer(), Settings())}
ADDRESSES = "notepad:FILE.txt, explorer:FOLDER (empty for the shared folder), settings:PAGE (such as about)"  # fmt: skip


def place(address: str, folder: Path) -> Place:
    name, _, rest = address.strip().partition(":")
    if name.lower() not in APPS:
        raise NotAllowed(f"this address opens nothing here. Known: {ADDRESSES}")
    return APPS[name.lower()].place(rest, folder)
