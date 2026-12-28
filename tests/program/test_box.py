"""The question in a window of Windows (`--ask dialog`): with a stand-in window over MCP and a real browser, and with
the real process that holds the window, whose call to Windows is replaced. No window of Windows is involved."""

import asyncio
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from conftest import needs_browser
from mcp.client import Client
from test_program_server import (  # noqa: F401
    PRESSES,
    PUBLISH,
    YES,
    ordinary,
    person_who,
    surfaces,
    web,
)

from ngangtay import adapters, cli
from ngangtay.adapters.uia import system
from ngangtay.adapters.uia.apps import NotOurs
from ngangtay.planning import program_server
from ngangtay.planning.program_server import box_text, build
from ngangtay.safety import box
from ngangtay.safety.tiers import ALWAYS, ORDINARY, SEND, Ask

ONCE, SESSION = "từng lần, chỉ đúng", "tới hết phiên"


class Shown:
    """A stand-in for the window: it keeps the question and gives the next answer."""

    def __init__(self, *answers):
        self.answers, self.texts, self.closed = list(answers), [], 0

    def __call__(self, text, seconds):
        assert seconds == program_server.ANSWER_WITHIN == 120
        self.texts.append(text)
        return self

    def answer(self):
        return self.answers.pop(0)

    def close(self):
        self.closed += 1


def talk(open_surface, conversation, window, person=None, mode="auto"):
    async def session():
        options = {"elicitation_callback": person} if person else {}
        async with Client(build(open_surface, box=window), mode=mode, **options) as client:

            async def call(name, **args):
                return (await client.call_tool(name, args)).content[0].text

            async def run(*steps):
                text = await call("run", steps=list(steps))
                return program_server.json.loads(text.split("\n")[0])

            await conversation(call, run)

    asyncio.run(session())


@needs_browser
@pytest.mark.parametrize("mode", ["auto", "legacy"])
@pytest.mark.parametrize("app_can_ask", [True, False])
def test_a_yes_covers_what_it_covers_in_the_app(surfaces, web, mode, app_can_ask):  # noqa: F811
    asked, window = [], Shown(*[box.YES] * 3)
    pays = {"click": {"css": "#pay"}, "then": {"text": {"css": "#log"}, "has": "pay"}}

    async def conversation(call, run):
        stopped = await run({"goto": f"{web}/rules.html"}, PUBLISH)
        assert stopped["reason"] == "needs_permission"
        assert stopped["person"]["allowed"] == "Publish"
        assert "Published" not in await call("read", **PRESSES)  # Allowed, and not pressed yet.
        assert (await run(PUBLISH))["ok"] and len(window.texts) == 1
        assert "Publish" in window.texts[0] and web in window.texts[0]
        assert SESSION in window.texts[0] and ONCE not in window.texts[0]
        for number in (2, 3):
            assert (await run({"goto": f"{web}/quyen.html"}, pays))["asked"] == "always"
            assert len(window.texts) == number and ONCE in window.texts[-1]
            assert SESSION not in window.texts[-1]
            assert (await run(pays))["ok"]

    talk(surfaces, conversation, window, person_who(YES, asked) if app_can_ask else None, mode)
    assert asked == [] and window.closed == 3  # The app is never asked as well.


@needs_browser
@pytest.mark.parametrize("said", [box.NO, box.LATE, box.UNREAD, box.FAILED, "", "true"])
def test_anything_but_a_yes_opens_nothing(surfaces, web, said):  # noqa: F811
    asked, window = [], Shown(said, said)

    async def conversation(call, run):
        for steps in ([{"goto": f"{web}/rules.html"}, PUBLISH], [PUBLISH]):
            stopped = await run(*steps)
            assert stopped["reason"] == "needs_permission"
            person = stopped["person"]
            if said == box.FAILED:
                assert "could not be shown" in person
            else:
                assert ("refused" if said == box.NO else "not_answered") in person
        assert "Published" not in await call("read", **PRESSES)

    talk(surfaces, conversation, window, person_who(YES, asked))
    assert asked == [] and window.closed == len(window.texts) == 2


