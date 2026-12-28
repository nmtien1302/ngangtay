"""The ways around the gate of 0.6.0, on site/soat.html. Nothing but reading and filling in text is free on a web page."""

import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import needs_browser

from ngangtay.execution.program import Engine

SITE = Path(__file__).parent / "site"
NEVER = {"text": {"css": "#log"}, "has": "never"}

pytestmark = needs_browser


@pytest.fixture(scope="module")
def web():
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/soat.html"
    server.shutdown()


def go(engine, *steps):
    return engine.run({"steps": list(steps), "view": False, "timeout": 0.6})


def click(css, done="never"):
    return {"click": {"css": css}, "then": {"text": {"css": "#log"}, "has": done}}


def log(page):
    return page.evaluate("document.getElementById('log').textContent").split()


FOCUS = "document.getElementById('{}').focus()"
SHADOW = "document.getElementById('{}').root.{}.focus()"
WAYS = {
    "unknown_x": ("", click("#x")),
    "unknown_agree": ("", click("#yes")),
    "unknown_ok": ("", click("#ok")),
    "send_and_more": ("", click("#mix")),
    "link_that_deletes": ("", click("#link")),
    "plain_words": ("", click("#title")),
    "box": ("", {"check": {"css": "#box"}}),
    "select_that_acts": ("", {"select": {"css": "#pick"}, "option": "Hai"}),
    "upload_that_acts": ("", {"upload": {"css": "#file"}, "file": "a.txt"}),
    "enter_on_a_radio": (FOCUS.format("radio"), {"press": "Enter", "then": NEVER}),
    "enter_in_open_shadow": (SHADOW.format("open", "firstChild"), {"press": "Enter", "then": NEVER}),
    "enter_in_closed_shadow": (SHADOW.format("closed", "firstChild"), {"press": "Enter", "then": NEVER}),
    "space_in_open_shadow": (SHADOW.format("open", "lastChild"), {"press": "Space", "then": NEVER}),
    "click_in_open_shadow": ("", click("#open")),
    "click_in_closed_shadow": ("", click("#closed")),
    "one_key": ("", {"press": "#"}),
    "escape": ("", {"press": "Escape"}),
    "arrow": ("", {"press": "ArrowDown"}),
    "send_keys": (FOCUS.format("field"), {"press": "Ctrl+Enter", "then": NEVER}),
    "address": ("", {"goto": "about:blank"}),
}  # fmt: skip


@pytest.mark.parametrize("way", WAYS)
def test_is_asked_about(page, web, tmp_path, way):
    before, step = WAYS[way]
    (tmp_path / "a.txt").write_text("x")
    page.goto(web)
    if before:
        page.evaluate(before)
    engine = Engine(page, files=tmp_path)
    result = go(engine, step)
    # A chat is a box of its own, and "Trong bóng" is a button that nothing speaks against.
    tier = {"enter_in_open_shadow": "send", "space_in_open_shadow": "ordinary"}.get(way, "always")
    assert result["reason"] == "needs_permission" and result["asked"] == tier, result
    assert log(page) == []


@pytest.mark.parametrize("says", ["Gửi thư này cho 200 người?", "Bạn chắc chứ?"])
def test_ok_in_any_dialog_is_asked_about(page, web, says):
    page.goto(f"{web}?says={says}")
    assert go(Engine(page), click("#sure"))["reason"] == "needs_permission" and log(page) == []


@pytest.mark.parametrize(("first", "second"), [(".card:nth-of-type(1)", ".card:nth-of-type(2)"),
                                               (".same:nth-of-type(3)", ".same:nth-of-type(4)")])  # fmt: skip
def test_a_yes_for_one_box_does_not_open_its_twin(page, web, first, second):
    page.goto(web)
    engine = Engine(page)
    assert go(engine, click(f"{first} .del"))["reason"] == "needs_permission"
    yes = engine.asked
    engine.grant(yes)
    assert go(engine, click(f"{second} .del"))["reason"] == "needs_permission" and log(page) == []
    engine.grant(yes)
    assert go(engine, click(f"{first} .del", "del"))["ok"] and len(log(page)) == 1


