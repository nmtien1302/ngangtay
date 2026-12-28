"""Web pages as a `core.Surface`: controls are found by role and name, not by pixels.

`WebSurface` is the agent's own browser window, with a cursor of its own. The person's mouse and
keyboard are never used. `Browser` and `Page` below it talk to Chrome or Edge over the Chrome
DevTools Protocol, and `page.js` answers the questions about the controls.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from websockets.exceptions import WebSocketException

from ..core import ActionError, SurfaceError
from .devtools import DevToolsError, default_profile, open_browser, web_address

PAGE_JS = (Path(__file__).parent / "page.js").read_text(encoding="utf-8")

KEYS = {
    "enter": ("Enter", "Enter", 13, "\r"), "tab": ("Tab", "Tab", 9, ""), "escape": ("Escape", "Escape", 27, ""),
    "backspace": ("Backspace", "Backspace", 8, ""), "delete": ("Delete", "Delete", 46, ""), "space": (" ", "Space", 32, " "),
    "arrowup": ("ArrowUp", "ArrowUp", 38, ""), "arrowdown": ("ArrowDown", "ArrowDown", 40, ""),
    "arrowleft": ("ArrowLeft", "ArrowLeft", 37, ""), "arrowright": ("ArrowRight", "ArrowRight", 39, ""),
    "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""), "pageup": ("PageUp", "PageUp", 33, ""),
    "pagedown": ("PageDown", "PageDown", 34, ""),
}  # fmt: skip
MODIFIERS = {"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "shift": 8}


class BrowserError(SurfaceError):
    pass


class TabClosed(BrowserError):
    """The tab was closed before this call reached it, so the call did nothing."""


class NoAnswer(BrowserError):
    """The browser did not answer a call within the time given for it."""


class Browser:
    def __init__(
        self,
        profile: Path | None = None,
        headless: bool = False,
        size: tuple[int, int] = (1280, 900),
        local_only: bool = False,
    ):
        """Without a profile the browser gets an empty one, which is deleted at the end."""
        self.temporary = None if profile else Path(tempfile.mkdtemp(prefix="ngangtay-"))
        self.headless = headless
        flags = [f"--window-size={size[0]},{size[1]}"]
        if self.temporary:
            flags += ["--disable-background-networking", "--disable-component-update",
                      "--disable-sync", "--disable-default-apps"]  # fmt: skip
        if local_only:  # For tests: only pages on this computer.
            flags.append(
                "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost"
            )
        if headless:
            flags.append("--headless=new")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            flags.append("--no-sandbox")
        try:
            self.socket, self.process = open_browser(profile or self.temporary, *flags)
        except DevToolsError as error:
            raise BrowserError(str(error)) from None
        self._next = 0
        self._answers: dict[int, dict] = {}
        self.pages: dict[str, Page] = {}
        self.opened: list[dict[str, Any]] = []
        """Tabs that appeared and that nobody has looked at yet."""
        self.closed: set[str] = set()
        self.gone = False
        """The connection ended, for example because the person closed the window."""

    def _take(self, longest: float) -> None:
        """Take in one message from the browser. TimeoutError when none comes in time."""
        try:
            message = json.loads(self.socket.recv(max(longest, 0)))
        except WebSocketException:
            self.gone = True
            raise BrowserError("The browser window was closed.") from None
        if "id" in message:
            self._answers[message["id"]] = message
        elif page := self.pages.get(message.get("sessionId", "")):
            page.event(message)
        elif message.get("method") == "Target.targetCreated":
            self.opened.append(message["params"]["targetInfo"])
        elif message.get("method") == "Target.targetDestroyed":
            self.closed.add(message["params"]["targetId"])

    def call(
        self, method: str, session: str | None = None, _wait: float = 20.0, **params: Any
    ) -> dict[str, Any]:
        self._next += 1
        mine = self._next
        message: dict[str, Any] = {"id": mine, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        try:
            self.socket.send(json.dumps(message))
        except WebSocketException:
            self.gone = True
            raise BrowserError("The browser window was closed.") from None
        deadline = time.monotonic() + _wait
        while mine not in self._answers:
            try:
                self._take(deadline - time.monotonic())
            except TimeoutError:
                raise NoAnswer(f"The browser didn't answer {method} within {_wait:g} s.") from None
        answer = self._answers.pop(mine)
        if "error" in answer:
            text = answer["error"].get("message") or ""
            if session in self.pages and "Session with given id not found" in text:
                # A tab that closes stops answering a moment before the browser says it is closed.
                self.closed.add(self.pages[session].target)
                raise TabClosed(f"{method}: the tab was closed")
            raise BrowserError(f"{method}: {text}")
        return answer["result"]

    def pump(self, seconds: float = 0.0) -> None:
        """Take in what the browser has to say, for at most this long, without asking it anything."""
        deadline = time.monotonic() + seconds
        while True:
            try:
                self._take(deadline - time.monotonic())
            except TimeoutError:
                return

    def page(self, url: str = "about:blank", target: str | None = None) -> Page:
        """A new tab, or the tab that `target` names."""
        if target is None:
            target = self.call("Target.createTarget", url="about:blank")["targetId"]
        session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        page = Page(self, session, target)
        self.pages[session] = page
        page.start()
        if url != "about:blank":
            page.goto(url)
        return page

    def close(self) -> None:
        """Close the browser if this object started it."""
        # It may be gone, or another thread may still be talking to it.
        with contextlib.suppress(Exception):
            if self.process:
                self.call("Browser.close", _wait=3.0)  # So that it saves its sign-ins.
        with contextlib.suppress(Exception):
            self.socket.close()
        if self.process:
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)
        if self.temporary:
            shutil.rmtree(self.temporary, ignore_errors=True)


class Page:
    ONCE = ("choose", "focusAll")
    """Page functions that change something."""
    QUIET_TYPES = ("EventSource", "WebSocket", "Ping", "Media", "CSPViolationReport")
    """Requests that stay open or don't matter for what the page shows."""
    LOAD = 20.0
    """How long goto waits, at most, for its own address: first for the server's answer, then for the document to load."""
    OLD_PAGE = 20.0
    """How long goto waits, at most, for a document that was already on its way in, before it opens its address anyway."""
    QUESTIONS = 3.0
    """How long goto waits, at most, for answers that the page still expects from its server."""
    ACT = 0.05
    """For this long after an answer from its server a page may still act on it, such as by leaving for another address."""
    AFTER_PRESS = 0.1
    """For this long after a press a page may still be about to say that it leaves (a script that waits a moment first)."""

    def __init__(self, browser: Browser, session: str, target: str = ""):
        self.browser = browser
        self.session = session
        self.target = target
        self.native: list[str] = []
        """Messages of browser-level dialogs (alert, confirm) that showed up and were closed."""
        self.main: str | None = None
        self.loading = False
        """The main document is being replaced by another one."""
        self.asked = 0.0
        """When the page last asked for another document (a link, a form). The load starts a moment later."""
        self.fresh = False
        """A new document has loaded and nothing has waited for it to get ready yet."""
        self.loads = 0
        self.documents: list[str] = []
        """The browser's ids of the documents this tab has shown, oldest first (the last few)."""
        self.shown = 0
        """How many documents this tab has shown."""
        self.url = ""
        self.wishes = 0
        """How often the page itself has asked to go to another address (a form, a link, a script, a refresh)."""
        self.wish = ""
        self.acted = 0.0
        """When this session last did something to the page: a press of the mouse or a key, typed text, a file, a choice."""
        self.pressed = 0.0
        """When the last press had been handed to the page. On a busy computer that is well after `acted`."""
        self.requests: dict[str, float] = {}
        self.framed: dict[str, str] = {}
        """The request for the document of each frame that is loading: frame to request."""
        self.answered = 0.0
        """When the server last finished answering a question of the page."""

    def call(self, method: str, _wait: float = 20.0, **params: Any) -> dict[str, Any]:
        return self.browser.call(method, self.session, _wait, **params)

    def start(self) -> None:
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Network.enable")
        self.main = self.call("Page.getFrameTree")["frameTree"]["frame"]["id"]
        self.call("Page.addScriptToEvaluateOnNewDocument", source=PAGE_JS)
        # Otherwise a window of the system opens, outside the page.
        self.call("Page.setInterceptFileChooserDialog", enabled=True)
        if not self.browser.headless:
            # Pages behave as if their window was in front, so that fields keep their focus.
            self.call("Emulation.setFocusEmulationEnabled", enabled=True)
            # A minimized window stops drawing and then answers no clicks. Chrome keeps drawing for
            # a screencast. Its tiny frames are not used.
            self.call("Page.startScreencast", format="jpeg", quality=1, maxWidth=16, maxHeight=16)

    def catch_up(self) -> None:
        """This tab was open before anyone listened to it, so find out whether it is loading."""
        state = self.evaluate("[document.readyState, location.href]")
        self.url = state[1]
        if state[0] != "complete" or state[1] == "about:blank":
            self.asked = time.monotonic()

    def event(self, message: dict[str, Any]) -> None:
        method, params = message.get("method"), message.get("params", {})
        if method == "Page.javascriptDialogOpening":
            kind = params.get("type")
            self.native.append(f"{kind}: {params.get('message', '')}")
            # An alert has one button. Anything that asks a question is answered "no" and reported.
            self.call("Page.handleJavaScriptDialog", accept=kind in ("alert", "beforeunload"))
        elif method == "Page.fileChooserOpened":
            self.native.append('file: the page asked for a file. Use the "upload" step instead.')
        elif method == "Page.frameRequestedNavigation" and params.get("frameId") == self.main:
            if params.get("disposition", "currentTab") == "currentTab":
                self.asked = time.monotonic()
                self.wishes += 1
                self.wish = params.get("url", "")
        elif method == "Page.frameStartedLoading" and params.get("frameId") == self.main:
            self.loading, self.asked = True, 0.0
        elif method == "Page.frameNavigated" and not params.get("frame", {}).get("parentId"):
            self.requests.clear()
            self.framed.clear()
            frame = params["frame"]
            self.documents = [*self.documents[-19:], frame.get("loaderId", "")]
            self.shown += 1
            self.url = frame.get("url", "") + frame.get("urlFragment", "")
        elif method == "Page.frameStoppedLoading" and params.get("frameId") == self.main:
            if self.loading:
                self.fresh = True
                self.loads += 1
            self.loading, self.asked = False, 0.0
        elif method in ("Page.frameStoppedLoading", "Page.frameDetached"):
            # A frame that shows another site gets a session of its own, and the end of its document is told only there.
            self.requests.pop(self.framed.pop(params.get("frameId"), None), None)
        elif method == "Network.requestWillBeSent":
            if params.get("type") not in self.QUIET_TYPES:
                self.requests[params["requestId"]] = time.monotonic()
                if params.get("type") == "Document" and params.get("frameId") != self.main:
                    self.framed[params["frameId"]] = params["requestId"]
        elif method in ("Network.loadingFinished", "Network.loadingFailed"):
            asked = self.requests.pop(params.get("requestId"), None)
            if asked is not None:
                self.answered = time.monotonic()

    def navigating(self) -> bool:
        return self.loading or (self.asked > 0 and time.monotonic() - self.asked < 1.5)

    def waiting_for_server(self) -> bool:
        """Has the page asked the server for something and not had the answer? A request open for long is a channel, not a question."""
        now = time.monotonic()
        return any(now - since < 4.0 for since in self.requests.values())

    def just_answered(self, within: float) -> bool:
        return time.monotonic() - self.answered < within

    def asked_since_acting(self) -> bool:
        """Is a question to the server open that the page asked after this session last acted on it?"""
        now = time.monotonic()
        return any(since >= self.acted and now - since < 4.0 for since in self.requests.values())

    def loaded(self, longest: float = 20.0) -> bool:
        """If another document is on its way, wait for it. False when it had not arrived after `longest` seconds."""
        deadline = time.monotonic() + longest
        while self.navigating():
            if time.monotonic() > deadline:
                self.loading, self.asked = False, 0.0  # It never ends; work with what is there.
                return False
            self.browser.pump(0.01)
        return True

    def ready(self, quiet: float = 0.12, longest: float = 3.0) -> None:
        """Wait until the page has stopped working: nothing loading, no question to the server open,
        and nothing drawn for a moment. A page that has just appeared still attaches its buttons and fetches its lists."""
        deadline = time.monotonic() + longest
        while time.monotonic() < deadline:
            self.browser.pump(0.01)
            if self.navigating():
                self.loaded()
                continue
            if self.waiting_for_server():
                continue
            try:
                if self.evaluate("window.__pc ? __pc.still() : 0") >= quiet * 1000:
                    break
            except BrowserError:
                pass
        self.fresh = False

    def finish(self, longest: float | None = None) -> str | None:
        """Before this tab is sent to another address: let what the page is in the middle of come to an end. The press just
        before may have sent a form or followed a link. An address opened on top of that either cuts the press off, or is
        cut off by it, or ends up under it. So a document on its way in is waited for (at most `longest` seconds), and
        so are answers the page expects from its server (at most QUESTIONS seconds) and what it does right after them.
        Only what the page asked its server since this session last acted on it counts: what it fetches by itself all
        the time is not waited for. A page that leaves by a script gets AFTER_PRESS seconds after the press to say so;
        one that waits longer than that without asking its server anything can't be seen coming.
        Returns what was still going on when the time ran out, or None."""
        longest = self.OLD_PAGE if longest is None else longest
        began = time.monotonic()
        self.browser.pump(0)
        if not self.navigating():
            # One trip to the page and back: what it asked for before this is known once the answer is in. The rest of
            # AFTER_PRESS is counted by the page's own timers. On a busy computer they run late, all of them, but in order:
            # a script that waits a shorter moment has run once this one has, whatever the clock here says.
            left = max(0.0, min(self.AFTER_PRESS, longest) - (time.monotonic() - self.pressed))
            moment = f"new Promise(r => setTimeout(() => setTimeout(r), {round(left * 1000)}))"
            try:
                self.call("Runtime.evaluate", _wait=2.0, expression=moment, awaitPromise=True)
            except BrowserError:
                pass
        while True:
            self.browser.pump(0)
            waited = time.monotonic() - began
            if self.navigating():
                if waited > longest:
                    return "a page that was still loading"
            elif (self.asked_since_acting() or self.just_answered(self.ACT)) and waited < min(
                self.QUESTIONS, longest
            ):
                pass
            elif time.monotonic() - max(self.acted, self.pressed) >= min(self.AFTER_PRESS, longest):
                return None
            self.browser.pump(0.005)

    def _cut_off(self, wishes: int, shown: int) -> bool:
        """Did the page itself take this tab somewhere while an address was being opened? The browser says so around
        the same moment, so this looks for a short while."""
        deadline = time.monotonic() + 0.25
        while True:
            if self.wishes > wishes or self.shown > shown:
                return True
            if time.monotonic() > deadline:
                return False
            self.browser.pump(0.01)

    def address_of(self, address: str) -> str:
        return address

    def goto(
        self,
        url: str,
        seconds: float | None = None,
        again: bool = True,
        old_page: float | None = None,
    ) -> dict[str, Any]:
        """Open an address in this tab and wait until that document has loaded. Every wait here has an end.

        1. What is already going on is allowed to end first (see finish), for at most `old_page` seconds.
        2. The address counts as opened when the browser has put the document it fetched for this very call into the
           tab. Where a redirect of the server or the page's own script takes it from there is not an error, and
           neither is an address that comes back with other parameters.
        3. If the page's own leaving cut this call off (the browser says net::ERR_ABORTED), the address is opened once
           more after that other page has loaded, but only when `again` is true. The caller passes False for an
           address that may do something that can't be undone.
        Returns what was unusual, usually nothing."""
        seconds = self.LOAD if seconds is None else seconds
        note: dict[str, Any] = {}
        left = self.finish(self.OLD_PAGE if old_page is None else old_page)
        if left:
            note["did_not_wait_longer_for"] = left
        answer: dict[str, Any] = {}
        for attempt in (1, 2):
            wishes, shown = self.wishes, self.shown
            try:
                answer = self.call("Page.navigate", _wait=seconds, url=url)
            except NoAnswer:
                try:
                    self.call("Page.stopLoading", _wait=2.0)
                except BrowserError:
                    pass
                raise BrowserError(f"{url} did not answer within {seconds:g} s") from None
            error = answer.get("errorText")
            if not error:
                break
            cut = error == "net::ERR_ABORTED" and self._cut_off(wishes, shown)
            if cut and again and attempt == 1:
                self.loaded(
                    seconds
                )  # The page that won: let it arrive, and let it finish what it starts.
                self.finish(seconds)
                note["opened_again_after"] = (
                    "the page was leaving for another address at the same moment, which cut the first try off"
                )
                continue
            self.loaded(2.0)  # An address that fails leaves an error page behind.
            if cut:
                raise BrowserError(
                    f"{url} could not be opened: the page left for {self.wish or 'another address'} at the same moment ({error})"
                )
            if error == "net::ERR_ABORTED":
                raise BrowserError(
                    f"{url} did not open as a page ({error}): the address is a download, or its answer holds no page"
                )
            raise BrowserError(f"{url} could not be opened: {error}")
        loader = answer.get("loaderId")
        if loader:  # Without one only the part after # changed: the same document stays.
            deadline = time.monotonic() + seconds
            while loader not in self.documents or self.navigating():
                if time.monotonic() > deadline:
                    self.loading, self.asked = False, 0.0
                    if loader not in self.documents:
                        raise BrowserError(
                            f"{url} was answered by its server but did not appear in the tab within {seconds:g} s"
                        )
                    note["still_loading"] = (
                        True  # The document is there; something on it never finishes. Work with it.
                    )
                    break
                self.browser.pump(0.01)
            self.fresh = True
        return note

    def evaluate(self, expression: str) -> Any:
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        if "exceptionDetails" in result:
            detail = result["exceptionDetails"]
            text = detail.get("exception", {}).get("description") or detail.get("text")
            raise BrowserError(f"page script failed: {text}")
        return result["result"].get("value")

    def ask(self, function: str, *args: Any) -> Any:
        expression = f"__pc.{function}({','.join(json.dumps(a, ensure_ascii=False) for a in args)})"
        deadline = time.monotonic() + 25
        while True:
            self.loaded()
            if self.fresh:
                self.ready()
            if function == "choose":
                self.acted = time.monotonic()
            try:
                value = self.evaluate(expression)
            except BrowserError as error:
                text = str(error)
                if "__pc" in text:  # A page that was open before this session started.
                    try:
                        self.evaluate(PAGE_JS)
                    except BrowserError:
                        pass
                elif (
                    not self.navigating()
                    and "context" not in text.lower()
                    and "navigat" not in text.lower()
                ):
                    raise
                if time.monotonic() > deadline:
                    raise
                self.browser.pump(0.02)
                continue
            self.browser.pump()
            if function in self.ONCE or not self.navigating():
                return value  # A question is asked again if the page was on its way out. An action is never done twice.

    def element(self, ref: str) -> str:
        """The browser's own handle of an element that the page script knows by its ref."""
        result = self.call("Runtime.evaluate", expression=f"__pc.element({json.dumps(ref)})")
        handle = result.get("result", {}).get("objectId")
        if not handle:
            raise BrowserError("that element is gone")
        return handle

    def set_files(self, ref: str, paths: list[str]) -> None:
        self.acted = time.monotonic()
        self.call("DOM.setFileInputFiles", files=paths, objectId=self.element(ref))

    def show_cursor(self, x: float, y: float) -> None:
        if not self.browser.headless:
            self.call("Runtime.evaluate", expression=f"window.__pc && __pc.cursor({x}, {y})")

    def reach(self, x: float, y: float) -> None:
        """Bring the mouse there. A frame of another site is drawn by a process of its own. For a moment after the page
        moved or covered it, the browser still sends the mouse to the frame that was there. So on a page with such a
        frame, the mouse is moved until the page itself has felt it, for at most 2 seconds. Only then it is pressed."""
        before = self.felt()
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        deadline = time.monotonic() + 2.0
        while before["sealed"] and time.monotonic() < deadline:
            for _ in range(4):
                if self.felt()["sum"] != before["sum"]:
                    return
                self.browser.pump(0.005)
            # The page is not told of a move that ends where the last one did.
            self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x + 1, y=y)
            self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)

    def felt(self) -> dict[str, Any]:
        try:
            return self.evaluate("__pc.felt()")
        except BrowserError:  # The page is on its way out, or was open before this session started.
            return {"sum": -1, "sealed": False}

    def click(self, x: float, y: float, count: int = 1) -> None:
        self.show_cursor(x, y)
        self.reach(x, y)
        self.acted = time.monotonic()
        for n in range(1, count + 1):
            self.call(
                "Input.dispatchMouseEvent",
                type="mousePressed",
                x=x,
                y=y,
                button="left",
                clickCount=n,
            )
            self.call(
                "Input.dispatchMouseEvent",
                type="mouseReleased",
                x=x,
                y=y,
                button="left",
                clickCount=n,
            )
        self.pressed = time.monotonic()
        self.browser.pump()

    def move(self, x: float, y: float) -> None:
        self.show_cursor(x, y)
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)

    def insert(self, text: str) -> None:
        self.acted = time.monotonic()
        self.call("Input.insertText", text=text)

    def key(self, combo: str) -> None:
        *held, last = [part.strip() for part in combo.split("+")]
        modifiers = 0
        for name in held:
            if name.lower() not in MODIFIERS:
                raise BrowserError(f"unknown modifier {name!r} in {combo!r}")
            modifiers |= MODIFIERS[name.lower()]
        if last.lower() in KEYS:
            key, code, number, text = KEYS[last.lower()]
        elif len(last) == 1:
            key, code, number, text = (
                last,
                f"Key{last.upper()}" if last.isalpha() else "",
                ord(last.upper()),
                last,
            )
        else:
            raise BrowserError(f"unknown key {last!r}")
        common = {"key": key, "code": code, "windowsVirtualKeyCode": number, "modifiers": modifiers}
        typed = {"text": text} if text and not modifiers & ~8 else {}
        self.acted = time.monotonic()
        self.call(
            "Input.dispatchKeyEvent", type="keyDown" if typed else "rawKeyDown", **common, **typed
        )
        self.call("Input.dispatchKeyEvent", type="keyUp", **common)
        self.pressed = time.monotonic()
        self.browser.pump()


