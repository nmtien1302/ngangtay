"""The four tools over MCP, on a real browser, with a stand-in for the person who is asked."""

import asyncio
import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import needs_browser
from mcp.client import Client
from mcp_types import ElicitResult
from person import Ordinary

from ngangtay.adapters.web import WebSurface
from ngangtay.planning import program_server
from ngangtay.planning.program_server import build

SITE = Path(__file__).parent / "site"
PUBLISH = {
    "click": {"role": "button", "name": "Publish"},
    "then": {"text": {"css": "#pub"}, "has": "Published"},
}
PRESSES = {"rows": {"css": "body"}, "fields": {"pub": {"css": "#pub"}}}


class Quiet(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/tabs":
            return super().do_GET()
        body = b"""<title>first</title><a href=/wait.html target=_blank>open tab</a>
          <button onclick="setTimeout(() => window.open('/rules.html'), 200)">later tab</button>
          <label>File <input type=file></label>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def web():
    handler = functools.partial(Quiet, directory=str(SITE))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def surfaces(tmp_path, monkeypatch):
    monkeypatch.setenv("NGANGTAY_HOME", str(tmp_path / "home"))
    opened = []

    def open_surface():
        opened.append(WebSurface(tmp_path / "profile", headless=True, local_only=True))
        return opened[-1]

    open_surface.opened = opened
    yield open_surface
    for surface in opened:
        surface.close()


@pytest.fixture(autouse=True)
def ordinary(request, monkeypatch):
    """Most of these tests are about the known kinds of buttons, so the person agrees to all others at once."""
    if "everything" not in request.keywords:
        monkeypatch.setattr(program_server, "Engine", Ordinary)


def talk(open_surface, conversation, person=None, mode="auto", allowed=()):
    async def session():
        options = {"elicitation_callback": person} if person else {}
        async with Client(build(open_surface, allowed), mode=mode, **options) as client:

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.is_error, result.content
                return result.content[0].text

            async def run(*steps, **more):
                text = await call("run", steps=list(steps), **more)
                return text if text.startswith("Error") else json.loads(text.split("\n")[0])

            tools = (await client.list_tools()).tools
            assert {tool.name for tool in tools} == {"see", "inspect", "read", "run"}
            # Some apps cut longer texts off.
            assert all(len(tool.description.encode()) < 2048 for tool in tools)
            await conversation(call, run)

    asyncio.run(session())


def person_who(says, asked):
    async def answer(context, params):
        asked.append(params.message)
        return says

    return answer


YES = ElicitResult(action="accept", content={"allow": True})


@needs_browser
def test_four_tools(surfaces, web):
    async def conversation(call, run):
        first = await call("see", manual=True)
        assert "## Targets" in first and "--- screen now ---" in first
        text = await call("run", steps=[{"goto": f"{web}/rules.html"}])
        assert '"ok": true' in text and '"Publish"' in text
        assert "publish" in await call("inspect", target={"role": "button", "name": "Publish"})
        assert "rows" in json.loads(await call("read", **PRESSES))

    talk(surfaces, conversation)


@needs_browser
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_a_yes_to_send_holds_for_the_session_and_one_to_delete_for_one_press(surfaces, web, mode):
    asked = []
    pays = {
        "click": {"css": "#pay"},
        "then": {"text": {"css": "#log"}, "has": "pay"},
    }

    async def conversation(call, run):
        stopped = await run({"goto": f"{web}/rules.html"}, PUBLISH, approved=["Publish"])
        assert stopped["reason"] == "needs_permission"
        assert stopped["person"]["allowed"] == "Publish"
        assert len(asked) == 1 and "Publish" in asked[0] and web in asked[0]
        assert "Published" not in await call("read", **PRESSES)  # Allowed, and not pressed yet.
        assert (await run(PUBLISH))["ok"]
        assert "Published" in await call("read", **PRESSES)
        assert (await run({"goto": f"{web}/rules.html"}, PUBLISH))["ok"] and len(asked) == 1
        for number in (2, 3):
            stopped = await run({"goto": f"{web}/quyen.html"}, pays)
            assert stopped["asked"] == "always" and len(asked) == number
            assert "một lần" in asked[-1] and "phiên" not in asked[-1]
            assert (await run(pays))["ok"]

    talk(surfaces, conversation, person_who(YES, asked), mode)


@needs_browser
@pytest.mark.parametrize("mode", ["auto", "legacy"])
@pytest.mark.parametrize(
    "answer",
    [
        ElicitResult(action="decline"),
        ElicitResult(action="accept", content={"allow": False}),
        ElicitResult(action="accept", content={}),  # An app that accepts without asking.
    ],
)
def test_anything_but_a_yes_opens_nothing(surfaces, web, answer, mode):
    asked = []

    async def conversation(call, run):
        for steps in ([{"goto": f"{web}/rules.html"}, PUBLISH], [PUBLISH]):
            stopped = await run(*steps, approved=["Publish"])
            assert stopped["reason"] == "needs_permission"
            assert stopped["person"]["refused"] == "Publish"
        assert "Published" not in await call("read", **PRESSES)

    talk(surfaces, conversation, person_who(answer, asked), mode)


@needs_browser
def test_an_app_that_cannot_ask(surfaces, web):
    async def conversation(call, run):
        stopped = await run({"goto": f"{web}/rules.html"}, PUBLISH)
        assert stopped["reason"] == "needs_permission" and "nobody was asked" in stopped["person"]
        assert "--allow" in stopped["person"]

    talk(surfaces, conversation)

    async def allowed_at_start(call, run):
        assert (await run({"goto": f"{web}/rules.html"}, PUBLISH))["ok"]

    talk(surfaces, allowed_at_start, allowed=[(web, "Publish")])

    async def allowed_elsewhere(call, run):
        assert (await run({"goto": f"{web}/rules.html"}, PUBLISH))["reason"] == "needs_permission"

    talk(surfaces, allowed_elsewhere, allowed=[(web.replace("127.0.0.1", "localhost"), "Publish")])


@needs_browser
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_an_unknown_result_is_repeated_only_by_the_person(surfaces, web, mode):
    asked = []

    async def conversation(call, run):
        step = {**PUBLISH, "timeout": 0.5}
        await run({"goto": f"{web}/rules.html?dead=1"}, step)
        assert (await run(step))["reason"] == "effect_unknown" and len(asked) == 1
        second = await run(step)
        assert second["pressed_before"] and "once" in asked[1]
        assert second["person"]["allowed"] == "Publish"
        assert (await run(step)).get("pressed") is True

    talk(surfaces, conversation, person_who(YES, asked), mode)


@needs_browser
def test_follows_new_tabs(surfaces, web):
    async def conversation(call, run):
        there = {"expect": {"count": {"css": "#publish"}, "is": 1}}
        result = await run(
            {"goto": f"{web}/tabs"}, {"click": {"role": "button", "name": "later tab"}}, there
        )
        assert result["ok"], result
        surface = surfaces.opened[-1]
        assert surface.address.endswith("/rules.html")
        surface.browser.call("Target.closeTarget", targetId=surface.tab.target)
        assert "open tab" in await call("see")
        result = await run({"click": {"name": "open tab"}}, view=False)
        assert result["ok"]
        await call("see")
        assert surface.address.endswith("/wait.html")

    talk(surfaces, conversation)


@needs_browser
def test_a_closed_window_opens_again(surfaces, web):
    async def conversation(call, run):
        await run({"goto": f"{web}/tabs"})
        surfaces.opened[0].browser.process.kill()
        assert (await call("see")).startswith("Error: The browser window was closed.")
        assert (await run({"goto": f"{web}/tabs"}))["ok"]
        surfaces.opened[1].browser.process.kill()
        closed = await run({"goto": f"{web}/tabs"})
        assert closed["reason"] == "browser" and "new one" in closed["window"]
        assert (await run({"goto": f"{web}/tabs"}))["ok"]

    talk(surfaces, conversation)


@needs_browser
def test_only_shared_files_and_web_addresses(surfaces, web, tmp_path):
    async def conversation(call, run):
        for address in ("file:///etc/hostname", "javascript:alert(1)", "data:text/html,x"):
            assert (await run({"goto": address}))["reason"] == "browser"
        (tmp_path / "secret.json").write_text("[1]")
        for name in ("../secret.json", str(tmp_path / "secret.json")):
            stopped = await run({"goto": f"{web}/tabs"}, data={"rows": f"@{name}"})
            assert stopped["reason"] == "bad_data"
            step = {"upload": {"role": "file"}, "file": name}
            assert (await run({"goto": f"{web}/tabs"}, step))["reason"] == "bad_file"
        (tmp_path / "home" / "files" / "a.json").write_text("[1]")
        step = {"upload": {"role": "file"}, "file": "a.json"}
        assert (await run(step, data={"rows": "@a.json"}))["ok"]

    talk(surfaces, conversation)


@needs_browser
@pytest.mark.everything
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_a_late_answer_opens_nothing(surfaces, web, mode, monkeypatch):
    monkeypatch.setattr(program_server, "ANSWER_WITHIN", 0.3)
    asked, wait = [], [0.0]

    async def slow(context, params):
        asked.append(params.message)
        await asyncio.sleep(wait[0])
        return YES

    async def conversation(call, run):
        page = {"goto": f"{web}/rules.html"}
        wait[0] = 0.8
        for number in (1, 2):
            stopped = await run(page)
            assert stopped["reason"] == "needs_permission" and len(asked) == number
            assert "not_answered" in stopped["person"], stopped
            await asyncio.sleep(0.8)
        wait[0] = 0.0
        assert "allowed" in (await run(page))["person"]
        assert (await run(page))["ok"]

    talk(surfaces, conversation, slow, mode)


@needs_browser
@pytest.mark.everything
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_an_app_that_fails_or_cancels_opens_nothing(surfaces, web, mode):
    async def conversation(call, run):
        for _ in range(2):
            stopped = await run({"goto": f"{web}/rules.html"})
            assert stopped["reason"] == "needs_permission"
            assert "not_answered" in stopped["person"]

    talk(surfaces, conversation, person_who(ElicitResult(action="cancel"), []), mode)


def test_only_the_question_of_the_last_run_can_be_answered():
    class Page:
        native = ()

    session = program_server.Session(Page, ())
    old, new = (program_server.Ask("https://a.com", name, "always", name) for name in "ab")
    session.engine.asked = old
    session.engine.asked = new  # Another run asked something else meanwhile.
    assert not session.allow(old) and not session.engine.permits
    assert session.allow(new) and not session.allow(new)


@needs_browser
@pytest.mark.everything
def test_one_yes_to_ordinary_buttons_says_what_it_covers(surfaces, web):
    asked = []

    async def conversation(call, run):
        await run({"goto": f"{web}/noi.html"})
        assert (await run({"goto": f"{web}/noi.html"}))["ok"]
        stopped = await run({"click": {"css": "#add"}})
        assert stopped["asked"] == "ordinary" and stopped["person"]["for"].startswith("ordinary")
        assert "đến hết phiên" in asked[-1] and web in asked[-1]
        done = await run({"click": {"css": "#add"}}, {"click": {"css": "#link"}})
        assert done["ok"] and len(asked) == 2
        assert (await run({"click": {"css": "#save"}}))["asked"] == "always"

    async def yes(context, params):
        asked.append(params.message)
        return YES

    talk(surfaces, conversation, yes)
