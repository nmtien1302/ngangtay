"""Windows apps for the engine: every step is checked against the rules in `apps` first.

A control is used through the commands that it offers itself, so the mouse is never touched. The
keyboard is used only for what has no such command, and only while the person's hands are off it.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from ...core import SurfaceError
from ...execution.values import norm
from ...safety.words import HARMLESS
from . import apps
from .apps import NotAllowed, NotOurs, Place, WindowError
from .tree import ACTIVE, Node, Refs, Tree, outline


class System(Protocol):
    """What Windows is asked for. `system.Windows` is the real one."""

    def windows(self, app: apps.App) -> set[int]:
        """The windows of an app that a person can see now."""

    def open(self, place: Place) -> None: ...

    def alive(self, window: int) -> bool: ...

    def title(self, window: int) -> str: ...

    def folders(self, window: int) -> list[Path] | None:
        """The folders that a File Explorer window has open, one for each of its tabs."""

    def tree(self, window: int) -> tuple[Node, list[Node]]:
        """The window, and the dialogs that belong to it."""

    def press(self, node: Node, count: int) -> None: ...

    def focus(self, node: Node) -> None: ...

    def set_text(self, node: Node, text: str) -> None: ...

    def key(self, window: int, combo: str, allowed: Callable[[], None]) -> None:
        """Press a key once the person has let go. `allowed` is called right before, and may raise."""

    def letter(self, window: int, char: str) -> None:
        """Type one character in the window in front, or raise when the person uses the machine."""

    def in_front(self, window: int) -> bool: ...

    def text(self, node: Node) -> str:
        """What a field holds at this moment."""

    def focused(self, node: Node) -> bool: ...

    def selected(self, node: Node) -> bool | None:
        """Is this tab the selected one? None when Windows doesn't say."""

    def close(self, window: int) -> None: ...


