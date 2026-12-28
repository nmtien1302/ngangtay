"""Which presses are asked about, and what a yes is good for. On site/quyen.html, no model."""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import needs_browser
from person import Ordinary

from ngangtay.safety.tiers import ALWAYS, SEND, site_of, tier_of

SITE = Path(__file__).parent / "site"


@pytest.mark.parametrize(
    ("name", "tier"),
    [
        ("Lưu", None), ("Đăng nhập", None), ("Đăng ký", None), ("0,5 đ", None), ("Áo 200.000đ", None),
        ("Gửi", SEND), ("Đăng bài", SEND), ("Xác nhận xuất bản", SEND), ("Submit", SEND),
        ("Gửi 500.000đ", ALWAYS), ("Gửi và thanh toán", ALWAYS), ("Đăng xuất", ALWAYS), ("Xóa", ALWAYS),
        ("Move to trash", ALWAYS), ("Ghi đè", ALWAYS), ("Thay thế tệp", ALWAYS), ("Confirm", ALWAYS),
    ],
)  # fmt: skip
def test_tier_of_a_name(name, tier):
    assert tier_of(name) == tier


def test_the_site_is_the_exact_origin():
    assert site_of("HTTPS://A.com:443/x?y#z") == site_of("https://a.com/other") == "https://a.com"
    others = ("http://a.com", "https://a.com:444", "https://b.a.com", "https://a.com@evil.com/")
    assert len({site_of(address) for address in others} | {"https://a.com"}) == 5


@pytest.fixture(scope="module")
def web():
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield [f"http://127.0.0.1:{server.server_port}/quyen.html" for server in servers]
    for server in servers:
        server.shutdown()


def go(engine, *steps):
    return engine.run({"steps": list(steps), "view": False, "timeout": 1})


def click(css, done):
    return {"click": {"css": css}, "then": {"text": {"css": "#log"}, "has": done}}


def log(page):
    return page.evaluate("document.getElementById('log').textContent").split()


SENDS, PAYS = click("#send", "send"), click("#pay", "pay")


@needs_browser
def test_a_yes_to_send_counts_for_that_origin_and_for_sending_only(page, web):
    page.goto(web[0])
    engine = Ordinary(page)
    # "approved" and a payment in the same program change nothing about the question.
    program = {"steps": [{"click": {"name": "Gửi"}, "then": SENDS["then"]},
                         {"click": {"name": "Thanh toán"}, "then": PAYS["then"]}],
               "approved": ["Gửi", "Thanh toán"], "view": False}  # fmt: skip
    stopped = engine.run(program)
    assert stopped["asked"] == "send" and "also_covered" not in stopped and log(page) == []
    engine.grant(engine.asked)
    stopped = engine.run(program)
    assert stopped["asked"] == "always" and stopped["control"] == "Thanh toán"
    assert log(page) == ["send"]
    assert go(engine, {"goto": web[0]}, SENDS)["ok"]  # Not asked again on this site.
    stopped = go(
        engine, {"goto": web[1]}, SENDS
    )  # The same button on another port is another site.
    assert stopped["reason"] == "needs_permission" and log(page) == []


@needs_browser
def test_a_yes_to_the_rest_is_good_for_one_press_in_the_next_run(page, web):
    page.goto(web[0])
    engine = Ordinary(
        page, allowed=[(web[0].rsplit("/", 1)[0], "Thanh toán")]
    )  # --allow opens sending only.
    assert go(engine, PAYS)["asked"] == "always"
    engine.grant(engine.asked)
    assert go(engine, PAYS)["ok"] and log(page) == ["pay"]
    again = click("#pay", "pay pay")
    assert go(engine, again)["reason"] == "needs_permission"
    engine.grant(engine.asked)
    assert go(engine, {"click": {"css": "#plain"}})["ok"]  # The yes was not used, so it is gone.
    assert go(engine, again)["reason"] == "needs_permission" and log(page) == ["pay", "plain"]


@needs_browser
def test_a_yes_for_one_row_does_not_open_another(page, web):
    page.goto(web[0])
    engine = Ordinary(page)
    stopped = go(engine, click("li:nth-child(1) .del", "del-Một"))
    assert stopped["reason"] == "needs_permission" and engine.asked.near == "Một"
    engine.grant(engine.asked)
    assert go(engine, click("li:nth-child(2) .del", "del-Hai"))["reason"] == "needs_permission"
    assert log(page) == []


@needs_browser
@pytest.mark.parametrize(
    ("css", "tier", "name"),
    [
        ("#replace", "always", "Replace file"),
        ("#icon", "always", "a control without a name"),
        ("#icon svg", "always", "a control without a name"),
        ("#lies", "always", "OK [Xóa hết]"),
        ("#line", "always", "Delete"),
        ("#other", "always", "another site"),
        ("#toggle", "send", "Publish now"),
    ],
)
def test_presses_that_were_not_asked_about(page, web, css, tier, name):
    page.goto(web[0])
    engine = Ordinary(page)
    stopped = go(engine, click(css, "x"))
    assert stopped["reason"] == "needs_permission", stopped
    assert stopped["asked"] == tier and name in stopped["control"]
    if css != "#other":
        assert go(engine, {"fill": {"css": css}, "text": "x"})["reason"] == "not_editable"
        assert go(engine, {"check": {"css": css}, "then": {"page_has": "x y"}})["reason"] == "needs_permission"  # fmt: skip
    assert log(page) == []


@needs_browser
def test_keys_that_send_or_delete(page, web):
    page.goto(web[0])
    engine = Ordinary(page)
    chat, done = {"fill": {"css": "#chat"}, "text": "hi"}, {"text": {"css": "#log"}, "has": "chat"}
    assert go(engine, chat, {"press": "Shift+Enter"})["ok"]
    assert go(engine, chat, {"press": "Enter"})["reason"] == "needs_then"
    stopped = go(engine, chat, {"press": "Enter", "then": done})
    assert stopped["asked"] == "send" and log(page) == []
    engine.grant(engine.asked)
    assert go(engine, {"press": "Enter", "then": done})["ok"] and log(page) == ["chat"]
    search = {"fill": {"css": "#find input"}, "text": "a"}
    found = {"press": "Enter", "then": {"text": {"css": "#log"}, "has": "find"}}
    assert go(engine, search, found, {"press": "Backspace"})["ok"]  # The same yes covers it.
    page.evaluate("document.activeElement.blur()")
    assert go(engine, {"press": "Delete", "then": {"page_has": "x y"}})["asked"] == "always"


@needs_browser
@pytest.mark.parametrize(
    ("says", "asks"),
    [("Tổng cộng 1.250.000 đ", True), ("Xóa 3 mục đã chọn?", True), ("Đã lưu xong.", False)],
)
def test_ok_under_a_question_about_money_or_deleting(page, web, says, asks):
    page.goto(f"{web[0]}?says={says}")
    engine = Ordinary(page)
    result = go(engine, {"click": {"css": "#open"}}, click("#ok", "ok"))
    assert result.get("asked") == ("always" if asks else None), result
    assert log(page) == ([] if asks else ["ok"])
    if asks:
        assert engine.asked.near.startswith(says[:9])
        assert go(engine, {"click": {"name": "Hủy"}})["ok"]