class WebSurface:
    """The agent's own browser window. It works in the tab that its last step opened."""

    def __init__(
        self, profile: Path | None = None, headless: bool = False, local_only: bool = False
    ):
        self.browser = Browser(profile or default_profile(), headless, local_only=local_only)
        self._tabs: list[Page] = []
        self.browser.call("Target.setDiscoverTargets", discover=True)
        if self.browser.process:  # Use the empty tab that the browser starts with.
            tabs = [t for t in self.browser.opened if t["type"] == "page"]
            if tabs:
                self._tabs.append(self.browser.page(target=tabs[0]["targetId"]))
        self.browser.opened.clear()

    @property
    def tab(self) -> Page:
        """The newest tab that is still open, among those that this window's own steps opened."""
        self.browser.pump()
        while self.browser.opened:
            info = self.browser.opened.pop(0)
            ours = info.get("openerId") in {tab.target for tab in self._tabs}
            if info["type"] == "page" and ours and info["targetId"] not in self.browser.closed:
                page = self.browser.page(target=info["targetId"])
                page.catch_up()
                self._tabs.append(page)
        self._tabs = [tab for tab in self._tabs if tab.target not in self.browser.closed]
        if not self._tabs:
            self._tabs.append(self.browser.page())
        return self._tabs[-1]

    @property
    def gone(self) -> bool:
        return self.browser.gone

    @property
    def address(self) -> str:
        return self.tab.url

    @property
    def native(self) -> list[str]:
        return [message for tab in self._tabs for message in tab.native]

    @native.setter
    def native(self, messages: list[str]) -> None:
        for tab in self._tabs:
            tab.native = []
        self.tab.native = messages

    def ask(self, question: str, *args: Any) -> Any:
        try:
            return self.tab.ask(question, *args)
        except TabClosed:
            if question in Page.ONCE:  # It was meant for the tab that closed, not for this one.
                raise
            return self.tab.ask(question, *args)

    def click(self, x: float, y: float, count: int = 1) -> None:
        self.tab.click(x, y, count)

    def move(self, x: float, y: float) -> None:
        self.tab.move(x, y)

    def insert(self, text: str) -> None:
        self.tab.insert(text)

    def key(self, combo: str) -> None:
        self.tab.key(combo)

    def set_files(self, ref: str, paths: list[str]) -> None:
        self.tab.set_files(ref, paths)

    def address_of(self, address: str) -> str:
        try:
            return web_address(address)
        except ActionError:
            raise BrowserError("the address must start with http:// or https://") from None

    def goto(
        self,
        address: str,
        seconds: float | None = None,
        again: bool = True,
        old_page: float | None = None,
    ) -> dict[str, Any]:
        address = self.address_of(address)
        try:
            return self.tab.goto(address, seconds, again, old_page)
        except TabClosed:
            if not again:
                raise
            return self.tab.goto(address, seconds, again, old_page)

    def ready(self, quiet: float = 0.12, longest: float = 3.0) -> None:
        self.tab.ready(quiet, longest)

    def waiting_for_server(self) -> bool:
        return self.tab.waiting_for_server()

    def just_answered(self, within: float) -> bool:
        return self.tab.just_answered(within)

    def close(self) -> None:
        if not self.browser.process:  # Another program shares this browser: close only our tabs.
            for tab in self._tabs:
                with contextlib.suppress(SurfaceError):
                    self.browser.call("Target.closeTarget", targetId=tab.target, _wait=2.0)
        self.browser.close()
