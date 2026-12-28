"""Finds and reads controls in a tree that was taken from a window in one go.

The answers have the same shape as those of `page.js`, so the engine can't tell the two apart.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from ...execution.values import norm

FIELDS = {"textbox", "combobox", "checkbox", "radio", "slider", "spinbutton"}
ACTIVE = FIELDS | {"button", "link", "tab", "menuitem", "listitem", "treeitem"}
PLAIN = {"text", "pane", "group", "screen", "custom"}
"""Roles that say little. A target finds such an element by name only if it asks for the role."""
KEYS = ("ref", "role", "name", "label", "text", "id", "class", "focused", "within", "nth", "exact",
        "has_text", "self")  # fmt: skip
CONDITIONS = "visible, gone, count, text, value, checked, page_has, page_lacks, all, any, not"


@dataclass(eq=False)
class Node:
    role: str
    name: str = ""
    value: str | None = None
    id: str = ""
    cls: str = ""
    key: tuple = ()
    """What Windows calls this element for as long as it exists."""
    box: tuple[int, int, int, int] = (0, 0, 0, 0)
    """Left, top, width and height."""
    enabled: bool = True
    offscreen: bool = False
    focused: bool = False
    readonly: bool = False
    dialog: bool = False
    checked: bool | None = None
    """Ticked, or selected."""
    expanded: bool | None = None
    shows: float | None = None
    """How many percent of a list that scrolls are on screen."""
    can: frozenset[str] = frozenset()
    """What it lets a program do without the mouse: invoke, toggle, select, expand, value, scroll_to."""
    children: list[Node] = field(default_factory=list)
    parent: Node | None = None
    handle: Any = None

    def add(self, *children: Node) -> Node:
        for child in children:
            child.parent = self
            self.children.append(child)
        return self

    def walk(self) -> Iterator[Node]:
        yield self
        for child in self.children:
            yield from child.walk()

    def up(self) -> Iterator[Node]:
        node: Node | None = self
        while node:
            yield node
            node = node.parent

    @property
    def shown(self) -> bool:
        return not self.offscreen or bool(self.name or self.value) or "scroll_to" in self.can

    @property
    def text(self) -> str:
        said: list[str] = []
        for node in self.walk():
            for part in (norm(node.name), norm(node.value)):
                if part and part not in said[-3:]:
                    said.append(part)
        return " ".join(said)


class Bad(Exception):
    """The description itself is wrong."""


class Missing(Exception):
    """What "within" names is not one element."""

    def __init__(self, why: str, **detail: Any):
        super().__init__(why)
        self.detail = detail


class Refs:
    """Short names for elements, such as e12. They hold for as long as the element exists."""

    def __init__(self):
        self._names: dict[tuple, str] = {}
        self._keys: dict[str, tuple] = {}
        self.met: set[str] = set()
        """Containers that were found before."""
        self.missing: dict[str, float] = {}
        """Since when a container is not there."""

    def of(self, node: Node) -> str:
        key = node.key or ("object", id(node))
        if key not in self._names:
            self._names[key] = f"e{len(self._names) + 1}"
            self._keys[self._names[key]] = key
        return self._names[key]

    def key(self, ref: str) -> tuple | None:
        return self._keys.get(ref)


def _low(text: Any) -> str:
    return norm(text).lower()


def _grade(actual: str, wanted: Any, exact: bool) -> int:
    a, w = _low(actual), _low(wanted)
    if not w:
        return 0
    if a == w:
        return 3
    if exact:
        return 0
    return 2 if a.startswith(w) else 1 if w in a else 0


class Tree:
    def __init__(self, root: Node, refs: Refs, quiet: float = 1e6):
        self.root, self.refs, self.quiet = root, refs, quiet

    # ---------- finding ----------
    def by_ref(self, ref: str) -> Node | None:
        key = self.refs.key(ref)
        return next(
            (n for n in self.root.walk() if key and (n.key or ("object", id(n))) == key), None
        )

    @property
    def layer(self) -> Node | None:
        """The dialog that covers the window, if there is one."""
        found = None
        for node in self.root.walk():
            if node.dialog and not node.offscreen:
                found = node
        return found

    def _container(self, target: Any) -> Node:
        key = json.dumps(target, sort_keys=True, ensure_ascii=False)
        ref = target if isinstance(target, str) else target.get("ref")
        ref = ref if isinstance(ref, str) and re.fullmatch(r"e\d+", ref) else None
        found = self.find(target)
        if len(found) == 1:
            self.refs.met.add(key)
            self.refs.missing.pop(key, None)
            return found[0]
        since = self.refs.missing.setdefault(key, time.monotonic())
        why = (
            f'"within" matched {len(found)} elements, it must match exactly one'
            if found
            else 'the container named in "within" is not on the screen'
        )
        absent = round((time.monotonic() - since) * 1000)
        if ref:
            raise Missing(why, stale=ref, absent=absent)
        about = {"within": target, "count": len(found), "met": key in self.refs.met,
                 "candidates": [self.brief(n) for n in found[:8]]}  # fmt: skip
        raise Missing(why, container=about, absent=absent)

    def find(self, target: Any, base: Node | None = None, every: bool = False) -> list[Node]:
        """All elements that fit the description, best kind of match only."""
        if isinstance(target, str):
            target = {"ref": target} if re.fullmatch(r"e\d+", target) else {"name": target}
        if not isinstance(target, dict):
            raise Bad("a target is a name, a ref or an object")
        if "css" in target:
            raise Bad('"css" works on web pages only. In Windows apps use role, name, id or class; inspect shows them')  # fmt: skip
        odd = [key for key in target if key not in KEYS]
        if odd:
            raise Bad(f"unknown target keys {odd}; use {', '.join(KEYS)}")
        if "ref" in target:
            node = self.by_ref(target["ref"])
            return [node] if node else []
        root = self._container(target["within"]) if target.get("within") is not None else base
        root = root or self.root
        if target.get("self"):
            return [root]
        best, out = 0, []
        for node in root.walk():
            if node is self.root or not node.shown:
                continue
            grade = self._fits(node, target)
            if grade > best:
                best, out = grade, [node]
            elif grade and grade == best:
                out.append(node)
        if "text" in target and "role" not in target:  # The innermost element that says it.
            out = [n for n in out if not any(o is not n and n in o.up() for o in out)]
        if not every and len(out) > 1 and (layer := self.layer):
            out = [n for n in out if layer in n.up()] or out
        if target.get("nth") is not None:
            nth = int(target["nth"])
            at = len(out) + nth if nth < 0 else nth - 1
            return [out[at]] if 0 <= at < len(out) else []
        return out

    def _fits(self, node: Node, target: dict) -> int:
        grade, exact = 3, bool(target.get("exact"))
        name = target.get("label", target.get("name"))
        if target.get("role") is not None and node.role != target["role"]:
            return 0
        if "id" in target and node.id != target["id"]:
            return 0
        if "class" in target and node.cls != target["class"]:
            return 0
        if "focused" in target and node.focused != bool(target["focused"]):
            return 0
        if "label" in target and node.role not in FIELDS:
            return 0
        if name is not None:
            if node.role in PLAIN and "role" not in target:
                return 0
            grade = _grade(node.name, name, exact)
        if grade and target.get("text") is not None:
            said = max(_grade(node.name, target["text"], exact),
                       _grade(node.value or "", target["text"], exact))  # fmt: skip
            grade = min(grade, said)
        if grade and target.get("has_text") is not None:
            grade = grade if _low(target["has_text"]) in _low(node.text) else 0
        return grade

    def brief(self, node: Node) -> dict[str, str]:
        return {"ref": self.refs.of(node), "role": node.role, "name": norm(node.name)[:60]}

    def layer_info(self, layer: Node | None = None) -> dict[str, Any] | None:
        layer = layer or self.layer
        if not layer:
            return None
        text = layer.text
        buttons = [norm(n.name) for n in layer.walk() if n.role == "button" and n.name]
        return {"ref": self.refs.of(layer), "title": norm(layer.name) or text[:50],
                "text": text[:300], "buttons": buttons[:8]}  # fmt: skip

    def locate(self, target: Any) -> tuple[dict[str, Any], Node | None]:
        """Where the one element that fits is, as the engine wants it, and the element."""
        ref = target if isinstance(target, str) else target.get("ref") if target else None
        if isinstance(ref, str) and re.fullmatch(r"e\d+", ref) and not self.by_ref(ref):
            return {"status": "stale", "ref": ref}, None
        try:
            found = self.find(target)
        except Bad as error:
            return {"status": "error", "why": str(error)}, None
        except Missing as error:
            if "stale" in error.detail:
                return {"status": "stale", "ref": error.detail["stale"]}, None
            return {"status": "container", "why": str(error), **error.detail["container"]}, None
        if not found:
            role = target.get("role") if isinstance(target, dict) else None
            near = [n for n in (self.layer or self.root).walk()
                    if n.role in ACTIVE and n.shown and role in (None, n.role)]  # fmt: skip
            return {"status": "none", "seen": [self.brief(n) for n in near[:12]]}, None
        if len(found) > 1:
            some = [self.brief(n) for n in found[:8]]
            return {"status": "many", "count": len(found), "candidates": some}, None
        node, layer = found[0], self.layer
        if node.role in PLAIN:  # The words on a control stand for the control.
            node = next((n for n in node.up() if n.role in ACTIVE and n.can), node)
        if layer and layer not in node.up():
            return {"status": "blocked", "by": self.layer_info(layer)}, None
        left, top, width, height = node.box
        spot = {
            "status": "ok", "ref": self.refs.of(node), "x": left + width // 2, "y": top + height // 2,
            "box": list(node.box), "hit": True, "moving": False, "quiet": self.quiet,
            "disabled": not node.enabled, "role": node.role, "name": norm(node.name)[:80],
            "layer": self.refs.of(layer) if layer else None, "over": None,
        }  # fmt: skip
        return spot, node

    def within(self, outer: str, inner: str) -> bool:
        a, b = self.by_ref(outer), self.by_ref(inner)
        return bool(a and b and a in b.up())

    def ticked(self, ref: str | None) -> list[dict[str, str]]:
        node, layer = self.by_ref(ref) if ref else None, self.layer
        root = layer if layer and (not node or layer in node.up()) else self.root
        return [{"ref": self.refs.of(n), "name": norm(n.name)[:60]}
                for n in root.walk() if n.role == "checkbox" and n.checked]  # fmt: skip

    # ---------- conditions ----------
    def test(self, condition: dict) -> dict[str, Any]:
        try:
            return self._test(condition)
        except Bad as error:
            return {"ok": False, "why": str(error), "bad": True}

    def _seek(self, target: Any) -> tuple[list[Node], dict[str, Any], str | None]:
        try:
            return self.find(target, every=True), {}, None
        except Missing as error:
            box = error.detail.get("container", {})
            if "stale" in error.detail or (box.get("met") and not box.get("count")):
                return (
                    [],
                    {"lost": True, "quiet": self.quiet, "absent": error.detail["absent"]},
                    None,
                )
            return [], {}, str(error)

    def _test(self, c: dict) -> dict[str, Any]:
        if "all" in c:
            for part in c["all"]:
                if not (answer := self._test(part))["ok"]:
                    return answer
            return {"ok": True}
        if "any" in c:
            answers = [self._test(part) for part in c["any"]]
            for answer in answers:
                if answer["ok"]:
                    return answer
            is_open = any(answer.get("open") for answer in answers)
            last = answers[-1] if answers else {"ok": False, "why": "empty any"}
            return {**last, "open": True} if is_open else last
        if "not" in c:
            answer = self._test(c["not"])
            if answer.get("open"):
                return answer
            return {**answer, "ok": not answer["ok"], "why": "the opposite holds"}
        for word, wanted in (("page_has", True), ("page_lacks", False)):
            if word in c:
                there = _low(c[word]) in _low(self.root.text)
                return {"ok": there == wanted, "why": f"that text is {'' if there else 'not '}on the screen"}  # fmt: skip
        kind = next(
            (k for k in ("visible", "gone", "count", "text", "value", "checked") if k in c), ""
        )
        if not kind:
            raise Bad(f"unknown condition {list(c)}; use {CONDITIONS}")
        nodes, lost, unknown = self._seek(c[kind])
        if unknown:
            return {"ok": False, "why": unknown, "open": True}
        if kind == "visible":
            return {"ok": bool(nodes), "why": "not visible", **lost}
        if kind == "gone":
            return {"ok": not nodes, "why": f"still {len(nodes)} on the screen", **lost}
        if kind == "count":
            n = len(nodes)
            ok = c.get("is") in (None, n) and c.get("min", n) <= n <= c.get("max", n)
            return {"ok": ok, "why": f"count is {n}", **lost}
        if not nodes:
            return {"ok": False, "why": "target not found", **lost}
        node = nodes[0]
        if kind == "checked":
            return {"ok": bool(node.checked) == (c.get("is") is not False), "why": f"checked is {node.checked}"}  # fmt: skip
        got = node.text if kind == "text" else norm(node.value)
        if c.get("is") is not None:
            ok = _low(got) == _low(c["is"])
        elif c.get("has") is not None:
            ok = _low(c["has"]) in _low(got)
        else:
            ok = bool(got)
        return {"ok": ok, "why": f"{kind} is {json.dumps(got[:80], ensure_ascii=False)}"}

    # ---------- reading rows ----------
    def read(self, spec: dict) -> dict[str, Any]:
        try:
            rows = self.find(spec["rows"], every=True) if spec.get("rows") else [self.root]
            fields = (spec.get("fields") or {}).items()
            return {"ok": True, "rows": [
                {"_ref": self.refs.of(row), **{name: self._field(row, f) for name, f in fields}}
                for row in rows
            ]}  # fmt: skip
        except Bad as error:
            return {"ok": False, "why": str(error)}
        except Missing as error:
            about = {k: v for k, v in error.detail.items() if k != "absent"}
            return {"ok": False, "why": str(error), **about}

    def _field(self, row: Node, spec: Any) -> Any:
        spec = {"name": spec} if isinstance(spec, str) else dict(spec)
        get, strip = spec.pop("get", "text"), spec.pop("strip", None)
        if "where" in spec:
            raise Bad('"where" works on web pages only')
        nodes = self.find(spec, base=row, every=True) if spec else [row]

        def cut(text: str) -> str:
            return norm(re.sub(strip, "", text, count=1)) if strip else norm(text)

        def one(node: Node) -> Any:
            if get == "text":
                return cut(node.text)
            if get in ("value", "raw"):
                return node.value if node.value is not None else node.name
            if get == "ref":
                return self.refs.of(node)
            if get in ("name", "checked", "role", "id"):
                return getattr(node, get)
            raise Bad(f'unknown "get": {get!r}; use text, name, value, raw, checked, role, id, ref, texts, values, count, exists')  # fmt: skip

        if get == "texts":
            return [cut(node.text) for node in nodes]
        if get == "values":
            return [node.value for node in nodes]
        if get == "count":
            return len(nodes)
        if get == "exists":
            return bool(nodes)
        return one(nodes[0]) if nodes else None

    def paged(self, target: Any) -> str | dict[str, str] | None:
        """A sign that a list has more rows than Windows lets a program see now."""
        try:
            rows = self.find(target, every=True)
        except Missing as error:
            return {"open": str(error)}
        except Bad:
            return None
        for node in rows[0].up() if rows else ():
            if node.shows is not None and node.shows < 99.5:
                return f"a list that scrolls and shows {node.shows:.0f}% of its rows"
        return None

    # ---------- what the model is shown ----------
    def line(self, node: Node) -> str:
        out = f"[{self.refs.of(node)}] {node.role} {json.dumps(norm(node.name)[:120], ensure_ascii=False)}"
        if node.role in FIELDS and node.value is not None:
            out += f" = {json.dumps(norm(node.value)[:80], ensure_ascii=False)}"
        states = [
            word
            for word, on in (
                ("checked" if node.role in ("checkbox", "radio", "button") else "selected", node.checked),
                ("unchecked", node.role in ("checkbox", "radio") and node.checked is False),
                ("open", node.expanded), ("closed", node.expanded is False),
                ("focused", node.focused), ("read only", node.readonly),
                ("disabled", not node.enabled), ("off screen", node.offscreen),
            )
            if on
        ]  # fmt: skip
        return out + (f" ({', '.join(states)})" if states else "")

    def see(self, within: Any = None, longest: int | None = None) -> str:
        longest, lines = longest or 140, []
        root, layer = self.root, self.layer
        if within is not None:
            try:
                found = self.find(within)
            except (Bad, Missing) as error:
                return f"error: {error}"
            if len(found) != 1:
                return f'"within" matched {len(found)} elements'
            root, layer = found[0], None
        lines.append(f"window {json.dumps(norm(self.root.name), ensure_ascii=False)}")
        if layer:
            root = layer
            title = json.dumps(self.layer_info(layer)["title"], ensure_ascii=False)
            lines.append(f"dialog {title} covers the window:")

        def put(node: Node, depth: int) -> None:
            inner = [n for n in node.walk() if n is not node]
            busy = any(n.role in ACTIVE for n in inner)
            if node.role in ACTIVE and node.shown:
                line = self.line(node)
                if node.role == "listitem" and not busy:
                    cells = [norm(n.value or n.name) for n in inner]
                    cells = [c for c in dict.fromkeys(cells) if c and c != norm(node.name)]
                    line += "".join(f" | {c[:60]}" for c in cells[:6])
                lines.append("  " * depth + line)
                if not busy:
                    return
                depth += 1
            elif node.role not in PLAIN and node.name and busy:
                more = (
                    f" (shows {node.shows:.0f}% of its rows)" if (node.shows or 100) < 99.5 else ""
                )
                lines.append("  " * depth + self.line(node) + more)
                depth += 1
            elif node.shown and (norm(node.name) or norm(node.value)):
                said = norm(f"{node.name} {node.value or ''}")[:220]
                above = {norm(n.name) for n in node.up() if n is not node}
                if said not in above:
                    lines.append("  " * depth + f"text {json.dumps(said, ensure_ascii=False)}")
            for child in node.children:
                put(child, depth)

        for node in root.children if root in (self.root, layer) else [root]:
            put(node, 1 if layer else 0)
        if len(lines) > longest:
            lines = [*lines[:longest], f'... cut at {longest} lines; ask for a part with see {{"within": target}} ...']  # fmt: skip
        return "\n".join(lines)

    def inspect(self, target: Any) -> str:
        try:
            found = self.find(target, every=True)
        except (Bad, Missing) as error:
            return f"error: {error}"
        if not found:
            return "not found"
        head = f"({len(found)} matches, showing the first)\n" if len(found) > 1 else ""
        path = " > ".join(n.role for n in reversed(list(found[0].up())))
        return f"{head}in: {path}\n" + "\n".join(outline(found[0])[:60])


def outline(node: Node, depth: int = 0) -> list[str]:
    """Everything known about an element and what is inside it, one line each."""
    facts = {"id": node.id, "class": node.cls, "can": sorted(node.can), "checked": node.checked,
             "expanded": node.expanded, "shows": node.shows}  # fmt: skip
    flags = [w for w in ("focused", "readonly", "offscreen", "dialog") if getattr(node, w)]
    flags += [] if node.enabled else ["disabled"]
    said = json.dumps(norm(node.name)[:120], ensure_ascii=False)
    value = f" = {json.dumps(norm(node.value)[:120], ensure_ascii=False)}" if node.value else ""
    more = "".join(f" {k}={v}" for k, v in facts.items() if v not in ("", [], None))
    line = f"{'  ' * depth}{node.role} {said}{value}{more} {' '.join(flags)}".rstrip()
    return [line, *(x for child in node.children for x in outline(child, depth + 1))]
