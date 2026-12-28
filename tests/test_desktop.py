"""Runs against real browsers on virtual screens. Needs Xvfb and Chrome, so Linux only."""

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace

import pytest
from PIL import Image

from ngangtay.bench import selftest
from ngangtay.bench.serve import Session
from ngangtay.bench.tasks import KINDS, make
from ngangtay.execution.executor import Executor
from ngangtay.execution.skills import Skill, replay

CHROME = next(filter(None, map(shutil.which, ("google-chrome", "chromium"))), None)
pytestmark = [
    pytest.mark.desktop,
    pytest.mark.skipif(not (CHROME and shutil.which("Xvfb")), reason="needs Xvfb and Chrome"),
]


@pytest.fixture
def screen(monkeypatch):
    """Start virtual screens of any size. The last one started is the current one."""
    from ngangtay.adapters.local import LocalComputer

    servers, computers = [], []

    def start(size="1920x1080"):
        # Xvfb picks a free number itself, so parallel tests never share a screen.
        server = subprocess.Popen(
            ["Xvfb", "-displayfd", "1", "-screen", "0", f"{size}x24", "-noreset"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        servers.append(server)
        name = f":{server.stdout.readline().strip()}"
        monkeypatch.setenv("DISPLAY", name)
        computers.append(LocalComputer())
        return computers[-1]

    yield start
    for computer in computers:
        computer.close()
    for server in servers:
        server.terminate()
        server.wait(10)


class Page:
    def __init__(self, computer, task, tmp_path):
        self.session = Session(task)
        size = (
            f"{round(computer.size[0] / computer.scale)},{round(computer.size[1] / computer.scale)}"
        )
        profile = tmp_path / f"profile-{id(self)}"
        self.window = self.session.open(
            f"{CHROME} --no-sandbox --user-data-dir={profile} --no-first-run --test-type"
            f" --disable-gpu --window-position=0,0 --window-size={size}",
            "#selftest",
        )
        self.executor = Executor(computer)
        self.script = selftest._Script(self.executor, self.session)
        self.script.click("start")
        self.executor.history.clear()

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.window.terminate()
        self.window.wait(10)
        self.session.close()


def learn(computer, task, tmp_path):
    with Page(computer, task, tmp_path) as page:
        page.script.at("save")
        page.script.solve(task)
        assert page.session.wait(5).passed
        return Skill.from_history(task.goal, task.values, page.executor.history, computer)


@pytest.mark.parametrize("kind", KINDS)
def test_learn_and_replay(kind, screen, tmp_path):
    computer = screen()
    skill = learn(computer, make(kind, 1), tmp_path)
    again = make(kind, 2 if kind in ("form", "rename") else 1)
    with Page(computer, again, tmp_path) as page:
        result = replay(page.executor, skill, again.values)
        assert result.complete, result.lines
        assert page.session.wait(5).passed


def test_slow_page_and_popup(screen, tmp_path):
    computer = screen()
    skill = learn(computer, make("form", 1), tmp_path)
    task = make("form", 2, hard=True)
    with Page(computer, task, tmp_path) as page:
        result = replay(page.executor, skill, task.values, patience=3)
        assert 0 < result.done < result.total  # The popup is in the way, and nothing hit it.
        page.script.click("later")
        result = replay(page.executor, skill, task.values, first=result.done)
        assert result.complete, result.lines
        assert page.session.wait(5).passed


@pytest.mark.parametrize("size", ["1366x768", "2560x1440"])
def test_replay_on_another_resolution(size, screen, tmp_path):
    skill = learn(screen(), make("form", 1), tmp_path)
    task = make("form", 2)
    with Page(screen(size), task, tmp_path) as page:
        result = replay(page.executor, skill, task.values, patience=2)
        assert result.complete, result.lines
        assert page.session.wait(5).passed


def test_never_ticks_the_wrong_row(screen, tmp_path):
    computer = screen()
    task = make("invoice", 1)
    skill = learn(computer, task, tmp_path)
    rows = task.page["rows"]
    task = replace(task, page={"rows": rows[7:] + rows[:7]})
    with Page(computer, task, tmp_path) as page:
        replay(page.executor, skill, task.values, patience=1)
        result = page.session.wait(1)
        assert result is None or result.passed, "the replay saved a wrong answer"


@pytest.mark.parametrize("how", ["terminate", "close input"])
def test_stopping_the_server_lets_go_of_held_keys(how, screen, tmp_path):
    from Xlib.display import Display

    screen()
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "act",
                "arguments": {
                    "actions": [
                        {"do": "type", "text": "Hạnh"},
                        {"do": "scroll", "at": [50, 50], "direction": "down", "amount": 100,
                         "hold": "ctrl", "unseen": True},
                    ]
                },
            },
        },
    ]  # fmt: skip
    display = Display()
    layout = [list(row) for row in display.get_keyboard_mapping(8, 248)]
    server = subprocess.Popen(
        [sys.executable, "-m", "ngangtay.cli", "serve", "--pixels", "--computer", "local"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env={**os.environ, "NGANGTAY_HOME": str(tmp_path)},
    )
    try:
        for i, message in enumerate(messages):
            server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            server.stdin.flush()
            if i == 0:
                server.stdout.readline()
        deadline = time.monotonic() + 10
        held = display.keysym_to_keycode(0xFFE3)
        while not display.query_keymap()[held // 8] & 1 << held % 8:
            assert time.monotonic() < deadline, "ctrl was never pressed"
            time.sleep(0.005)
        if how == "terminate":
            server.terminate()
        else:
            server.stdin.close()
        server.wait(5)
        assert not any(display.query_keymap())
        assert [list(row) for row in display.get_keyboard_mapping(8, 248)] == layout
    finally:
        server.kill()
        server.wait()
        display.close()


def test_selftest_finds_a_zoomed_page_and_notices_a_covered_one(screen, tmp_path):
    computer = screen()
    with Page(computer, make("form", 1), tmp_path) as page:
        page.script.at("name")
        with computer._down([computer._key("ctrl")]):  # Zoom the browser in twice.
            for _ in range(2):
                computer._mouse.scroll(0, 1)
                time.sleep(0.3)
        page.script.solve(make("form", 1))
        assert page.session.wait(5).passed
        computer.screenshot = lambda: Image.new("RGB", computer.size, "white")
        with pytest.raises(RuntimeError, match="can't be seen"):
            page.script._page()


def test_controls_the_main_monitor_even_if_it_is_not_the_first(screen, monkeypatch):
    left = {"left": -1920, "top": -100, "width": 1920, "height": 1080, "is_primary": False}
    main = {"left": 0, "top": 0, "width": 1920, "height": 1080, "is_primary": True}
    monkeypatch.setattr("mss.MSS.monitors", [{}, left, main])
    assert screen()._to_screen((0, 0)) == (0, 0)
