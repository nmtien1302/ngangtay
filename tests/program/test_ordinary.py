"""One yes covers the ordinary buttons and links of one origin in a session, and nothing else. On site/noi.html."""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import needs_browser

from ngangtay.execution.program import Engine

SITE = Path(__file__).parent / "site"
pytestmark = needs_browser


@pytest.fixture(scope="module")
def web():
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield [f"http://127.0.0.1:{server.server_port}/noi.html" for server in servers]
    for server in servers:
        server.shutdown()


def go(engine, *steps):
    return engine.run({"steps": list(steps), "view": False, "timeout": 0.6})


def click(css):
    return {"click": {"css": css}, "then": {"text": {"css": "#log"}, "has": "never"}}


def plain(css):
    return {"click": {"css": css}}


def log(page):
    return page.evaluate("document.getElementById('log').textContent").split()


def opened(page, address):
    """A session in which the person allowed the ordinary buttons and links, and sending."""
    page.goto(address)
    engine = Engine(page)
    for css, tier in (("#add", "ordinary"), ("#send", "send")):
        assert go(engine, click(css))["asked"] == tier
        engine.grant(engine.asked)
    return engine


def test_one_yes_covers_the_ordinary_ones_on_this_origin_only(page, web):
    page.goto(web[0])
    engine = Engine(page)
    assert go(engine, plain("#add"))["asked"] == "ordinary" and log(page) == []
    engine.grant(engine.asked)
    ids = ["add", "tab", "link", "item", "nav", "plainrow", "inform"]
    assert go(engine, *(plain(f"#{i}") for i in ids), plain("x-send"))["ok"]
    assert log(page) == [*ids, "shadow"]
    assert go(engine, click("#send"))["asked"] == "send"  # Sending is a question of its own.
    page.goto(web[1])
    assert go(engine, plain("#add"))["asked"] == "ordinary" and log(page) == []


def test_a_yes_to_sending_does_not_open_the_ordinary_ones(page, web):
    page.goto(web[0])
    engine = Engine(page)
    go(engine, click("#send"))
    engine.grant(engine.asked)
    assert go(engine, plain("#add"))["asked"] == "ordinary" and log(page) == []


STILL = """save yes cross gone pay over bin class blank out script acts buys method priced submit reset fake far
unmarked bubbled""".split()


def test_what_is_still_asked_about_every_time(page, web):
    engine = opened(page, web[0])
    for name in STILL:
        stopped = go(engine, click(f"#{name}"))
        assert stopped["reason"] == "needs_permission" and stopped["asked"] == "always", (
            name,
            stopped,
        )
        assert engine.asked.target, name
    for step in ({"select": {"css": "#none"}, "option": "x", "optional": True}, {"goto": web[0]}):
        assert go(engine, step).get("asked", "always") == "always"
    assert log(page) == []


def test_every_button_of_a_dialog_is_asked_about_each_time(page, web):
    engine = opened(page, web[0])
    page.evaluate("$('pane').hidden = false")
    for name in ("next", "dsend", "cancel"):
        assert go(engine, click(f"#{name}"))["asked"] == "always", name
    assert log(page) == []
    go(engine, click("#next"))
    engine.grant(engine.asked)
    assert go(engine, click("#cancel"))["reason"] == "needs_permission" and log(page) == []
    go(engine, plain("#next"))
    engine.grant(engine.asked)
    assert go(engine, plain("#next"))["ok"] and log(page) == ["next"]
    assert go(engine, plain("#next"))["asked"] == "always" and log(page) == ["next"]


@pytest.mark.parametrize(("css", "key"), [("#field", "Enter"), ("#only", "Enter"), ("#submit", "Enter"), ("#submit", "Space"),
                                          ("#field", "Ctrl+Enter"), ("#fake", "Enter")])  # fmt: skip
def test_a_form_that_is_sent_by_a_key_is_asked_about_each_time(page, web, css, key):
    engine = opened(page, web[0])
    page.evaluate(f"(e => {{ e.tabIndex = 0; e.focus(); }})(document.querySelector('{css}'))")
    stopped = go(engine, {"press": key, "then": {"text": {"css": "#log"}, "has": "never"}})
    assert stopped["reason"] == "needs_permission" and stopped["asked"] == "always", stopped
    assert log(page) == []
