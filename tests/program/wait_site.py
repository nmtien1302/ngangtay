"""A very small web site on this computer for the page-load checks: pages that take time, redirect, hang or are not pages.

It writes down every request, so a check can see what really reached the server and in which order.
"""

import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

PAGE = '<!doctype html><meta charset="utf-8"><title>{title}</title><h1>{title}</h1>{body}'


def start_page(kind: str, go: str, late: str = "40") -> str:
    """A page with one control named Continue that leaves the page in the given way."""
    if kind == "post":
        return f'<form method="post" action="{go}"><input type="hidden" name="a" value="1"><button>Continue</button></form>'
    if kind == "get":
        return '<form method="get" action="/submit"><input type="hidden" name="via" value="get"><button>Continue</button></form>'
    if kind == "link":
        return f'<a href="{go}">Continue</a>'
    if (
        kind == "timer"
    ):  # The page leaves a moment after the press, as a script that tidies up first would.
        return f"<button id=\"b\">Continue</button><script>b.onclick = () => setTimeout(() => {{ location.href = '{go}'; }}, {int(late)});</script>"
    if kind == "fetch":  # The page asks its server first and leaves when the answer is in.
        return ("<button id=\"b\">Continue</button><script>b.onclick = () => fetch('/api?delay=60', {method: 'POST'})"
                f".then(() => {{ location.href = '{go}'; }});</script>")  # fmt: skip
    return "<button>Continue</button>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D102
        pass

    def do_GET(self):  # noqa: N802
        self.answer("GET")

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.answer("POST")

    def left(self) -> bool:
        """Has the browser hung up already? Writing alone doesn't tell on every system: macOS takes the bytes first."""
        try:
            return bool(
                select.select([self.connection], [], [], 0)[0]
            ) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def send(
        self,
        body: str = "",
        status: int = 200,
        headers: dict | None = None,
        kind: str = "text/html; charset=utf-8",
    ) -> bool:
        data = body.encode("utf-8")
        if self.left():
            return False
        try:
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            if status != 204:
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Access-Control-Allow-Origin", "*"
            )  # site/wait.html is opened as a file and asks this server
            self.end_headers()
            if status != 204:
                self.wfile.write(data)
            return True
        except OSError:
            return False

    def answer(self, method: str) -> None:
        site: Site = self.server  # type: ignore[assignment]
        url = urlsplit(self.path)
        q = dict(parse_qsl(url.query))
        path = url.path
        site.note(method, path, "in", self.path)
        wait = float(q.get("delay", q.get("ms", 0))) / 1000
        if wait:
            site.closing.wait(wait)
        ok = True
        if path == "/start":
            go = f"/submit?delay={q.get('server', 0)}"
            ok = self.send(
                PAGE.format(
                    title="Start", body=start_page(q.get("kind", "post"), go, q.get("late", "40"))
                )
            )
        elif path == "/submit":
            ok = self.send(PAGE.format(title="Saved", body='<p id="q">' + url.query + "</p>"))
        elif path == "/api":
            ok = self.send('{"ok": true}', kind="application/json")
        elif path == "/target":
            ok = self.send(PAGE.format(title="Target", body='<p id="q">' + url.query + "</p>"))
        elif path == "/redir":
            ok = self.send(status=302, headers={"Location": "/target?from=redir&extra=1"})
        elif path == "/redir2":
            ok = self.send(status=302, headers={"Location": "/redir"})
        elif (
            path == "/xredir"
        ):  # To the same server under its other name: for the browser that is another site.
            ok = self.send(
                status=302,
                headers={"Location": f"http://localhost:{site.server_address[1]}/target?from=x"},
            )
        elif path == "/xjsredir":
            ok = self.send(
                PAGE.format(
                    title="Moving",
                    body=f"<script>location.replace('http://localhost:{site.server_address[1]}/target?via=xjs');</script>",
                )
            )
        elif path == "/jsredir":
            ok = self.send(
                PAGE.format(
                    title="Moving", body="<script>location.replace('/target?via=js');</script>"
                )
            )
        elif path == "/meta":
            ok = self.send(
                '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/target?via=meta"><title>Moving</title>'
            )
        elif path == "/download":
            ok = self.send(
                "data",
                headers={"Content-Disposition": 'attachment; filename="x.bin"'},
                kind="application/octet-stream",
            )
        elif path == "/nocontent":
            ok = self.send(status=204)
        elif path == "/slowpage":
            ok = self.send(PAGE.format(title="Slow", body=""))
        elif (
            path == "/hangimg"
        ):  # The page is there, but one picture never arrives: its load never ends.
            ok = self.send(PAGE.format(title="Hang", body='<img src="/never" alt="">'))
        elif path == "/never":
            site.closing.wait(30)
            ok = self.send("", kind="image/png")
        elif path == "/delete":
            ok = self.send(PAGE.format(title="Deleted", body='<p id="q">' + url.query + "</p>"))
        else:
            ok = self.send("", status=404)
        site.note(method, path, "out" if ok else "broken", self.path)


class Site(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.hits: list[tuple[str, str, str, str, float]] = []
        self.lock = threading.Lock()
        self.closing = threading.Event()
        self.base = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def note(self, method: str, path: str, what: str, full: str) -> None:
        with self.lock:
            self.hits.append((method, path, what, full, time.monotonic()))

    def seen(self, path: str, what: str = "in") -> int:
        with self.lock:
            return sum(1 for h in self.hits if h[1] == path and h[2] == what)

    def order(self) -> list[str]:
        """What happened at the server, in order, without the favicon."""
        with self.lock:
            return [f"{h[0]} {h[1]} {h[2]}" for h in self.hits if h[1] != "/favicon.ico"]

    def forget(self) -> None:
        with self.lock:
            self.hits.clear()

    def close(self) -> None:
        self.closing.set()
        self.shutdown()
        self.server_close()