class WindowsSurface:
    OPENS = 15.0
    """How long a window may take to appear, in seconds."""
    TAKES = 2.0
    """How long a field may take to show a character that was typed, in seconds."""
    gone = False

    def __init__(self, folder: Path, system: System | None = None):
        self.folder = folder.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        if system is None:
            from .system import Windows

            system = Windows()
        self.system = system
        self.native: list[str] = []
        self.refs = Refs()
        self.opened: dict[int, Place] = {}
        """The windows this session opened. No other window is ever read or used."""
        self.window = 0
        self._changed, self._seen = time.monotonic(), ""
        self._aimed: tuple[tuple[int, int], Node] | None = None
        self._field: Node | None = None
        self._tab: Node | None = None
        """The tab of the file, when Notepad has tabs. The others belong to the person."""
        self.steps: list[dict[str, Any]] = []
        self._agreed = ""
        """What a key was going to do when it went through the permission gate. It may do that once."""

    # ---------- the window in use ----------
    @property
    def place(self) -> Place:
        if not self.window:
            raise WindowError(f"No window is open. Open one with goto: {apps.ADDRESSES}")
        return self.opened[self.window]

    @property
    def address(self) -> str:
        if not self.window:
            return ""
        place = self.place
        return f"{place.app.name}: {place.path.name if place.path else place.page}"

    @property
    def here(self) -> Path | None:
        """The folder that the window shows now."""
        if self.place.app.name != "explorer":
            return None
        folders = self.system.folders(self.window)
        if not folders:
            raise NotOurs("Windows doesn't say which folder this window shows")
        for path in folders:
            if path.resolve() != self.folder and self.folder not in path.resolve().parents:
                raise NotOurs(f"The window left the folder {self.folder}. Open it again with goto.")
        return folders[0].resolve()

    def _check(self) -> None:
        """Is this still the window, the file and the folder that were opened?"""
        place = self.place
        if not self.system.alive(self.window):
            self.opened.pop(self.window, None)
            self.window = 0
            raise WindowError("The window was closed. Open it again with goto.")
        if place.app.name == "notepad" and not self._shows(self.window, place):
            raise NotOurs(f"Notepad shows another tab than {place.path.name}")
        _ = self.here

    def _shows(self, window: int, place: Place) -> bool:
        """Does the title of this Notepad name the file? Windows may hide the ".txt"."""
        name = f"{re.escape(place.path.stem)}(?:{re.escape(place.path.suffix)})?"
        title = unicodedata.normalize("NFC", self.system.title(window))
        return bool(re.match(rf"[*●•]?\s*{name}(?:\s+[-–—]\s|$)", title, re.IGNORECASE))

    def _on_our_tab(self) -> None:
        """Quick enough to be asked before every character. Raises when another tab is in front."""
        place = self.place
        if place.app.name != "notepad":
            return
        problem = NotOurs(f"Notepad shows another tab than {place.path.name}, so nothing more was typed")  # fmt: skip
        if not self._shows(self.window, place):
            raise problem
        if self._tab:
            selected = self.system.selected(self._tab)
            if selected is None:  # Notepad made a new row for the tab, so look for it again.
                self._tab = self._own_tab(self.system.tree(self.window)[0])
                selected = True
            if not selected:
                raise problem

    def _own_tab(self, window: Node) -> Node | None:
        """The selected tab. It must be the only one with the name of the file, because the title of
        the window can't tell two of them apart."""
        name = self.place.path.name
        tabs = [n for n in window.walk() if n.role == "tab"]
        same = [n for n in tabs if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", n.name)]
        chosen = [n for n in tabs if n.checked]
        if len(same) > 1 or len(chosen) > 1 or (same and chosen and same != chosen):
            raise NotOurs(f"Notepad has another tab named {name}, or shows another tab")
        return chosen[0] if chosen else None

    def tree(self) -> Tree:
        self._check()
        window, dialogs = self.system.tree(self.window)
        if self.place.app.name == "notepad":
            self._tab = self._own_tab(window)
        root = Node("screen", self.system.title(self.window), key=("screen", self.window))
        for dialog in dialogs:
            dialog.dialog = True
        parts = self.place.app.parts(window)
        inner = [n for n in window.walk() if n.dialog and n is not window]
        inner = [n for n in inner[-1:] if not any(part in n.up() for part in parts)]
        root.children = [*parts, *inner, *dialogs]
        for node in root.children:
            node.parent = root  # What is around the shown parts is not shown, so it ends here.
        now = "\n".join(line for node in root.children for line in outline(node))
        if now != self._seen:
            self._seen, self._changed = now, time.monotonic()
        return Tree(root, self.refs, round((time.monotonic() - self._changed) * 1000))

    def ready(self, quiet: float = 0.12, longest: float = 3.0) -> None:
        if not self.window:
            return
        deadline = time.monotonic() + longest
        while self.tree().quiet < quiet * 1000 and time.monotonic() < deadline:
            time.sleep(0.04)

    def waiting_for_server(self) -> bool:
        return False

    def just_answered(self, within: float) -> bool:
        return False

    # ---------- opening ----------
    def address_of(self, address: str) -> str:
        apps.place(address, self.folder)
        return address

    def goto(
        self,
        address: str,
        seconds: float | None = None,
        again: bool = True,
        old_page: float | None = None,
    ) -> dict[str, Any]:
        place = apps.place(address, self.folder)
        for window, before in self.opened.items():
            same = (before.app, before.path, before.page) == (place.app, place.path, place.page)
            if same and self.system.alive(window):
                self.window = window
                self._check()
                return {"already_open": True}
        seen = self.system.windows(place.app)
        if place.app.name != "explorer" and seen - set(self.opened):
            # These two apps would open the page inside the window that the person already has.
            raise NotOurs(f"{place.app.name} is open already, and that window belongs to the person. "
                          "Ask them to close it first.")  # fmt: skip
        if place.app.name == "notepad" and not place.path.exists():
            place.path.touch()
        self.system.open(place)
        deadline = time.monotonic() + (seconds or self.OPENS)
        while not (new := self._opened_for(place, seen)):
            if time.monotonic() > deadline:
                raise WindowError(f"No new window of {place.app.name} appeared within {seconds or self.OPENS:g} s")  # fmt: skip
            time.sleep(0.05)
        self.window, self._tab = max(new), None
        self.opened[self.window] = place
        while True:  # The window is there before what it shows.
            try:
                if any(n.role in ACTIVE | {"text", "list"} for n in self.tree().root.walk()):
                    break
                problem = f"{place.app.name} opened, but its UI tree shows nothing that can be used"
            except WindowError as error:
                if not self.window:
                    raise
                problem = str(error)
            if time.monotonic() > deadline:
                raise WindowError(problem)
            time.sleep(0.1)
        self.ready(0.3, 3.0)
        return {}

    def _opened_for(self, place: Place, seen: set[int]) -> set[int]:
        """The new window, or the one of this session in which Notepad opened the file as a new tab."""
        now = self.system.windows(place.app)
        if place.app.name != "notepad":
            return now - seen
        return now - seen or {w for w in now & set(self.opened) if self._shows(w, place)}

    # ---------- questions ----------
    def ask(self, question: str, *args: Any) -> Any:
        answer = getattr(self, f"_ask_{question}", None)
        if answer:
            return answer(*args)
        tree = self.tree()
        plain = {"read": tree.read, "test": tree.test, "inspect": tree.inspect, "paged": tree.paged,
                 "within": tree.within, "ticked": tree.ticked, "layer": tree.layer_info}  # fmt: skip
        return plain[question](*args)

    def _ask_see(self, options: dict | None = None) -> str:
        if not self.window:
            return f"No window is open. Open one with goto: {apps.ADDRESSES}"
        options = options or {}
        return self.tree().see(options.get("within"), options.get("max"))

    def _ask_locate(self, target: Any) -> dict[str, Any]:
        tree = self.tree()
        spot, node = tree.locate(target)
        self._aimed = ((spot["x"], spot["y"]), node) if node else None
        return spot

    def _ask_about(self, ref: str, x: float, y: float) -> dict[str, Any] | None:
        """What the permission gate must know about the control that was just located."""
        if not self._aimed or self._aimed[0] != (x, y):
            return None
        node = self._aimed[1]
        dialog = next((n for n in node.up() if n.dialog), None)
        # `apps` lets through only presses that change nothing, whatever the name of a file says.
        # The exception is a dialog, where only the button that leaves things alone is free.
        calm = not dialog or HARMLESS.fullmatch(norm(node.name))
        return self._about(ref, node.name, node.role == "button" and not calm, dialog) | {
            "role": node.role
        }

    def _ask_tell(self, ref: str) -> dict[str, Any]:
        return self._about(ref, self._node(ref).name, False, None)

    def _about(
        self, ref: str | None, name: str, final: bool, dialog: Node | None
    ) -> dict[str, Any]:
        near = dialog.text[:160] if dialog else str(self.here or "")
        return {"ref": ref, "name": name, "final": final, "site": self.place.app.name, "near": near,
                "layer": self.refs.of(dialog) if dialog else None}  # fmt: skip

    def _node(self, ref: str) -> Node:
        node = self.tree().by_ref(ref)
        if not node:
            raise WindowError("that element is gone")
        return node

    def _ask_focusAll(self, ref: str) -> dict[str, Any]:
        node = self._node(ref)
        why = self.place.app.refuse_text(node)
        if not why and node.role != "textbox":
            why = f"a {node.role} can't take text"
        if not why and node.readonly:
            why = "this field is read only"
        if why:
            return {"ok": False, "why": why}
        if not node.focused:
            self.system.focus(node)
        self._field = node
        return {"ok": True, "empty": not node.value}

    def _ask_valueOf(self, ref: str) -> str | None:
        return self._node(ref).value

    def _ask_checked(self, ref: str) -> bool:
        return bool(self._node(ref).checked)

    def _ask_choose(self, ref: str, wanted: str) -> dict[str, Any]:
        return {"ok": False, "why": "lists to choose from can't be used in this version"}

    def _ask_fileBox(self, target: Any) -> dict[str, Any]:
        return {"status": "error", "why": "Windows apps have no file inputs"}

    def _ask_keyPresses(self, combo: str) -> dict[str, Any] | None:
        """What this key would do that needs the person's yes."""
        key, tree = _key(combo), self.tree()
        focus = self._focus(tree)
        if tree.layer and key in ("enter", "space"):
            name = norm(focus.name) if focus and tree.layer in focus.up() else ""
            return self._about(None, f"Confirm (xác nhận) {name}".strip(), True, tree.layer)
        self._agreed = self._key_does(key, focus, tree)
        return self._about(None, self._agreed, True, None) if self._agreed else None

    def _key_does(self, key: str, focus: Node | None, tree: Tree) -> str:
        """What the key would do that may not be undoable, looked up at the moment it is pressed."""
        return self.place.app.key_does(key, focus, self.place) or ""

    @staticmethod
    def _focus(tree: Tree) -> Node | None:
        found = [n for n in tree.root.walk() if n.focused]
        return found[-1] if found else None

    # ---------- actions ----------
    def click(self, x: float, y: float, count: int = 1) -> None:
        if not self._aimed or self._aimed[0] != (x, y):
            raise WindowError(
                "A control is pressed right after it was located, and by nothing else."
            )
        node, self._aimed = self._aimed[1], None
        self._check()
        in_dialog = any(n.dialog for n in node.up())
        if in_dialog and node.role == "button":
            harmless = HARMLESS.fullmatch(norm(node.name))
            why = None if harmless or self.place.app.name != "settings" else "Settings can only be looked at"  # fmt: skip
        else:
            why = self.place.app.refuse_press(node, count, self.here)
        if why:
            raise NotAllowed(why)
        if node.role == "textbox":
            if not node.focused:
                self.system.focus(node)
            return
        self.system.press(node, count)

    def move(self, x: float, y: float) -> None:
        """There is no pointer to move."""

    def insert(self, text: str) -> None:
        node, self._field = self._field, None
        if not node:
            raise WindowError("no field is ready for text")
        self._check()
        self.steps = []
        text = text.replace("\r\n", "\n")
        why = self._give(node, text)
        if self.place.app.name == "notepad":
            if why:
                raise WindowError(f"Notepad did not take the text: {why}")
            self._mark_changed(node, text)
        elif why:
            self.system.focus(node)
            self._type(node, text)

    def note(self, step: str, node: Node | None = None) -> None:
        """Remember when each part of the last `insert` happened, to find out why one failed."""
        held = None if node is None else len(self.system.text(node))
        self.steps.append({"ms": round(time.perf_counter() * 1000), "step": step, "characters": held,
                           "marked": self._marked()})  # fmt: skip

    def _marked(self) -> bool:
        """Does Notepad say that its file has changed?"""
        return bool(re.match(r"[*●•]", self.system.title(self.window)))

    def may_type(self, node: Node) -> None:
        """Asked before every key that is meant for a field. Raises when it would go elsewhere."""
        self._on_our_tab()
        if not self.system.focused(node):
            raise WindowError("The field lost the cursor, so nothing more was typed")

    def _shows_text(self, node: Node, text: str) -> bool:
        """Wait until the field holds exactly this. Some fields always show one more line end."""
        deadline = time.monotonic() + self.TAKES
        while self.system.text(node) not in (text, text + "\n"):
            if time.monotonic() > deadline:
                return False
            time.sleep(0.01)
        return True

    def _mark_changed(self, node: Node, text: str) -> None:
        """Notepad saves only a file that it holds for changed, and a text that was handed to the
        field doesn't count. A space and a backspace do, as ordinary keys and not as characters."""
        self.note("handed over", node)
        if self._marked():
            return
        self.system.focus(node)
        for key, wanted in (("ctrl+end", text), ("space", text + " "), ("backspace", text)):
            self.system.key(self.window, key, lambda: self.may_type(node))
            shown = self._shows_text(node, wanted)
            self.note(key, node)
            if not shown:
                raise WindowError(f"After {key} the field holds {self.steps[-1]['characters']} characters "
                                  f"instead of {len(wanted)}, so nothing more was typed")  # fmt: skip
        deadline = time.monotonic() + self.TAKES
        while not self._marked():
            if time.monotonic() > deadline:
                raise WindowError("Notepad still doesn't hold the file for changed, so it can't be saved")  # fmt: skip
            time.sleep(0.02)
        self.note("marked as changed", node)

    def _type(self, node: Node, text: str) -> None:
        """Replace what the field holds, one character at a time: the next one is typed only when the
        field shows the one before. Keys that wait can turn into copies of the newest one."""

        def allowed() -> None:
            self.may_type(node)

        self.system.key(self.window, "ctrl+a", allowed)
        if not text:
            self.system.key(self.window, "delete", allowed)
            return
        end = None  # Some fields always show one more line end after the text.
        for number, char in enumerate(text, 1):
            allowed()
            self.system.letter(self.window, char)
            wanted, deadline = text[:number], time.monotonic() + self.TAKES
            while (held := self.system.text(node)) not in ([wanted + end] if end is not None else [wanted, wanted + "\n"]):  # fmt: skip
                if time.monotonic() > deadline:
                    raise WindowError(f"The field did not take character {number} of {len(text)} as typed: it "
                                      f"holds {len(held)} characters. Typing stopped there.")  # fmt: skip
                time.sleep(0.002)
            end = held[len(wanted) :]

    def _give(self, node: Node, text: str) -> str | None:
        """Hand the text to the field itself. The answer is why the field did not take it, or None."""
        if "value" not in node.can:
            return "the field has no command to set its text"
        try:
            self.system.set_text(node, text)
        except WindowError as error:
            return str(error)
        if not self._reads(node, text, 0.5):
            now = self.tree().by_ref(self.refs.of(node))
            return f"set {len(text)} characters, but the field shows {len(now.value or '') if now else 'nothing'}"
        return None

    def _reads(self, node: Node, text: str, longest: float) -> bool:
        ref, deadline = self.refs.of(node), time.monotonic() + longest
        while True:
            now = self.tree().by_ref(ref)
            if now and norm(now.value) == norm(text):
                return True
            if time.monotonic() > deadline:
                return False
            time.sleep(0.04)

    def key(self, combo: str) -> None:
        key = _key(combo)
        if key == "delete" and self._field:  # The engine empties a field.
            return self.insert("")
        tree = self.tree()
        focus = self._focus(tree)
        if not tree.layer:
            if why := self.place.app.refuse_key(key, focus, self.here):
                raise NotAllowed(why)
            does = self._key_does(key, focus, tree)
            if does and self._agreed != does:
                raise NotAllowed(f"{combo} needs the person's yes")
            if key == "ctrl+s" and focus and focus.role == "textbox":
                self.place.saves(self.system.text(focus))
        elif key not in ("escape", "tab", "enter", "space"):
            raise NotAllowed("a dialog is open")
        self._agreed = ""
        self.system.key(self.window, key, self._on_our_tab)
        return None

    def set_files(self, ref: str, paths: list[str]) -> None:
        raise NotAllowed("Windows apps have no file inputs")

    def close(self) -> None:
        """Close what this session opened, but never a text that is not saved."""
        for window, place in self.opened.items():
            try:
                if not self.system.alive(window):
                    continue
                if place.app.name == "notepad":
                    title = self.system.title(window)
                    tabs = [n for n in self.system.tree(window)[0].walk() if n.role == "tab"]
                    unsaved = re.match(r"[*●•]", title)
                    if len(tabs) > 1 or unsaved or not self._shows(window, place):
                        continue
                self.system.close(window)
            except SurfaceError:
                continue
        self.opened.clear()
        self.window = 0


def _key(combo: str) -> str:
    """One spelling for each key: "Ctrl + Shift+N" is "ctrl+shift+n"."""
    same = {"control": "ctrl", "return": "enter", "esc": "escape", "del": "delete"}
    parts = [part.strip().lower().removeprefix("arrow") for part in combo.split("+")]
    parts = [same.get(part, part) for part in parts]
    return "+".join([*sorted(parts[:-1]), parts[-1]])
