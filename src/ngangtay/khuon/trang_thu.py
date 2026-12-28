"""Biểu mẫu đặt pizza chạy tại máy này, cùng các ô với https://httpbin.org/forms/post. Gửi xong trang trả lại dữ liệu dạng JSON."""

import contextlib
import http.server
import json
import threading
import urllib.parse

KHUON = {
    "o": {
        "Customer name": "fill",
        "Telephone": "fill",
        "E-mail address": "fill",
        "Pizza Size": "radio",
        "Bacon": "check",
        "Extra Cheese": "check",
        "Onion": "check",
        "Mushroom": "check",
        "Delivery instructions": "fill",
    },
    "goi": {
        "ten khach": "Customer name",
        "sdt": "Telephone",
        "email": "E-mail address",
        "co banh": "Pizza Size",
        "loi nhan": "Delivery instructions",
    },
    "nut": {"Submit order": [{"gia_tri": True}]},
    "cau_bao": [],
    "cho": 30,
}
DA_NHAN = []  # mọi biểu mẫu máy chủ thử đã nhận, để bài kiểm thử đọc lại
_chon = "".join(
    f'<p><label><input type=radio name=size value="{x.lower()}"> {x}</label></p>'
    for x in ("Small", "Medium", "Large")
)
_them = "".join(
    f'<p><label><input type=checkbox name=topping value="{v}"> {x}</label></p>'
    for v, x in (
        ("bacon", "Bacon"),
        ("cheese", "Extra Cheese"),
        ("onion", "Onion"),
        ("mushroom", "Mushroom"),
    )
)
TRANG = f"""<!doctype html><html><meta charset=utf-8><body><form method=post action=/post>
<p><label>Customer name: <input name=custname></label></p><p><label>Telephone: <input type=tel name=custtel></label></p>
<p><label>E-mail address: <input type=email name=custemail></label></p><fieldset><legend>Pizza Size</legend>{_chon}</fieldset>
<fieldset><legend>Pizza Toppings</legend>{_them}</fieldset><p><label>Preferred delivery time: <input type=time name=delivery></label></p>
<p><label>Delivery instructions: <textarea name=comments></textarea></label></p><p><button>Submit order</button></p></form></body></html>"""


class _Tra(http.server.BaseHTTPRequestHandler):
    def _gui(self, chu, loai):
        b = chu.encode()
        self.send_response(200)
        self.send_header("Content-Type", loai)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._gui(TRANG, "text/html; charset=utf-8")

    def do_POST(self):
        d = urllib.parse.parse_qs(
            self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True
        )
        form = {k: v[0] if len(v) == 1 else v for k, v in d.items()}
        DA_NHAN.append(form)
        self._gui(json.dumps({"form": form}, ensure_ascii=False, indent=2), "application/json")

    def log_message(self, *a):
        pass


@contextlib.contextmanager
def may_chu():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Tra)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{s.server_port}"
    finally:
        s.shutdown()
