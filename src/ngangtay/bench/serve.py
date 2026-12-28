"""Serves one practice task to a browser on this computer and waits for its result."""

from __future__ import annotations

import json
import secrets
import shlex
import subprocess
import threading
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from .tasks import Task


@dataclass(frozen=True)
class Result:
    passed: bool
    seconds: float
    actions: int


class Session:
    """Only this computer can connect, and only with the secret path."""

    def __init__(self, task: Task):
        self.task = task
        self.spots: dict[str, list[float]] = {}
        self.width = 0.0
        self.result: Result | None = None
        self._ready = threading.Event()
        self._path = f"/{secrets.token_urlsafe(12)}/"
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}{self._path}"

    def open(self, browser: str | None = None, mark: str = "") -> subprocess.Popen | None:
        if browser:
            return subprocess.Popen([*shlex.split(browser), self.url + mark])
        webbrowser.open(self.url + mark)
        return None

    def wait(self, timeout: float | None = None) -> Result | None:
        self._ready.wait(timeout)
        return self.result

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _submit(self, data: dict) -> None:
        if self.result is None:  # Only the first save counts, for people and agents alike.
            passed = data["state"] == self.task.answer
            self.result = Result(passed, round(data["seconds"], 2), data["actions"])
            self._ready.set()

    def _handler(session):
        class Handler(BaseHTTPRequestHandler):
            def _send(self, body: bytes, kind: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == session._path:
                    page = resources.files(__package__).joinpath("page.html").read_bytes()
                    self._send(page, "text/html; charset=utf-8")
                elif self.path == session._path + "task":
                    task = session.task
                    data = {
                        "kind": task.kind,
                        "text": task.text,
                        "page": task.page,
                        "hard": task.hard,
                    }
                    self._send(json.dumps(data).encode(), "application/json")
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == session._path + "submit":
                    session._submit(data)
                elif self.path == session._path + "spots":
                    session.width, session.spots = data["width"], data["spots"]
                else:
                    return self.send_error(404)
                self._send(b"{}", "application/json")

            def log_message(self, *args) -> None:
                pass

        return Handler
