"""A browser window of the agent's own, with a cursor of its own.

The person's mouse and keyboard are never used. The window can be behind other windows, and the
person can work in them at the same time. It keeps its own profile, so the person signs in to a
site there once.
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..core import ActionError, shared_files
from ..perception.screen import fit
from .devtools import DevTools, DevToolsError, Interrupted, default_profile, web_address

GLIDE_SECONDS = 0.07
LOAD_SECONDS = 5.0
REPLY_SECONDS = 2.0
"""How long to wait for data that a page asks its server for. Some requests never end."""
WHEEL_PIXELS = 100
WORLD = "ngangtay"
"""The scripts below run in their own world, where the page's scripts can't see them."""

CURSOR = """(x, y, seconds) => {
  let host = globalThis.cursorHost
  if (!host?.isConnected) {
    host = globalThis.cursorHost = document.createElement('div')
    host.style.cssText = 'all: initial; position: fixed; left: 0; top: 0; pointer-events: none;' +
      'z-index: 2147483647; visibility: hidden'
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    svg.setAttribute('width', 26); svg.setAttribute('height', 30)
    const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    arrow.setAttribute('d', 'M2 2 L2 23 L8 18 L12 27 L16 25 L12 16 L20 16 Z')
    arrow.setAttribute('fill', '#e8590c')
    arrow.setAttribute('stroke', '#fff'); arrow.setAttribute('stroke-width', 2)
    svg.append(arrow); host.attachShadow({ mode: 'closed' }).append(svg)
    ;(document.documentElement ?? document).append(host)
  }
  clearTimeout(globalThis.cursorTimer)
  host.style.transition = host.style.visibility === 'visible' ? `transform ${seconds}s` : ''
  host.style.transform = `translate(${x - 2}px, ${y - 2}px)`
  host.style.visibility = 'visible'
}"""

# The cursor must not count as a change on the page, so it is hidden while pictures are taken.
MEASURE = """() => {
  const host = globalThis.cursorHost
  if (host) {
    if (host.style.visibility === 'visible') globalThis.cursorShown = true
    host.style.visibility = 'hidden'
    clearTimeout(globalThis.cursorTimer)
    if (globalThis.cursorShown) globalThis.cursorTimer =
      setTimeout(() => { host.style.visibility = 'visible' }, 600)
  }
  return [innerWidth, innerHeight, devicePixelRatio]
}"""

# A real click on a list opens a window outside the page, which no picture of the page shows.
OPEN_LIST = """(x, y) => {
  let e = document.elementFromPoint(x, y)
  while (e?.shadowRoot?.elementFromPoint(x, y)) {
    const inner = e.shadowRoot.elementFromPoint(x, y)
    if (inner === e) break
    e = inner
  }
  const list = e?.closest?.('select')
  if (!list || list.disabled || list.multiple || list.size > 1) return null
  list.focus()
  return [...list.options].map(o => o.label.trim())
}"""

CHOOSE = """(text) => {
  let e = document.activeElement
  while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement
  if (e?.tagName !== 'SELECT' || e.multiple) return null
  const wanted = text.trim().toLowerCase(), all = [...e.options]
  const label = o => o.label.trim().toLowerCase()
  const exact = all.filter(o => label(o) === wanted)
  const found = exact.length ? exact : all.filter(o => label(o).startsWith(wanted))
  if (found.length !== 1) return all.map(o => o.label.trim())
  e.selectedIndex = all.indexOf(found[0])
  e.dispatchEvent(new Event('input', { bubbles: true }))
  e.dispatchEvent(new Event('change', { bubbles: true }))
  return true
}"""

_MODIFIERS = {
    "alt": (1, "Alt", 18),
    "ctrl": (2, "Control", 17),
    "super": (4, "Meta", 91),
    "shift": (8, "Shift", 16),
}
_ALIASES = {
    "control": "ctrl", "win": "super", "cmd": "super", "meta": "super", "return": "enter",
    "esc": "escape", "del": "delete", "pageup": "page_up", "pagedown": "page_down",
    "prior": "page_up", "next": "page_down",
}  # fmt: skip
_KEYS = {
    "enter": ("Enter", 13), "tab": ("Tab", 9), "escape": ("Escape", 27), "space": (" ", 32),
    "backspace": ("Backspace", 8), "delete": ("Delete", 46), "insert": ("Insert", 45),
    "up": ("ArrowUp", 38), "down": ("ArrowDown", 40), "left": ("ArrowLeft", 37),
    "right": ("ArrowRight", 39), "home": ("Home", 36), "end": ("End", 35),
    "page_up": ("PageUp", 33), "page_down": ("PageDown", 34),
}  # fmt: skip


class BrowserComputer:
    """Controls the newest tab of the agent's own browser."""

    opens_pages = True

    def __init__(self, profile: Path | None = None):
        self._tabs: dict[str, str | None] = {}
        """Tabs that belong to this object, oldest first, with their session once attached."""
        self._dialog: dict[str, Any] | None = None
        self._loading = False
        self._requests: dict[str, float] = {}
        """Data the page is waiting for, with the time each request was seen."""
        self._drag_data: dict[str, Any] | None = None
        self._world: int | None = None
        self._pointer = (0.0, 0.0)
        self._last: Image.Image | None = None
        self._browser = DevTools(profile or default_profile(), self._event)
        self._owns_all = self._browser.process is not None
        self._browser.call("Target.setDiscoverTargets", discover=True)
        self.size, self.scale, self._css = (1, 1), 1.0, (1.0, 1.0)
        self.screenshot()

    # Tabs and events. Handlers only take notes, because a command may be waiting for its answer.

    def _event(self, message: dict[str, Any]) -> None:
        method, params = message["method"], message.get("params", {})
        if method == "Target.targetCreated":
            info = params["targetInfo"]
            ours = self._owns_all or info.get("openerId") in self._tabs
            # DevTools windows and extension pages are not for the agent.
            if info["type"] == "page" and ours and not info["url"].startswith("devtools:"):
                self._tabs.setdefault(info["targetId"], None)
            return
        if method == "Target.targetDestroyed":
            self._tabs.pop(params["targetId"], None)
            return
        if message.get("sessionId") not in self._tabs.values():
            return
        if method == "Page.javascriptDialogOpening":
            self._dialog = {**params, "session": message["sessionId"]}
            raise Interrupted
        if method == "Page.fileChooserOpened":
            self._dialog = {**params, "type": "file", "session": message["sessionId"]}
        elif method == "Page.javascriptDialogClosed":
            self._dialog = None
        elif method == "Page.frameStartedNavigating" and params["frameId"] in self._tabs:
            if params.get("navigationType") not in ("sameDocument", "historySameDocument"):
                self._loading = True
        elif method in ("Page.domContentEventFired", "Page.navigatedWithinDocument"):
            self._loading = False
        elif method == "Network.requestWillBeSent":
            if params.get("type") in ("XHR", "Fetch", "Script", "Document"):
                self._requests[params["requestId"]] = time.monotonic()
        elif method in ("Network.loadingFinished", "Network.loadingFailed"):
            self._requests.pop(params["requestId"], None)
        elif method == "Input.dragIntercepted":
            self._drag_data = params["data"]

    def _call(self, method: str, **params: Any) -> dict[str, Any]:
        """Send a command to the current tab."""
        try:
            return self._browser.call(method, self._session(), **params)
        except DevToolsError as error:
            raise ActionError(str(error)) from None

    def _session(self) -> str:
        if not self._tabs:
            made = self._browser.call("Target.createTarget", url="about:blank")
            self._tabs.setdefault(made["targetId"], None)
        tab = next(reversed(self._tabs))
        if self._tabs[tab] is None:
            answer = self._browser.call("Target.attachToTarget", targetId=tab, flatten=True)
            session = self._tabs[tab] = answer["sessionId"]
            self._world = None
            self._requests.clear()
            self._browser.call("Page.enable", session)
            self._browser.call("Network.enable", session)
            # Pages behave as if their window was in front, so that fields keep their focus.
            self._browser.call("Emulation.setFocusEmulationEnabled", session, enabled=True)
            # Otherwise a window of the system opens, which no picture of the page shows.
            self._browser.call("Page.setInterceptFileChooserDialog", session, enabled=True)
            # Otherwise a dragged item would hang on the person's own mouse.
            self._browser.call("Input.setInterceptDrags", session, enabled=True)
            # A minimized window stops drawing, and a picture of it would never arrive. Chrome keeps
            # drawing for a screencast. Its tiny frames are not used.
            self._browser.call(
                "Page.startScreencast", session, format="jpeg", quality=1, maxWidth=16, maxHeight=16
            )
        return self._tabs[tab]

    def _script(self, function: str, *args: Any) -> Any:
        for attempt in range(3):
            session = self._session()
            try:
                if self._world is None:
                    frame = next(reversed(self._tabs))  # A tab and its main frame share one id.
                    made = self._browser.call(
                        "Page.createIsolatedWorld", session, frameId=frame, worldName=WORLD
                    )
                    self._world = made["executionContextId"]
                answer = self._browser.call(
                    "Runtime.callFunctionOn",
                    session,
                    functionDeclaration=function,
                    executionContextId=self._world,
                    arguments=[{"value": a} for a in args],
                    returnByValue=True,
                )
            except DevToolsError as error:
                self._world = None  # The page moved on, and its world is gone.
                if attempt == 2:
                    raise ActionError(str(error)) from None
                time.sleep(0.05 * attempt)
                continue
            if "exceptionDetails" in answer:
                raise ActionError("The page didn't allow this action.")
            return answer["result"].get("value")

    # Screen

    def screenshot(self) -> Image.Image:
        try:
            self._browser.listen()
            if self._dialog:
                return self._dialog_picture()
            image = self._capture()
        except Interrupted:
            return self._dialog_picture()
        except DevToolsError as error:
            raise ActionError(str(error)) from None
        self.size = fit(*image.size)
        self.scale = self.size[0] / image.width
        if image.size != self.size:
            small = cv2.resize(np.asarray(image), self.size, interpolation=cv2.INTER_AREA)
            image = Image.fromarray(small)
        self._last = image
        return image

    def _capture(self, clip: dict[str, float] | None = None) -> Image.Image:
        width, height, _ = self._script(MEASURE)
        self._css = (width, height)
        extra = {"clip": clip} if clip else {}
        data = self._call(
            "Page.captureScreenshot", format="png", optimizeForSpeed=True, **extra
        )["data"]  # fmt: skip
        return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")

    def zoom(self, region: tuple[int, int, int, int]) -> Image.Image:
        if self._dialog:
            return self._dialog_picture().crop(region)
        (x0, y0), (x1, y1) = self._to_page(region[:2]), self._to_page(region[2:])
        enlarge = min(self.size[0] / (x1 - x0), self.size[1] / (y1 - y0), 4)
        scroll = self._call("Page.getLayoutMetrics")["cssVisualViewport"]
        return self._capture(
            {"x": x0 + scroll["pageX"], "y": y0 + scroll["pageY"], "width": x1 - x0,
             "height": y1 - y0, "scale": enlarge}
        )  # fmt: skip

    def _to_page(self, point) -> tuple[float, float]:
        return (
            point[0] * self._css[0] / self.size[0],
            point[1] * self._css[1] / self.size[1],
        )

    def _dialog_note(self) -> str:
        kind = self._dialog["type"]
        if kind == "file":
            folder = shared_files()
            files = sorted(folder.glob("*"), key=lambda f: -f.stat().st_mtime)
            names = ", ".join(f.name for f in files if f.is_file()) or "nothing yet"
            return (
                f"The page asks for a file. Use type with the name of a file in {folder}, or press "
                f"Escape. That folder has: {names}"
            )
        if kind == "alert":
            return f'The page says: "{self._dialog["message"]}". Press Return to close it.'
        if kind == "beforeunload":
            return "The page asks whether to leave it. Press Return to leave or Escape to stay."
        return (
            f'The page asks: "{self._dialog["message"]}". Press Return for OK or Escape for '
            "Cancel." + (" Use type first to give an answer." if kind == "prompt" else "")
        )

    def _dialog_picture(self) -> Image.Image:
        """Browser dialogs are not part of the page, so draw one."""
        base = self._last or Image.new("RGB", self.size, "white")
        image = Image.fromarray((np.asarray(base) * 0.5).astype(np.uint8))
        draw = ImageDraw.Draw(image)
        font = _font(18)
        lines, line = [], ""
        for word in self._dialog_note().split():
            if draw.textlength(f"{line} {word}", font) > 560:
                lines.append(line)
                line = ""
            line = f"{line} {word}".strip()
        lines = [*lines, line][:12]
        left = max((image.width - 600) // 2, 0)
        draw.rectangle((left, 40, left + 600, 80 + 26 * len(lines)), "white", "#e8590c", 3)
        for i, text in enumerate(lines):
            draw.text((left + 20, 58 + 26 * i), text, "black", font)
        return image

    # Actions

    def perform(self, name: str, args: dict[str, Any]) -> str | None:
        try:
            self._browser.listen()
            if self._dialog:
                return self._answer_dialog(name, args)
            note = self._perform(name, args)
            self._wait_for_page()
            return self._dialog_note() if self._dialog else note
        except Interrupted:
            return self._dialog_note()
        except DevToolsError as error:
            raise ActionError(str(error)) from None

    def _answer_dialog(self, name: str, args: dict[str, Any]) -> str | None:
        if self._dialog["type"] == "file":
            return self._give_file(name, args)
        if name == "type" and self._dialog["type"] == "prompt":
            self._dialog["answer"] = args["text"]
            return "The answer is ready. Press Return to send it."
        key = _ALIASES.get(args.get("text", "").lower(), args.get("text", "").lower())
        if name != "key" or key not in ("enter", "escape"):
            raise ActionError(self._dialog_note())
        dialog, self._dialog = self._dialog, None
        answer = {"promptText": dialog["answer"]} if "answer" in dialog else {}
        self._browser.call(
            "Page.handleJavaScriptDialog", dialog["session"], accept=key == "enter", **answer
        )
        self._wait_for_page()
        return None

    def _give_file(self, name: str, args: dict[str, Any]) -> None:
        if name == "key" and args["text"].lower() in ("escape", "esc"):
            self._dialog = None
            return
        wanted = args["text"].strip() if name == "type" else ""
        path = shared_files() / wanted
        # Only a plain name, so that a page can't talk the agent into sending another file.
        if not wanted or Path(wanted).name != wanted or path.is_symlink() or not path.is_file():
            raise ActionError(self._dialog_note())
        dialog, self._dialog = self._dialog, None
        self._browser.call(
            "DOM.setFileInputFiles",
            dialog["session"],
            files=[str(path.resolve())],
            backendNodeId=dialog["backendNodeId"],
        )
        self._wait_for_page()

    def _wait_for_page(self) -> None:
        """Wait for a new page, and for data that the action made the page ask for."""
        started = time.monotonic()
        self._browser.listen(0.03)
        while (waited := time.monotonic() - started) < LOAD_SECONDS:
            asked = waited < REPLY_SECONDS and any(t >= started for t in self._requests.values())
            if not self._loading and not asked:
                break
            self._browser.listen(0.03)
        self._loading = False

    def _perform(self, name: str, args: dict[str, Any]) -> str | None:
        hold = sum(_MODIFIERS[key][0] for key in args.get("hold", ()))
        if name == "wait":
            self._browser.listen(args["seconds"])
        elif name == "open":
            failed = self._call("Page.navigate", url=web_address(args["text"])).get("errorText")
            if failed:
                raise ActionError(f"The page didn't open: {failed}")
        elif name == "move":
            self._move(self._to_page(args["at"]))
        elif name == "scroll":
            self._move(self._to_page(args["at"]), hold)
            distance = args["amount"] * WHEEL_PIXELS
            dx, dy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}[
                args["direction"]
            ]
            self._mouse("mouseWheel", hold, deltaX=dx * distance, deltaY=dy * distance)
        elif name == "drag":
            self._drag(self._to_page(args["from"]), self._to_page(args["at"]), hold)
        elif name == "type":
            self._type(args["text"])
        elif name == "key":
            for _ in range(args["repeat"]):
                self._key(args["text"])
        else:
            return self._click(name, self._to_page(args["at"]), hold)
        return None

    def _mouse(self, kind: str, hold: int = 0, **more: Any) -> None:
        x, y = self._pointer
        self._call("Input.dispatchMouseEvent", type=kind, x=x, y=y, modifiers=hold, **more)

    def _move(self, point: tuple[float, float], hold: int = 0) -> None:
        self._pointer = point
        self._script(CURSOR, *point, GLIDE_SECONDS)
        time.sleep(GLIDE_SECONDS)
        self._mouse("mouseMoved", hold)

    def _click(self, name: str, point: tuple[float, float], hold: int) -> str | None:
        self._move(point, hold)
        if name == "left_click" and (options := self._script(OPEN_LIST, *point)) is not None:
            shown = ", ".join(options[:40]) + (", …" if len(options) > 40 else "")
            return f"This is a list. Use type with one of: {shown}"
        button = {"right_click": "right", "middle_click": "middle"}.get(name, "left")
        for count in range(1, {"double_click": 2, "triple_click": 3}.get(name, 1) + 1):
            self._mouse("mousePressed", hold, button=button, clickCount=count)
            self._mouse("mouseReleased", hold, button=button, clickCount=count)
        return None

    def _drag(self, start: tuple[float, float], end: tuple[float, float], hold: int) -> None:
        self._move(start, hold)
        self._drag_data = None
        self._mouse("mousePressed", hold, button="left", clickCount=1)
        try:
            for i in range(1, 11):
                self._pointer = tuple(a + (b - a) * i / 10 for a, b in zip(start, end, strict=True))
                self._mouse("mouseMoved", hold, button="left", buttons=1)
                self._browser.listen(0.012)
                if self._drag_data:
                    break
            self._pointer = end
            self._script(CURSOR, *end, GLIDE_SECONDS)
            if self._drag_data:
                for kind in ("dragEnter", "dragOver", "drop"):
                    self._call("Input.dispatchDragEvent", type=kind, x=end[0], y=end[1],
                               data=self._drag_data, modifiers=hold)  # fmt: skip
        finally:
            self._mouse("mouseReleased", hold, button="left", clickCount=1)

    def _type(self, text: str) -> None:
        options = self._script(CHOOSE, text)
        if options is True:
            return
        if options is not None:
            raise ActionError(f"The list has no single match. It has: {', '.join(options[:40])}")
        for i, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
            if i:
                self._key("enter")
            for j, part in enumerate(line.split("\t")):
                if j:
                    self._key("tab")
                if part:
                    self._call("Input.insertText", text=part)

    def _key(self, combo: str) -> None:
        names = [combo] if len(combo) == 1 else [n.strip().lower() for n in combo.split("+")]
        names = [_ALIASES.get(n, n) for n in names]
        *held, last = names
        if unknown := [n for n in held if n not in _MODIFIERS]:
            raise ActionError(f"unknown modifier keys: {unknown}")
        if self._browser_key(frozenset(held), last):
            return
        if last in _MODIFIERS:
            _, key, code = _MODIFIERS[last]
        elif last in _KEYS:
            key, code = _KEYS[last]
        elif last[0] == "f" and last[1:].isdigit() and 1 <= int(last[1:]) <= 12:
            key, code = last.upper(), 111 + int(last[1:])
        elif len(last) == 1:
            if not held:
                return self._call("Input.insertText", text=last)
            key, code = last, ord(last.upper()) if last.isalnum() and last.isascii() else 0
        else:
            raise ActionError(f"unknown key {last!r}")
        bits = sum(_MODIFIERS[n][0] for n in held)
        if "shift" in held and len(key) == 1:
            key = key.upper()
        text = {"Enter": "\r"}.get(key, key if len(key) == 1 else "")
        if set(held) - {"shift"}:
            text = ""
        event = {"key": key, "windowsVirtualKeyCode": code, "modifiers": bits}
        if key.isalnum() and key.isascii() and len(key) == 1:
            event["code"] = f"Digit{key}" if key.isdigit() else f"Key{key.upper()}"
        elif len(key) > 1:
            event["code"] = key
        down = {"type": "keyDown", "text": text} if text else {"type": "rawKeyDown"}
        self._call("Input.dispatchKeyEvent", **down, **event)
        self._call("Input.dispatchKeyEvent", type="keyUp", **event)

    def _browser_key(self, held: frozenset[str], last: str) -> bool:
        """Shortcuts that belong to the browser, which never reach the page."""
        if (held, last) in ((frozenset(), "f5"), (frozenset({"ctrl"}), "r")):
            self._call("Page.reload")
        elif held == {"alt"} and last in ("left", "right"):
            history = self._call("Page.getNavigationHistory")
            index = history["currentIndex"] + (1 if last == "right" else -1)
            if not 0 <= index < len(history["entries"]):
                raise ActionError("There is no page to go to.")
            entry = history["entries"][index]["id"]
            self._call("Page.navigateToHistoryEntry", entryId=entry)
        elif held == {"ctrl"} and last == "w":
            self._session()
            self._browser.call("Target.closeTarget", targetId=next(reversed(self._tabs)))
        elif held == {"ctrl"} and last in ("t", "l", "n"):
            raise ActionError("Use open with a web address instead.")
        else:
            return False
        return True

    def close(self) -> None:
        """Close the browser, or only the agent's own tabs if another program shares it."""
        try:
            if self._owns_all:
                self._browser.call("Browser.close")
            else:
                for tab in list(self._tabs):
                    self._browser.call("Target.closeTarget", targetId=tab)
        except (DevToolsError, Interrupted):
            pass
        self._browser.close()


def _font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "Arial Unicode.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)