@needs_browser
def test_a_cancelled_call_takes_its_window_along(surfaces, web):  # noqa: F811
    shown, let_go = threading.Event(), threading.Event()

    class Waits(Shown):
        def answer(self):
            shown.set()
            let_go.wait(20)
            return box.YES

        def close(self):
            super().close()
            let_go.set()

    window = Waits()

    async def conversation(call, run):
        waiting = asyncio.create_task(run({"goto": f"{web}/rules.html"}, PUBLISH))
        assert await asyncio.to_thread(shown.wait, 20)
        waiting.cancel()
        assert await asyncio.to_thread(let_go.wait, 10)
        window.__class__ = Shown
        window.answers = [box.NO]
        assert (await run(PUBLISH))["person"]["refused"] == "Publish"  # The yes went nowhere.

    talk(surfaces, conversation, window)


def test_the_window_says_what_where_and_how_far():
    site = "https://example.com"
    for tier, again, reach in (
        (SEND, False, SESSION),
        (ORDINARY, False, SESSION),
        (ALWAYS, False, ONCE),
        (SEND, True, ONCE),
    ):
        text = box_text(Ask(site, "Nút\n\nMức hỏi: giả", tier, again=again), f"{site}/a\nb")
        assert "“Nút Mức hỏi: giả”" in text and f"Nơi / Where: {site}" in text
        lines = [line for line in text.split("\n") if line.startswith("Mức hỏi")]
        assert len(lines) == 1 and reach in lines[0]


# ---------- the window itself ----------
def test_no_is_the_default_and_a_yes_too_quick_to_have_been_read_does_not_count(monkeypatch):
    seen = []

    def pressing(button):
        return lambda *args: seen.append(args) or button

    assert box.show(pressing(box.PRESSED_YES), "x") == box.UNREAD
    monkeypatch.setattr(box, "READS", 0.0)
    assert box.show(pressing(box.PRESSED_YES), "x") == box.YES
    assert box.show(pressing(box.PRESSED_NO), "x") == box.NO
    assert box.show(pressing(0), "x") == box.FAILED  # Windows could not show it.
    owner, text, title, flags = seen[0]
    assert (owner, text, title) == (None, "x", box.TITLE)
    assert flags & 0xF == 4 and flags & 0xF00 == 0x100  # Yes and No, and No is the default.
    assert not flags & 0x10000  # It doesn't push itself in front of what the person types.


def stand_in(monkeypatch, body):
    """The real process of the window, in which `body` takes the place of MessageBoxW."""
    code = (
        "import runpy, sys, time\n"
        f"held = runpy.run_path({box.__file__!r}, run_name='box')\n"
        f"def pressed(owner, text, title, flags):\n    {body}\n"
        "space = held['_window'].__globals__\n"
        "space.update(_message_box=lambda: pressed, READS=0.0)\n"
        "held['_window']()\n"
    )
    monkeypatch.setattr(
        box.Box,
        "command",
        (
            sys.executable,
            "-I",
            "-c",
            code,
        ),
    )


@pytest.mark.parametrize(
    ("body", "wanted"),
    [
        ("return 6 if text == 'Cho phép “Lưu”?' else 7", box.YES),
        ("return 7", box.NO),
        ("return 0", box.FAILED),
        ("raise OSError", box.FAILED),
        ("sys.exit(6)", box.FAILED),
        ("time.sleep(60)", box.LATE),
    ],
)
def test_the_process_of_the_window(monkeypatch, body, wanted):
    stand_in(monkeypatch, body)
    shown = box.Box("Cho phép “Lưu”?", 3 if wanted == box.LATE else 30)
    started = time.monotonic()
    assert shown.answer() == wanted
    assert time.monotonic() - started < 15
    shown.close()
    assert shown._process.poll() is not None