@pytest.mark.parametrize(
    "change",
    [
        "history.pushState(0, '', '?item=2')",  # Another item under the same button, on the same site.
        "document.querySelector('.card').firstChild.textContent = 'Đơn C '",
        "const c = document.querySelector('.card'); c.innerHTML = c.innerHTML; c.lastChild.onclick = () => note('del0')",
        "location.reload()",
    ],
)
def test_a_yes_ends_when_the_target_changes(page, web, change):
    page.goto(web)
    engine, delete = Engine(page), click(".card .del:nth-of-type(1)", "del0")
    delete["click"]["nth"] = 1
    assert go(engine, delete)["reason"] == "needs_permission"
    engine.grant(engine.asked)
    page.evaluate(change)
    assert go(engine, delete)["reason"] == "needs_permission" and log(page) == []


def test_the_target_is_looked_at_again_right_before_the_press(page, web, monkeypatch):
    page.goto(web)
    engine, delete = Engine(page), click(".card:nth-of-type(1) .del", "del0")
    go(engine, delete)
    engine.grant(engine.asked)
    real = engine._permitted

    def permitted(ask):
        page.evaluate("document.querySelector('.card').firstChild.textContent = 'Đơn C '")
        return real(ask)

    monkeypatch.setattr(engine, "_permitted", permitted)
    assert go(engine, delete)["reason"] == "covered" and log(page) == []


def test_a_file_that_changes_after_the_yes_is_asked_about_again(page, web, tmp_path):
    (tmp_path / "a.txt").write_text("x")
    page.goto(web)
    engine, upload = Engine(page, files=tmp_path), WAYS["upload_that_acts"][1]
    go(engine, upload)
    engine.grant(engine.asked)
    (tmp_path / "a.txt").write_text("y")
    assert go(engine, upload)["reason"] == "needs_permission" and log(page) == []
    engine.grant(engine.asked)
    assert go(engine, upload)["ok"] and log(page) == ["file"]


def test_reading_and_filling_in_are_free_and_press_nothing(page, web):
    page.goto(web)
    engine = Engine(page)
    result = go(engine, {"fill": {"css": "#inside"}, "text": "a"}, {"fill": {"css": "#field"}, "text": "b\nc"},
                {"press": "Backspace"}, {"press": "Shift+Home"}, {"press": "x"}, {"press": "Tab"},
                {"select": {"css": "#pick"}, "option": "Một"}, {"uncheck": {"css": "#box"}},
                {"expect": {"visible": {"css": "#title"}}})  # fmt: skip
    assert result["ok"], result
    assert engine.see() and engine.read({"rows": {"css": ".card"}, "fields": {}})["ok"]
    assert log(page) == []
    for css in ("#x", "#file", "#link", "#open"):
        assert go(engine, {"fill": {"css": css}, "text": "a"})["reason"] == "not_editable"
    assert log(page) == []


def test_a_selection_is_one_question_for_exactly_these_rows(page):
    page.goto((SITE / "rules.html").as_uri())
    page.evaluate("document.getElementById('open').click()")
    engine = Engine(page)
    bank = {"rows": {"css": "#bank tr"}, "key": {"get": "attr:data-id"}}
    assert go(engine, {"pick": bank, "want": ["q11", "q12"]})["reason"] == "needs_permission"
    assert "q11, q12" in engine.asked.name
    engine.grant(engine.asked)
    assert go(engine, {"pick": bank, "want": ["q11", "q13"]})["reason"] == "needs_permission"
    engine.grant(engine.asked)
    assert go(engine, {"pick": bank, "want": ["q11", "q13"]})["ok"]
    assert json.dumps(page.evaluate("window.__dump()")["checked"]) == '["q11", "q13"]'
