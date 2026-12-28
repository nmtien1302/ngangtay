"""Mở trang, chạy lệnh, và hỏi người dùng qua cổng quyền của ngangtay. Không có đường nào bỏ qua câu hỏi."""

import os
import pathlib
import re
import sys
import time

from ngangtay.adapters.web import WebSurface
from ngangtay.execution.program import Engine
from ngangtay.planning.program_server import ANSWER_WITHIN, box_text
from ngangtay.safety.box import FAILED, LATE, NO, UNREAD, YES, Box

NHA = pathlib.Path(os.environ.get("KHUON_HOME") or pathlib.Path.home() / ".ngangtay" / "khuon")


KHONG_CO_AI = "khong_co_ai"
"""Không có cửa sổ lệnh nào để người dùng gõ câu trả lời."""
VI_SAO = {
    NO: "nguoi_dung_khong_cho_phep",
    LATE: "het_gio_cho",
    UNREAD: "bam_qua_nhanh",
    FAILED: "khong_hien_duoc_hop",
    KHONG_CO_AI: "khong_co_nguoi_tra_loi",
}


def hoi(chu):
    """Hỏi người dùng. Chỉ YES là đồng ý; mọi câu trả lời khác là một lý do dừng trong VI_SAO.
    Windows: hộp Yes/No của ngangtay. Hệ khác: hỏi ở cửa sổ lệnh."""
    if sys.platform == "win32":
        hop = Box(chu, ANSWER_WITHIN)
        try:
            return hop.answer()
        finally:
            hop.close()
    if not sys.stdin or not sys.stdin.isatty():
        return KHONG_CO_AI
    return YES if doi_go(f"\n{chu}\nGõ yes để cho phép: ").lower() == "yes" else NO


def doi_go(chu):
    """Chờ người gõ một dòng. Không có ai gõ thì trả chuỗi rỗng. Trên Windows, NUL cũng tự nhận là isatty, nên phải bắt EOFError."""
    if not sys.stdin or not sys.stdin.isatty():
        return ""
    try:
        return input(chu).strip()
    except EOFError:
        print()
        return ""


def mo(url, an=False, ho_so=None):
    """Mở trang do chính người dùng chỉ định (trong lệnh hoặc trong khuôn). Trả Engine đã sẵn sàng."""
    man = WebSurface(pathlib.Path(ho_so) if ho_so else NHA / "trinh-duyet", headless=an)
    try:
        may = Engine(man)
        toi(may, url)
    except BaseException:
        man.close()
        raise
    return may


def toi(may, url):
    may.page.goto(url, 30)
    may.settle()


def lam(may, lenh, hoi=hoi):
    """Chạy lệnh; mỗi lần cổng quyền dừng lại thì hỏi người, đồng ý mới chạy tiếp phần còn lại.
    Trả kết quả của ngangtay, thêm `giay_cho_nguoi`, `so_cau_hoi`, `giay_may`."""
    buoc, cho, so, dau, truoc = list(lenh["steps"]), 0.0, 0, time.perf_counter(), 0
    while True:
        kq = may.run({"steps": buoc, "view": False})
        hoi_gi = may.asked
        if kq["ok"] or kq.get("reason") != "needs_permission" or not hoi_gi:
            break
        i = int(re.match(r"\d+", str(kq["stopped_at"]))[0]) - 1
        a = time.perf_counter()
        tra_loi = NO
        if so < 60:
            tra_loi = hoi(box_text(hoi_gi, may.page.address, kq.get("also_covered", ())))
        cho += time.perf_counter() - a
        so += 1
        if tra_loi != YES or may.asked is not hoi_gi:
            kq["reason"] = VI_SAO.get(tra_loi, VI_SAO[NO])
            kq.pop("why", None)  # Lời đó viết cho AI, không phải cho người dùng.
            break
        may.asked = None
        may.grant(hoi_gi)
        truoc += i
        buoc = buoc[i:]
    if not kq["ok"] and kq.get("stopped_at"):
        kq["buoc_dung"] = truoc + int(re.match(r"\d+", str(kq["stopped_at"]))[0])
    return {
        **kq,
        "giay_cho_nguoi": round(cho, 3),
        "so_cau_hoi": so,
        "giay_may": round(time.perf_counter() - dau - cho, 3),
    }