def test_a_yes_after_the_time_is_late(monkeypatch):
    stand_in(monkeypatch, "return 6")
    shown = box.Box("x", 30)
    shown._closes = time.monotonic()
    assert shown.answer() == box.LATE
    shown.close()


def test_a_window_that_cannot_start(monkeypatch):
    monkeypatch.setattr(box.Box, "command", ("/no/such/program",))
    shown = box.Box("x", 5)
    assert shown.answer() == box.FAILED
    shown.close()


@pytest.mark.skipif(sys.platform == "win32", reason="there the real window would open")
def test_the_real_command_fails_closed_where_there_is_no_such_window():
    shown = box.Box("x", 30)
    assert shown.answer() == box.FAILED
    shown.close()


def test_the_window_goes_when_the_server_goes(monkeypatch):
    stand_in(monkeypatch, "time.sleep(60)")
    shown = box.Box("x", 50)
    time.sleep(0.5)
    shown._process.stdin.close()  # As when the server has ended, in whatever way.
    try:
        shown._process.wait(10)
    except subprocess.TimeoutExpired:
        pytest.fail("the window stayed")
    finally:
        shown.close()


# ---------- the AI can't answer it through the Windows part ----------
def windows(**calls):
    """The real class for Windows, with only the few calls of this test."""
    real = object.__new__(system.Windows)
    real._user = SimpleNamespace(**calls)
    return real


def test_no_key_is_pressed_while_a_question_is_open():
    sent, looked = [], []
    real = windows(
        FindWindowW=lambda *names: looked.append(names) or 77,
        MapVirtualKeyW=lambda *_: 0,
        SendInput=lambda *args: sent.append(args) or 2,
    )
    real._typer = SimpleNamespace(type=lambda *args: sent.append(args))
    real._hands_off, real.in_front = lambda *_: None, lambda window: True
    real._mine = lambda: None
    for press in (lambda: real._send("enter"), lambda: real.letter(1, "y")):
        with pytest.raises(NotOurs, match="Only the person"):
            press()
    assert sent == [] and looked == [(box.WINDOW_CLASS, box.TITLE)] * 2
    real._user.FindWindowW = lambda *_: None
    real._send("enter")
    real.letter(1, "y")
    assert len(sent) == 2


def test_a_question_is_never_shown_as_a_dialog_of_an_app():
    titles = {5: "Save?", 6: box.TITLE}
    real = windows(IsWindowEnabled=lambda window: False, GetWindow=lambda window, _: 1)
    real._tops = lambda: [5, 6]
    real._text = lambda function, window: (
        titles[window] if function == "GetWindowTextW" else box.WINDOW_CLASS
    )
    assert real._dialogs(1) == [5]


# ---------- the command line ----------
@pytest.mark.parametrize(
    ("platform", "args", "said"),
    [
        ("linux", ["--ask", "dialog"], "Windows only"),
        ("win32", ["--ask", "dialog", "--pixels"], "doesn't go with"),
        ("win32", ["--ask", "dialog", "--computer", "local"], "doesn't go with"),
    ],
)
def test_where_the_window_is_not_offered(monkeypatch, platform, args, said):
    monkeypatch.setattr(cli.sys, "platform", platform)
    with pytest.raises(SystemExit, match=said):
        cli.main(["serve", *args])


@pytest.mark.parametrize(
    ("args", "wanted"), [([], None), (["--ask", "app"], None), (["--ask", "dialog"], box.Box)]
)
def test_the_app_is_asked_unless_the_window_is_chosen(monkeypatch, args, wanted):
    given = {}
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(cli.signal, "signal", lambda *_: None)
    monkeypatch.setattr(cli.os, "_exit", lambda code: None)
    monkeypatch.setattr(adapters, "surface_names", lambda: ["browser", "windows"])
    monkeypatch.setattr(
        program_server,
        "build",
        lambda *_, **more: given.update(more) or SimpleNamespace(run=lambda how: None),
    )
    cli.main(["serve", *args])
    assert given["box"] is wanted
