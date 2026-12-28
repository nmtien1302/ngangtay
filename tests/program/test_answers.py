"""The lettered answers of a question are ordinary buttons, whatever they say, and nothing else gets through that way.
On site/tracnghiem.html, whose first questions are built like those of a real test site."""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import needs_browser

from ngangtay.execution.program import Engine
from ngangtay.safety.tiers import ALWAYS, ORDINARY, judge

SITE = Path(__file__).parent / "site"


@pytest.fixture(scope="module")
def web():
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/tracnghiem.html"
    server.shutdown()


def go(engine, *steps):
    return engine.run({"steps": list(steps), "view": False, "timeout": 0.6})


def click(css):
    return {"click": {"css": css}}


def proven(css):
    return {**click(css), "then": {"text": {"css": "#log"}, "has": "never"}}


def log(page):
    return page.evaluate("document.getElementById('log').textContent").split()


def opened(page, web):
    """A session in which the person allowed the ordinary buttons of this site, and nothing else."""
    page.goto(web)
    engine = Engine(page)
    assert go(engine, click("#start"))["asked"] == "ordinary"
    engine.grant(engine.asked)
    return engine


@needs_browser
def test_answers_are_pressed_without_a_question_whatever_they_say(page, web):
    engine = opened(page, web)
    ids = [f"q{q}-{k}" for q in (1, 2) for k in (1, 2, 3, 4)] + ["q3-1", "q3-2"]
    result = go(engine, *(click(f"#{i}") for i in ids))
    assert result["ok"], result
    assert log(page) == ids


@needs_browser
def test_the_whole_answer_is_the_same_answer_as_its_letter(page, web):
    engine = opened(page, web)
    assert go(engine, click("#q1-item1"), click("#q1-item3"), click("#q2-item3"))["ok"]
    assert log(page) == ["q1-item1", "q1-item3", "q2-item3"]


@needs_browser
def test_the_first_answer_still_needs_the_yes_for_ordinary_buttons(page, web):
    page.goto(web)
    engine = Engine(page)
    assert go(engine, click("#q1-2"))["asked"] == "ordinary" and log(page) == []


@needs_browser
def test_a_real_button_does_not_pass_as_an_answer(page, web):
    engine = opened(page, web)
    # "real" is a true list, but it shares its question with a menu of commands, so both are asked about.
    names = """delete pay over q3-3 q3-4 gap-1 gap-2 editor-1 editor-x1 menu-1 menu-2 two-1 label-1 drawn-1 form-1 form-3
    link-1 danger-1 radio-1 real-3 under-1 under-2""".split()
    hidden = {"dialog": ["dialog-1", "dialog-2", "dialog-3"], "float": ["float-1", "float-3"]}
    for part, inside in {"": names, **hidden}.items():
        if part:
            page.evaluate(f"$('{part}').hidden = false")
        for name in inside:
            stopped = go(engine, proven(f"#{name}"))
            assert stopped["reason"] == "needs_permission" and stopped["asked"] == "always", (name, stopped)  # fmt: skip
        if part:
            page.evaluate(f"$('{part}').hidden = true")
    assert go(engine, proven("#handin"))["asked"] == "send"
    assert log(page) == []


@needs_browser
def test_the_delete_key_on_an_answer_is_not_an_answer(page, web):
    engine = opened(page, web)
    page.evaluate("$('q1-2').focus()")
    step = {"press": "Delete", "then": proven("#x")["then"]}
    assert go(engine, step)["asked"] == "always"


@needs_browser
def test_an_answer_that_stops_being_one_is_asked_about_again(page, web):
    engine = opened(page, web)
    assert go(engine, click("#q1-2"))["ok"]
    page.evaluate("$('q1-3').textContent = 'Xóa'")
    stopped = go(engine, proven("#q1-2"))
    assert stopped["reason"] == "needs_permission" and stopped["asked"] == "always"
    assert log(page) == ["q1-2"]


def answer(**more):
    return {"name": "A", "role": "button", "site": "https://a.com", "text": "", "hint": "button btn", "said": "",
            "row": "A Remove", "choice": "mark", **more}  # fmt: skip


def test_every_other_sign_counts_for_an_answer_as_for_any_button():
    assert judge(answer()) == ("A", ORDINARY, False)
    assert judge(answer(choice=None)).tier == ALWAYS
    for sign in ({"commits": True}, {"popup": True}, {"dialog": True}, {"opaque": True}, {"hint": "btn-danger"}, {"role": "radio"},
                 {"role": "checkbox"}, {"role": "option"}, {"said": "Xóa cả đề?"}, {"leads": "https://b.com/"}, {"enter": True},
                 {"leads": "https://a.com/delete/1"}, {"name": "Xóa"}, {"name": "Xóa A"}, {"name": "Thanh toán"}, {"name": ""}):  # fmt: skip
        assert judge(answer(**sign)).tier == ALWAYS, sign


@pytest.mark.parametrize(
    ("name", "tier"),
    [
        ("A. Remove the role from the server", ORDINARY), ("B) Mở và gửi lại tệp cho máy chủ", ORDINARY), ("C. Write", ORDINARY),
        ("A. Xóa", ALWAYS), ("A. Xóa đề thi", ALWAYS), ("B. Ghi đè", ALWAYS), ("C. Nộp bài", ALWAYS), ("D. Lưu", ALWAYS),
        ("A. Thanh toán đơn hàng này ngay bây giờ", ALWAYS), ("A. Nâng gói lên 200.000đ mỗi tháng", ALWAYS),
        ("A. Xóa vĩnh viễn toàn bộ tệp trong thư mục", ALWAYS),
    ],
)  # fmt: skip
def test_an_answer_written_on_the_button_must_not_read_as_a_command(name, tier):
    assert judge(answer(name=name, choice="text")).tier == tier
