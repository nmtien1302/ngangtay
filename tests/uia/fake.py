"""A stand-in for Windows: windows made of plain nodes, over real files in a temporary folder.

It was written from documents and from Wine, not from a recording of the real apps. It checks the
logic, not whether Windows really names things this way.
"""

from __future__ import annotations

from pathlib import Path

from ngangtay.adapters.uia.apps import WindowError
from ngangtay.adapters.uia.tree import Node

BUILD = "26300.1234"


class FakeWindows:
    def __init__(self, takes_text=True, front=True, reads_every=0):
        self.open_windows: dict[int, dict] = {}
        self.takes_text, self.front = takes_text, front
        self.reads_every = reads_every
        """The box looks at the typed keys only once in so many, or when it is left alone. Keys that
        wait then all turn into the newest one, as in the Notepad of Windows 11."""
        self.waiting: list[str] = []
        self.looks = 0
        self.all_selected = False
        self.others: list[str] = []
        """Tabs of the person that Notepad has opened again."""
        self.typed_count = 0
        self.after_letter = lambda count: None
        self.after_key = lambda combo: None
        self.loses = 0
        """The number of the typed character that never arrives."""
        self.holds = 0
        """The number of the one that arrives only when another key is pressed."""
        self.held = ""
        self.log: list[str] = []
        self._next = 100

    def _add(self, kind: str, **state) -> int:
        self._next += 1
        self.open_windows[self._next] = {"kind": kind, "dialog": None, **state}
        return self._next

    def windows(self, app):
        return {w for w, s in self.open_windows.items() if s["kind"] == app.name}

    def open(self, place):
        self.log.append(f"open {place.app.name}")
        if place.app.name == "notepad":
            text = place.path.read_text("utf-8")
            mine = [s for s in self.open_windows.values() if s["kind"] == "notepad"]
            if mine:  # A second file comes as a new tab in the same window.
                self.others.append(mine[0]["path"].name)
                mine[0].update(path=place.path, text=text, dirty=False)
                return
            self._add("notepad", path=place.path, text=text, dirty=False, other_tab=False)
        elif place.app.name == "explorer":
            self._add("explorer", path=place.path, rename=None, chosen=None, draft="")
        else:
            self._add("settings", section=False, toggled=False)

    def alive(self, window):
        return window in self.open_windows

    def title(self, window):
        state = self.open_windows[window]
        if state["kind"] == "notepad":
            if state["other_tab"]:
                return "my diary - Notepad"
            return f"{'*' if state['dirty'] else ''}{state['path'].name} - Notepad"
        return state["path"].name if state["kind"] == "explorer" else "Settings"

    def folders(self, window):
        return [self.open_windows[window]["path"]]

    def close(self, window):
        self.log.append(f"close {self.open_windows.pop(window)['kind']}")

    # ---------- trees ----------
    def tree(self, window):
        state = self.open_windows[window]
        self._read_keys(state)
        root = Node("window", self.title(window), key=(window,))
        getattr(self, f"_{state['kind']}")(window, state, root)
        return root, [state["dialog"]] if state["dialog"] else []

    def _notepad(self, window, state, root):
        tabs = Node("tabs", key=(window, 1))
        for number, name in enumerate([*self.others, state["path"].name]):
            tabs.add(Node("tab", name, key=(window, 2, number), can=frozenset({"select"}),
                          checked=(name == state["path"].name) != state["other_tab"]))  # fmt: skip
        root.add(tabs)
        root.add(
            Node("menuitem", "File", key=(window, 3), can=frozenset({"expand"}), expanded=False)
        )
        can = {"text", "value"} if self.takes_text else {"text"}
        root.add(Node("textbox", "Text editor", value=state["text"], key=(window, 4),
                      can=frozenset(can), focused=True))  # fmt: skip

    def _explorer(self, window, state, root):
        root.add(Node("tree", "Navigation", key=(window, 1)).add(
            Node("treeitem", "Secret family folder", key=(window, 2), can=frozenset({"select"}))))  # fmt: skip
        root.add(Node("textbox", "Address", value=str(state["path"]), key=(window, 3)))
        view = Node("list", "Items View", cls="UIItemsView", key=(window, 4), box=(0, 0, 400, 400))
        for number, path in enumerate(sorted(state["path"].iterdir())):
            item = Node("listitem", path.name, key=(window, 5, path.name), checked=state["chosen"] == path.name,
                        focused=state["chosen"] == path.name and state["rename"] is None,
                        can=frozenset({"select", "invoke", "scroll_to"}), box=(0, number * 20, 400, 20))  # fmt: skip
            item.add(Node("text", "Type", value="File folder" if path.is_dir() else "File",
                          key=(window, 6, path.name)))  # fmt: skip
            view.add(item)
        if state["rename"] is not None:
            view.add(Node("textbox", value=state["draft"], key=(window, 7, state["rename"]),
                          focused=True,
                          can=frozenset({"value"} if self.takes_text else {"text"})))  # fmt: skip
        root.add(
            Node("pane", "Shell Folder View", cls="SHELLDLL_DefView", key=(window, 8)).add(view)
        )

    def _settings(self, window, state, root):
        root.add(Node("listitem", "Sound", key=(window, 1), can=frozenset({"select"})))
        root.add(
            Node("button", "Dark mode", key=(window, 2), can=frozenset({"toggle"}), checked=False)
        )
        about = Node("group", "Windows specifications", key=(window, 3), can=frozenset({"expand"}),
                     expanded=state["section"])  # fmt: skip
        if state["section"]:
            about.add(Node("text", f"OS build {BUILD}", key=(window, 4), offscreen=True))
        root.add(about)

    # ---------- actions ----------
    def _state(self, node):
        in_dialog = [s for s in self.open_windows.values() if s["dialog"] in node.up()]
        return in_dialog[0] if in_dialog else self.open_windows[node.key[0]]

    def press(self, node, count):
        self.log.append(f"press {node.role} {node.name} x{count}")
        state = self._state(node)
        if node.role == "button":
            state["dialog"] = None
            return
        if state["kind"] == "settings":
            assert node.can == {"expand"}, "something in Settings was changed"
            state["section"] = True
        elif state["kind"] == "explorer":
            if count == 2:
                state["path"], state["chosen"] = state["path"] / node.name, None
            else:
                state["chosen"] = node.name

    def focus(self, node):
        self.log.append(f"focus {node.role}")

    def set_text(self, node, text):
        if "value" not in node.can:
            raise WindowError("refused")
        self.log.append("set_text")
        self._write(node.key[0], text)
        if "dirty" in self._state(node):  # Notepad doesn't count this as a change.
            self._state(node)["dirty"] = False

    def text(self, node):
        state = self._state(node)
        self.looks += 1
        if self.looks % 3 == 0 or not self.reads_every:
            self._read_keys(state)
        return state["text"] if state["kind"] == "notepad" else state["draft"]

    def in_front(self, window):
        return self.front

    def focused(self, node):
        return True

    def selected(self, node):
        return not self._state(node)["other_tab"]

    def _read_keys(self, state):
        window = next(w for w, s in self.open_windows.items() if s is state)
        if self.waiting:
            held = state["text"] if state["kind"] == "notepad" else state["draft"]
            self._write(window, held + self.waiting[-1] * len(self.waiting))
            self.waiting.clear()

    def letter(self, window, char):
        if not self.front:
            raise WindowError("not in front")
        if self.all_selected:
            self._write(window, "")
            self.all_selected = False
        self.log.append("letter")
        self.typed_count += 1
        if self.typed_count in (self.loses, self.holds):
            self.held = char if self.typed_count == self.holds else ""
            return
        self.waiting.append(char)
        if len(self.waiting) >= (self.reads_every or 1):
            self._read_keys(self.open_windows[window])
        self.after_letter(self.typed_count)

    def _write(self, window, text):
        state = self.open_windows[window]
        if state["kind"] == "notepad":
            state["text"], state["dirty"] = text, True
        else:
            state["draft"] = text

    def key(self, window, combo, allowed):
        allowed()
        self.log.append(f"key {combo}")
        state = self.open_windows[window]
        if self.held:
            self._write(window, state["text"] + self.held)
            self.held = ""
        if combo in ("space", "backspace"):
            text = state["text"]
            state.update(text=text + " " if combo == "space" else text[:-1], dirty=True)
        elif combo == "ctrl+a":
            self.all_selected = True
        elif combo == "ctrl+s" and state["dirty"]:
            state["path"].write_text(state["text"], "utf-8")
            state["dirty"] = False
        elif combo == "ctrl+shift+n":
            (state["path"] / "New folder").mkdir()
            state["rename"] = state["draft"] = state["chosen"] = "New folder"
        elif combo == "f2":
            state["rename"] = state["draft"] = state["chosen"]
        elif combo == "delete":
            (state["path"] / state["chosen"]).rmdir()
            state["chosen"] = None
        elif combo == "enter" and state["rename"] is not None:
            (state["path"] / state["rename"]).rename(state["path"] / state["draft"])
            state["chosen"], state["rename"] = state["draft"], None
        elif combo == "enter":
            state["path"], state["chosen"] = state["path"] / state["chosen"], None
        self.after_key(combo)


def dialog(text: str, *buttons: str) -> Node:
    box = Node("window", "Question", key=("d", 0))
    box.add(Node("text", text, key=("d", 1)))
    for number, name in enumerate(buttons):
        box.add(Node("button", name, key=("d", 2, number), can=frozenset({"invoke"})))
    return box


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())
