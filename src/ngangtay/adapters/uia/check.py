"""Three small tasks on a real Windows, without an AI. Each one runs once.

    python -m ngangtay.adapters.uia.check --folder FOLDER

1. Notepad: write a Vietnamese text, save it, read it back from the screen and from the disk.
2. File Explorer: make a folder and rename it.
3. Settings: read the Windows version. Nothing is changed.

Add notepad, explorer or settings to run only those. Files are made only in that folder. The result goes there too, as ket-qua-*.json. When a task
fails, the file also holds the UI tree of the window that the task had opened, without names that
belong to the person.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ...execution.program import Engine
from ...execution.values import norm
from .apps import APPS, App
from .surface import System, WindowsSurface
from .tree import Node, outline

TEXT = "Xin chào! Đây là dòng chữ tiếng Việt: ngày mai trời sẽ nắng.\nDòng hai: Nguyễn Huệ, 1.234,5 đồng."
LONGEST = 150
"""After so many seconds the check gives up, even if Windows doesn't answer."""
BUILD = re.compile(r"\b\d{5}\.\d{1,6}\b")
PRIVATE = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+"  # e-mail
    r"|\{?[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}?"  # device id
    r"|\b[0-9A-Z]{5}-[0-9A-Z]{5}-[0-9A-Z]{5}-[0-9A-Z]{5}\b",  # product id
    re.IGNORECASE,
)
Task = Callable[[Engine, Path, str], dict[str, Any]]


class Failed(Exception):
    def __init__(self, why: str, result: dict[str, Any] | None = None):
        super().__init__(why)
        self.result = result


def run(engine: Engine, *steps: dict[str, Any]) -> dict[str, Any]:
    result = engine.run({"steps": list(steps), "view": False, "timeout": 8})
    if not result["ok"]:
        raise Failed(f"{result['reason']} at {result['stopped_at']}", result)
    return result


def notepad(engine: Engine, folder: Path, stamp: str) -> dict[str, Any]:
    path = folder / f"ghi-chu-{stamp}.txt"
    field = {"role": "textbox"}
    run(
        engine, {"goto": f"notepad:{path.name}"}, {"fill": field, "text": TEXT}, {"press": "ctrl+s"}
    )
    engine.page.note("saved")
    deadline, held = time.monotonic() + 5, ""
    while norm(held) != norm(TEXT):
        if time.monotonic() > deadline:
            raise Failed(f"the file holds {len(held)} characters, not the text that was typed")
        time.sleep(0.1)
        held = path.read_text(encoding="utf-8-sig", errors="replace")
    seen = engine.read({"rows": field, "fields": {"text": {"get": "raw"}}})["rows"][0]["text"]
    if norm(seen) != norm(TEXT):
        raise Failed(f"the screen shows {len(seen or '')} characters, not the text that was typed")
    return {"file": path.name, "on_disk": True, "on_screen": True}


def explorer(engine: Engine, folder: Path, stamp: str) -> dict[str, Any]:
    first, last = f"Thư mục mới {stamp}", f"Đã đổi tên {stamp}"
    name_field = {"role": "textbox", "focused": True}

    def item(name: str) -> dict[str, Any]:
        return {"role": "listitem", "name": name, "exact": True}

    run(
        engine,
        {"goto": "explorer:"},
        {"press": "ctrl+shift+n"},
        {"fill": name_field, "text": first},
        {"press": "enter"},
        {"expect": {"visible": item(first)}},
    )
    if not (folder / first).is_dir():
        raise Failed("the new folder is on the screen but not on the disk")
    run(
        engine,
        {"click": item(first)},
        {"press": "f2"},
        {"fill": name_field, "text": last},
        {"press": "enter"},
        {"expect": {"all": [{"visible": item(last)}, {"gone": item(first)}]}},
    )
    if not (folder / last).is_dir() or (folder / first).exists():
        raise Failed("the folder was not renamed on the disk")
    return {"made": first, "renamed_to": last}


def settings(engine: Engine, folder: Path, stamp: str) -> dict[str, Any]:
    run(engine, {"goto": "settings:about"})

    def shown() -> str:
        return engine.read({"fields": {"all": {"get": "text"}}})["rows"][0]["all"]

    deadline, text = time.monotonic() + 5, shown()
    while not BUILD.search(text) and time.monotonic() < deadline:
        time.sleep(0.2)
        text = shown()
    opened = 0
    while not BUILD.search(text) and opened < 6:  # It may be in a section that is closed.
        closed = [n for n in engine.page.tree().root.walk() if n.expanded is False]
        closed = [n for n in closed if not engine.page.place.app.refuse_press(n, 1, None)]
        if not closed:
            break
        run(engine, {"click": engine.page.refs.of(closed[0])})
        opened += 1
        engine.settle()
        text = shown()
    found = BUILD.search(text)
    if not found:
        raise Failed("the build number is not in the UI tree of the page")
    build, wanted = found[0], real_build()
    if build != wanted:
        raise Failed(f"the page says {build}, Windows itself says {wanted}")
    return {"build": build, "sections_opened": opened}


def real_build() -> str:
    """The build number from the registry, to grade what was read from the screen."""
    import winreg

    where = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, where) as key:
        number = winreg.QueryValueEx(key, "CurrentBuildNumber")[0]
        return f"{number}.{winreg.QueryValueEx(key, 'UBR')[0]}"


TASKS: dict[str, Task] = {"notepad": notepad, "explorer": explorer, "settings": settings}


