"""Khuôn: hiểu yêu cầu, và từ chối khi không chắc. Phần chạy trong trình duyệt nằm ở scripts/smoke_test.py."""

import json
import pathlib

import pytest

import ngangtay.khuon
from ngangtay.khuon import chay
from ngangtay.khuon.__main__ import MA
from ngangtay.khuon.ghep import KhongChac, ghep, ghep_o

MAN = """page "Thêm khách" 1
heading "Thêm khách"
- div 1/4:
  [e1] textbox "Tên khách:" = ""
- div 2/4:
  [e2] textbox "Điện thoại" = "0911"
- div 3/4:
  [e3] combobox "Thành phố" = "Chọn" (options: Chọn | Huế | Đà Nẵng)
  [e4] checkbox "Khách VIP" (unchecked)
- div 4/4:
  [e5] button "Lưu"
  [e6] button "Xóa khách"
text "Chưa có khách"
"""
KHUON = {
    "o": {"Tên khách": "fill", "Điện thoại": "fill", "Thành phố": "select", "Khách VIP": "check"},
    "goi": {"sdt": "Điện thoại"},
    "nut": {"Lưu": [{"khi": "Chưa có khách", "page_lacks": "Chưa có khách"}]},
    "cau_bao": ["Đã lưu"],
}


def test_fields_become_steps():
    buoc = ghep_o(
        KHUON,
        {"tên khách": "Lê An", "sdt": "0900", "Thành phố": "hue", "Khách VIP": "có"},
        "Lưu",
        MAN,
    )["steps"]
    assert buoc[:4] == [
        {"fill": {"label": "Tên khách"}, "text": "Lê An"},
        {"fill": {"label": "Điện thoại"}, "text": "0900"},
        {"select": {"label": "Thành phố"}, "option": "Huế"},
        {"check": {"label": "Khách VIP"}},
    ]
    assert buoc[4]["click"]["name"] == "Lưu" and buoc[4]["then"] == {"page_lacks": "Chưa có khách"}


def test_without_a_button_nothing_is_pressed():
    assert ghep_o(KHUON, {"Tên khách": "Lê An"}, None, MAN) == {
        "steps": [{"fill": {"label": "Tên khách"}, "text": "Lê An"}]
    }


@pytest.mark.parametrize(
    ("o", "nut"),
    [
        ({"Địa chỉ": "1"}, "Lưu"),
        ({"Tên khách": ""}, "Lưu"),
        ({"Thành phố": "Hà Nội"}, "Lưu"),
        ({"Tên khách": "A"}, "Xóa khách"),
        ({"Tên khách": "A"}, "Gửi"),
        ({"Khách VIP": "0"}, "Lưu"),
        ({}, "Lưu"),
        ({"Điện thoại": "1", "sdt": "2"}, "Lưu"),
    ],
)
def test_unsure_fields_are_refused(o, nut):
    with pytest.raises(KhongChac):
        ghep_o(KHUON, o, nut, MAN)


def test_a_success_sign_that_is_already_true_is_refused():
    khuon = {**KHUON, "nut": {"Lưu": [{"page_has": "Thêm khách"}]}}
    with pytest.raises(KhongChac):
        ghep_o(khuon, {"Tên khách": "A"}, "Lưu", MAN)


def test_a_sentence():
    buoc = ghep(KHUON, "Điền tên khách là 'Lê An'; sdt 0900. Rồi bấm Lưu.", MAN)["steps"]
    assert [b.get("text") for b in buoc] == ["Lê An", "0900", None]


@pytest.mark.parametrize(
    "cau",
    [
        "Xóa khách tên khách là 'Lê An' rồi bấm Lưu",
        "Nếu chưa có thì điền tên khách là 'Lê An' rồi bấm Lưu",
        "Điền tên khách là 'Lê An'",
        "Tên khách là 'Lê An', à nhầm, tên khách là 'Lê Bình', rồi bấm Lưu",
        "Tên khách là 'Lê An', bấm Lưu rồi bấm Xóa khách",
    ],
)
def test_unsure_sentences_are_refused(cau):
    with pytest.raises(KhongChac):
        ghep(KHUON, cau, MAN)


MAU = sorted((pathlib.Path(ngangtay.khuon.__file__).parent / "mau").glob("*.json"))


@pytest.mark.parametrize("tep", MAU, ids=lambda t: t.stem)
def test_shipped_templates_make_a_program(tep):
    khuon = json.loads(tep.read_text(encoding="utf-8"))
    o = next(k for k, cach in khuon["o"].items() if cach == "fill")
    (nut,) = khuon["nut"]
    man = f'[e1] textbox "{o}" = ""\n[e2] button "{nut}"\n'
    dien, bam = ghep_o(khuon, {o: "abc"}, nut, man)["steps"]
    assert dien["text"] == "abc" and bam["click"]["name"] == nut and bam["then"]


class MayGia:
    """Một trang chỉ có một nút, cần quyền."""

    def __init__(self):
        self.asked, self.bam, self.page = (
            None,
            0,
            type("Trang", (), {"address": "https://example.com/"})(),
        )

    def run(self, lenh):
        if self.asked == "da cho":
            self.bam += 1
            return {"ok": True}
        self.asked = "nut Gui"
        return {
            "ok": False,
            "reason": "needs_permission",
            "stopped_at": "1",
            "why": "x",
            "control": "Gửi",
        }

    def grant(self, hoi_gi):
        self.asked = "da cho"


@pytest.mark.parametrize(
    ("tra_loi", "ly_do"),
    [
        ("yes", None),
        ("no", "nguoi_dung_khong_cho_phep"),
        ("late", "het_gio_cho"),
        ("unread", "bam_qua_nhanh"),
        ("failed", "khong_hien_duoc_hop"),
        ("khong_co_ai", "khong_co_nguoi_tra_loi"),
        ("lạ", "nguoi_dung_khong_cho_phep"),
        (None, "nguoi_dung_khong_cho_phep"),
        (True, "nguoi_dung_khong_cho_phep"),
    ],
)
def test_only_yes_presses_and_every_other_answer_says_why(monkeypatch, tra_loi, ly_do):
    monkeypatch.setattr(chay, "box_text", lambda *_: "hỏi")
    may = MayGia()
    kq = chay.lam(may, {"steps": [{"click": "Gửi"}]}, lambda _: tra_loi)
    assert (kq["ok"], kq.get("reason"), may.bam) == (ly_do is None, ly_do, int(ly_do is None))
    assert ly_do is None or (ly_do in MA and "why" not in kq)


def test_the_window_of_windows_tells_late_from_no(monkeypatch):
    class Hop:
        def __init__(self, chu, giay):
            pass

        def answer(self):
            return "late"

        def close(self):
            pass

    monkeypatch.setattr(chay, "Box", Hop)
    monkeypatch.setattr(chay.sys, "platform", "win32")
    assert chay.hoi("hỏi") == "late"
