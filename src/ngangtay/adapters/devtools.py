"""Starts a browser and talks to it over the Chrome DevTools Protocol."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from ..core import ActionError, home_folder

START_SECONDS = 20
CALL_SECONDS = 15

FLAGS = [
    "--remote-debugging-port=0",  # The browser picks a free port, open to this computer only.
    "--no-first-run",
    "--no-default-browser-check",
    # Keep drawing the page while the person's own windows cover it.
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-features=CalculateNativeWinOcclusion",
]


def default_profile() -> Path:
    return home_folder() / "browser"


def web_address(text: str) -> str:
    """Accept "example.com" and full web addresses, and nothing that opens files or runs code."""
    address = text.strip()
    if "://" not in address and not address.lower().startswith(("javascript:", "data:", "about:")):
        address = f"https://{address}"
    try:
        parts = urlsplit(address)
        known = parts.scheme.lower() in ("http", "https") and parts.hostname
    except ValueError:
        known = False
    # A browser reads "a.com\\@b.com" and "a%2ecom" in its own way: another origin than the one asked about.
    # Brackets belong around the host only. Python 3.11.9 also lets them pass before an "@", where newer ones refuse.
    if known and re.search(r"[\[\]]", parts.netloc):
        known = re.fullmatch(r"(?:[^@\[\]]*@)?\[[0-9A-Fa-f:.]+\](?::\d*)?", parts.netloc)
    if not known or re.search(r"[\\\x00-\x1f]", address) or re.search(r"[%\s]", parts.netloc):
        raise ActionError("'open' needs a web address that starts with http:// or https://")
    return address


class DevToolsError(Exception):
    """The browser refused a command or is gone."""


class Interrupted(Exception):
    """The page opened a dialog, so the running command won't be answered until that closes."""


def find_browser() -> str:
    """NGANGTAY_BROWSER, or an installed Chrome, Edge or Chromium."""
    if chosen := os.environ.get("NGANGTAY_BROWSER"):
        return chosen
    if sys.platform == "win32":
        folders = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        programs = ["Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"]
        places = [Path(f) / p for p in programs for f in folders if f]
    elif sys.platform == "darwin":
        places = [
            Path(f"/Applications/{name}.app/Contents/MacOS/{name}")
            for name in ("Google Chrome", "Microsoft Edge", "Chromium")
        ]
    else:
        names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
        places = [Path(p) for p in map(shutil.which, names) if p]
    for place in places:
        if place.exists():
            return str(place)
    raise DevToolsError("No Chrome, Edge or Chromium was found. Set NGANGTAY_BROWSER to its path.")


def join(note: Path):
    """Connect to the running browser that wrote this note into its profile folder."""
    port, path = note.read_text().split()
    # Never through a proxy: this address is this computer.
    return connect(
        f"ws://127.0.0.1:{int(port)}{path}",
        proxy=None,
        compression=None,
        max_size=None,
        max_queue=None,
        ping_interval=None,
    ).__enter__()  # The way that works in every version. The owner closes it.


def open_browser(profile: Path, *flags: str):
    """Join the browser that already runs with this profile, or start one.

    Returns the connection, and the process if this call started it."""
    note = profile / "DevToolsActivePort"
    try:
        return join(note), None
    except (OSError, ValueError, WebSocketException):
        note.unlink(missing_ok=True)
    profile.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(
        [find_browser(), *FLAGS, *flags, f"--user-data-dir={profile}", "about:blank"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        try:
            return join(note), process
        except (OSError, ValueError, WebSocketException):
            time.sleep(0.05)
    process.kill()
    raise DevToolsError("The browser started but can't be controlled.")


class DevTools:
    """One connection. Commands and events are read on the calling thread, never at once."""

    def __init__(self, profile: Path, on_event: Callable[[dict[str, Any]], None]):
        self._on_event = on_event
        self._next = 0
        self._socket, self.process = open_browser(profile, "--window-size=1280,900")
        """`process` is set when this object started the browser, and None when it joined one."""

    def call(self, method: str, session: str | None = None, **params: Any) -> dict[str, Any]:
        self._next += 1
        mine = self._next
        message = {"id": mine, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        deadline = time.monotonic() + CALL_SECONDS
        try:
            self._socket.send(json.dumps(message))
            while True:
                answer = json.loads(self._socket.recv(max(deadline - time.monotonic(), 0)))
                if "method" in answer:
                    self._on_event(answer)
                elif answer.get("id") == mine:
                    break
        except TimeoutError:
            raise DevToolsError(f"The browser didn't answer {method}.") from None
        except WebSocketException:
            raise DevToolsError("The browser was closed.") from None
        if "error" in answer:
            raise DevToolsError(f"{method}: {answer['error'].get('message')}")
        return answer["result"]

    def listen(self, seconds: float = 0.0) -> None:
        """Handle the events that are waiting, and those that arrive within `seconds`."""
        deadline = time.monotonic() + seconds
        try:
            while True:
                message = json.loads(self._socket.recv(max(deadline - time.monotonic(), 0)))
                if "method" in message:  # Otherwise a late answer that nobody waits for.
                    self._on_event(message)
        except TimeoutError:
            pass
        except WebSocketException:
            raise DevToolsError("The browser was closed.") from None

    def close(self) -> None:
        self._socket.close()
        if self.process:
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