def private_words() -> list[str]:
    words = {os.environ.get("USERNAME", ""), os.environ.get("USER", ""), platform.node()}
    if sys.platform == "win32":
        import ctypes

        room, size = ctypes.create_unicode_buffer(256), ctypes.c_ulong(256)
        if ctypes.WinDLL("secur32").GetUserNameExW(3, room, ctypes.byref(size)):
            words.add(room.value)
    return sorted((w for w in words if len(w) > 2), key=len, reverse=True)


def clean(value: Any, words: list[str]) -> Any:
    """Leave out what tells who the person is."""
    if isinstance(value, dict):
        return {k: clean(v, words) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, words) for v in value]
    if not isinstance(value, str):
        return value
    value = PRIVATE.sub("(private)", value)
    for word in words:
        value = re.sub(re.escape(word), "(private)", value, flags=re.IGNORECASE)
    return value


def picture(window: Node, app: App) -> list[str]:
    """The whole tree, to find out why a task failed. Names outside the part that the app rules show,
    such as other folders and other tabs, are replaced by their length."""
    parts = app.parts(window)
    for node in list(window.walk()):  # Tabs can be files of the person: only their number is kept.
        tabs = [child for child in node.children if child.role == "tab"]
        if tabs:
            node.children = [child for child in node.children if child.role != "tab"]
            node.add(Node("text", f"{len(tabs)} tabs left out"))
            parts.append(node.children[-1])
    for node in window.walk():
        if node is not window and not any(part in node.up() for part in parts):
            node.name = f"<{len(node.name)} characters>" if node.name else ""
            node.value = f"<{len(node.value)} characters>" if node.value else None
    return outline(window)[:1500]


def failure_tree(surface: WindowsSurface) -> list[str]:
    if not surface.window:
        return ["no window was opened"]
    try:
        surface._check()  # Never write down a window that shows something else than what was opened.
        window, dialogs = surface.system.tree(surface.window)
        lines = picture(window, surface.place.app)
        for dialog in dialogs:
            lines += ["--- dialog ---", *outline(dialog)[:200]]
        return lines
    except Exception as error:  # noqa: BLE001 - the report must be written whatever happens
        return [f"no tree: {type(error).__name__}: {error}"]


def check(folder: Path, system: System | None = None, tasks: dict[str, Task] | None = None) -> Path:
    """Run the tasks once and write the result. Returns the file with the result."""
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    out, words = folder / f"ket-qua-{stamp}.json", private_words()
    report: dict[str, Any] = {
        "windows": platform.version(), "python": platform.python_version(), "tasks": {},
        "passed": 0, "of": len(tasks or TASKS),
    }  # fmt: skip

    def write() -> None:
        out.write_text(json.dumps(clean(report, words), ensure_ascii=False, indent=1), "utf-8")

    def give_up() -> None:
        report["gave_up_after_seconds"] = LONGEST
        write()
        print(f"No answer from Windows. Result: {out}", flush=True)
        os._exit(2)

    alarm = threading.Timer(LONGEST, give_up)
    alarm.daemon = True
    alarm.start()
    surface = None
    try:
        surface = WindowsSurface(folder, system)
        engine = Engine(surface)
        for name, task in (tasks or TASKS).items():
            began = time.perf_counter()
            surface.window = 0
            try:
                row = {"passed": True, **task(engine, folder, stamp)}
                report["passed"] += 1
            except Exception as error:  # noqa: BLE001 - one broken task must not hide the others
                row = {"passed": False, "why": f"{type(error).__name__}: {error}",
                       "stop": getattr(error, "result", None), "tree": failure_tree(surface)}  # fmt: skip
            if surface.steps:
                row["fill_steps"], surface.steps = surface.steps, []
            row["seconds"] = round(time.perf_counter() - began, 2)
            report["tasks"][name] = row
            print(
                f"{name}: {'OK' if row['passed'] else 'FAILED, ' + row['why']} ({row['seconds']} s)"
            )
            write()
    except Exception as error:  # noqa: BLE001
        report["did_not_start"] = f"{type(error).__name__}: {error}"
    finally:
        alarm.cancel()
        write()
        if surface:
            with contextlib.suppress(Exception):  # The result is written; a window may stay open.
                surface.close()
    print(f"{report['passed']} of {report['of']}. Result: {out}")
    return out


NOTICE = """NgangTay sẽ tự mở và gõ vào Notepad, File Explorer; mở Cài đặt chỉ để xem.
Thẻ cũ trong Notepad không bị đụng tới. Hãy buông chuột và bàn phím khoảng một phút. Bắt đầu sau {} giây. (Ctrl+C để dừng.)"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--wait", type=float, default=5, help="seconds before it starts")
    parser.add_argument("tasks", nargs="*", help=f"{', '.join(TASKS)}; default: all")
    args = parser.parse_args()
    if unknown := set(args.tasks) - set(TASKS):
        parser.error(f"no such task: {', '.join(unknown)}")
    tasks = {name: task for name, task in TASKS.items() if name in (args.tasks or TASKS)}
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    from .system import Windows

    try:
        system = Windows()
        busy = [
            app.name
            for app in map(APPS.get, ("notepad", "settings"))
            if app.name in tasks and system.windows(app)
        ]
    except Exception:  # noqa: BLE001 - `check` meets the same problem and writes it down
        system, busy = None, []
    if busy:
        print(f"Chưa chạy gì: hãy tự đóng cửa sổ {', '.join(busy)} trước, rồi chạy lại.")
        sys.exit(3)
    print(NOTICE.format(f"{args.wait:g}"), flush=True)
    time.sleep(args.wait)
    result = json.loads(check(args.folder, system, tasks).read_text("utf-8"))
    sys.exit(0 if result["passed"] == result["of"] else 1)


if __name__ == "__main__":
    main()
