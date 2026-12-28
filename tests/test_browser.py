"""The agent's own browser, against a real Chrome on a virtual screen."""

import base64
import io
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest
from PIL import Image

from ngangtay.adapters.browser import BrowserComputer, web_address
from ngangtay.bench import selftest
from ngangtay.core import ActionError
from ngangtay.execution.executor import Executor
from ngangtay.perception.screen import compare

CHROME = next(filter(None, map(shutil.which, ("google-chrome", "chromium"))), None)
desktop = pytest.mark.desktop
needs = pytest.mark.skipif(not (CHROME and shutil.which("Xvfb")), reason="needs Xvfb and Chrome")

PAGE = """<!doctype html><meta charset=utf-8><title>one</title>
<style>* { position: absolute; margin: 0 } body, html { inset: 0 }</style>
<input id=text style="left:20px;top:20px;width:300px;height:30px">
<select id=list style="left:20px;top:80px;width:200px;height:30px" onchange="log('chose ' + value)">
  <option>Hà Nội<option>Hải Phòng<option>Đà Nẵng</select>
<button style="left:20px;top:140px;width:120px;height:30px" onclick="log(confirm('Xóa nhé?'))">ask</button>
<button style="left:160px;top:140px;width:120px;height:30px" onclick="log(prompt('Tên?'))">name</button>
<a href="/two" target=_blank style="left:20px;top:200px;width:120px;height:30px">new tab</a>
<a href="/two" style="left:160px;top:200px;width:120px;height:30px">same tab</a>
<div draggable=true style="left:20px;top:260px;width:80px;height:40px;background:#fc0"
  ondragstart="event.dataTransfer.setData('text', 'card')">card</div>
<div style="left:300px;top:260px;width:200px;height:100px;background:#cdf"
  ondragover="event.preventDefault()"
  ondrop="event.preventDefault(); log('dropped ' + event.dataTransfer.getData('text'))">here</div>
<input type=file style="left:20px;top:380px;width:240px;height:30px"
  onchange="files[0].text().then(t => log(files[0].name + ': ' + t))">
<button style="left:300px;top:140px;width:120px;height:30px"
  onclick="fetch('/slow').then(() => log('answered'))">fetch</button>
<p id=log style="left:400px;top:20px"></p>
<script>const log = t => document.getElementById('log').textContent = t
addEventListener('keydown', e => { if (e.ctrlKey && e.key === 's') { e.preventDefault(); log('saved') } })
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(0.7)
        body = (PAGE if self.path == "/" else "<title>two</title><h1>two</h1>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser")
    start = folder / "chrome"
    start.write_text(f'#!/bin/sh\nexec {CHROME} --no-sandbox --test-type --disable-gpu "$@"\n')
    start.chmod(0o700)
    server = subprocess.Popen(
        ["Xvfb", "-displayfd", "1", "-screen", "0", "1920x1080x24", "-noreset"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )  # fmt: skip
    before = dict(os.environ)
    os.environ["DISPLAY"] = f":{server.stdout.readline().strip()}"
    os.environ["NGANGTAY_BROWSER"] = str(start)
    computer = BrowserComputer(folder / "profile")
    yield computer
    computer.close()
    os.environ.clear()
    os.environ.update(before)
    server.terminate()
    server.wait(10)


@pytest.fixture
def act(browser, site):
    executor = Executor(browser)
    executor.run([{"do": "open", "text": site}])

    def run(*actions):
        executor.look()
        return executor.run(list(actions))

    return run


def read(browser, code):
    return browser._script(f"() => {code}")


def log(browser):
    return read(browser, "document.getElementById('log').textContent")


def click(x, y, do="left_click"):
    return {"do": do, "at": [x, y]}


@pytest.mark.parametrize(
    "text, address",
    [("example.com/a", "https://example.com/a"), ("HTTP://x.vn", "HTTP://x.vn")],
)
def test_web_address(text, address):
    assert web_address(text) == address


@pytest.mark.parametrize("text", ["file:///etc/passwd", "javascript:alert(1)", "chrome://settings", "data:,x"])  # fmt: skip
def test_only_web_pages_open(text):
    with pytest.raises(ActionError):
        web_address(text)


@desktop
@needs
def test_typing_and_shortcuts(act, browser):
    text = "Nguyễn Thị Hạnh 😀 #1"
    report = act(click(60, 35), {"do": "type", "text": text}, {"do": "key", "text": "ctrl+s"})
    assert report.complete, report.lines
    assert read(browser, "document.getElementById('text').value") == text
    assert log(browser) == "saved"
    act({"do": "key", "text": "ctrl+a"}, {"do": "type", "text": "mới"})
    assert read(browser, "document.getElementById('text').value") == "mới"


@desktop
@needs
def test_list(act, browser):
    report = act(click(60, 95), {"do": "type", "text": "đà nẵng"})
    assert "Hải Phòng" in report.lines[0]
    assert log(browser) == "chose Đà Nẵng"
    assert not act(click(60, 95), {"do": "type", "text": "H"}).complete  # Two of them fit.


@desktop
@needs
@pytest.mark.parametrize("key, answer", [("Return", "true"), ("Escape", "false")])
def test_question_from_the_page(act, browser, key, answer):
    report = act(click(60, 155), click(60, 35))
    assert "Xóa nhé?" in report.lines[0]
    assert report.done == 1  # The next click would have gone under the question.
    assert act({"do": "key", "text": key}).complete
    assert log(browser) == answer


@desktop
@needs
def test_answer_to_a_prompt(act, browser):
    act(click(200, 155))
    act({"do": "type", "text": "Hạnh"}, {"do": "key", "text": "Return"})
    assert log(browser) == "Hạnh"


@desktop
@needs
def test_links_tabs_and_back(act, browser):
    act(click(200, 210))
    assert read(browser, "document.title") == "two"
    act({"do": "key", "text": "alt+Left"})
    assert read(browser, "document.title") == "one"
    act(click(50, 210))
    act({"do": "wait", "seconds": 0.3})
    assert read(browser, "document.title") == "two"
    act({"do": "key", "text": "ctrl+w"})
    assert read(browser, "document.title") == "one"


@desktop
@needs
def test_drag_and_drop(act, browser):
    act({"do": "drag", "from": [50, 280], "at": [380, 300]})
    assert log(browser) == "dropped card"
    act(click(60, 35), {"do": "type", "text": "x"})  # Nothing still hangs on the pointer.
    assert read(browser, "document.getElementById('text').value") == "x"


@desktop
@needs
def test_waits_for_data_from_the_server(act, browser):
    act(click(360, 155))
    assert log(browser) == "answered"


@desktop
@needs
def test_works_in_a_minimized_window(act, browser):
    window = browser._call("Browser.getWindowForTarget")["windowId"]
    browser._call("Browser.setWindowBounds", windowId=window, bounds={"windowState": "minimized"})
    try:
        assert act(click(60, 35), {"do": "type", "text": "x"}).complete
        assert read(browser, "document.getElementById('text').value") == "x"
    finally:
        browser._call("Browser.setWindowBounds", windowId=window, bounds={"windowState": "normal"})


@desktop
@needs
def test_file_for_the_page(act, browser, monkeypatch, tmp_path):
    monkeypatch.setenv("NGANGTAY_HOME", str(tmp_path))
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "đề.txt").write_text("Câu 1", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret")
    report = act(click(60, 395), {"do": "type", "text": "../secret.txt"})
    assert "đề.txt" in report.lines[0]
    assert not report.complete
    assert act({"do": "type", "text": "đề.txt"}, {"do": "wait", "seconds": 0.1}).complete
    assert log(browser) == "đề.txt: Câu 1"
    act(click(60, 395), {"do": "key", "text": "Escape"}, click(60, 35), {"do": "type", "text": "x"})
    assert read(browser, "document.getElementById('text').value") == "x"


@desktop
@needs
def test_own_cursor_is_seen_by_people_only(act, browser):
    from Xlib.display import Display

    display = Display()

    def pointer():
        place = display.screen().root.query_pointer()
        return place.root_x, place.root_y

    def orange():
        """Pixels in the cursor's colour, in what a person sees."""
        shot = browser._call("Page.captureScreenshot", format="png")["data"]
        pixels = np.asarray(Image.open(io.BytesIO(base64.b64decode(shot))).convert("RGB"))
        return (np.abs(pixels[500:530, 600:630].astype(int) - (232, 89, 12)).max(axis=2) < 9).sum()

    before, clean = pointer(), browser.screenshot()
    assert orange() == 0
    act({"do": "move", "at": [600, 500]})
    assert not compare(clean, browser.screenshot()).visible
    browser._browser.listen(1)  # It comes back when the agent has stopped looking.
    assert orange() > 50
    assert pointer() == before
    display.close()


@desktop
@needs
def test_practice_tasks(browser):
    rows = selftest.run(browser, say=lambda line: None)
    assert all(row["passed"] for row in rows), rows
