"""khuon tao <tên> <địa chỉ> ... | khuon xem [tên] | khuon chay <tên> "yêu cầu" | khuon thu"""

import time

BAT_DAU = (
    time.perf_counter()
)  # trước các import nặng, để tổng thời gian gồm cả lúc nạp chương trình

import argparse  # noqa: E402
import json  # noqa: E402
import pathlib  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402

from .ghep import KhongChac, doc_man, ghep, ghep_o  # noqa: E402

MA = {
    "nguoi_dung_khong_cho_phep": "bạn chưa cho phép, nên dừng lại.",
    "het_gio_cho": "hộp hỏi quyền đã hết giờ chờ mà chưa có ai trả lời, nên dừng lại. Chạy lại lệnh khi bạn ở trước máy.",
    "bam_qua_nhanh": "nút Yes được bấm quá nhanh hoặc không phải bằng chuột, nên không được tính. Chạy lại lệnh và bấm bằng chuột.",
    "khong_hien_duoc_hop": "không hiện được hộp hỏi quyền, nên chưa hỏi được bạn và dừng lại.",
    "khong_co_nguoi_tra_loi": "không có cửa sổ lệnh để bạn trả lời, nên dừng lại. Chạy lệnh trong một cửa sổ lệnh.",
    "effect_unknown": "đã bấm nhưng chưa thấy dấu hiệu thành công. Đừng bấm lại, hãy nhìn trang trước.",
    "expect_failed": "đã bấm nhưng chưa thấy dấu hiệu thành công. Đừng bấm lại, hãy nhìn trang trước.",
}


def cac_kho(a):
    """Nơi tìm khuôn, theo thứ tự: --kho, thư mục riêng của người dùng, các mẫu đi kèm gói."""
    from .chay import NHA

    return [*([pathlib.Path(a.kho)] if a.kho else []), NHA, pathlib.Path(__file__).parent / "mau"]


def doc(a):
    if not re.fullmatch(r"[\w-]+", a.ten):
        raise SystemExit("Tên khuôn chỉ gồm chữ, số, gạch ngang.")
    for kho in cac_kho(a):
        p = kho / f"{a.ten}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise SystemExit(
        f"Chưa có khuôn {a.ten}. Tạo bằng: khuon tao {a.ten} <địa chỉ> --nut <tên nút> --gia-tri"
    )


def tao(a):
    from .chay import mo

    if not re.fullmatch(r"[\w-]+", a.ten):
        raise SystemExit("Tên khuôn chỉ gồm chữ, số, gạch ngang.")
    p = cac_kho(a)[0] / f"{a.ten}.json"
    if p.exists():
        raise SystemExit(f"Đã có {p}. Xóa hoặc đặt tên khác.")
    may = mo(a.dia_chi, a.an)
    try:
        m = doc_man(may.see(everything=True))
    finally:
        may.page.close()
    if a.nut not in m["nut"]:
        raise SystemExit(
            f"Trang không có nút {a.nut!r}. Các nút: {', '.join(m['nut']) or 'không có'}"
        )
    luat = {"page_has": a.hien} if a.hien else {"page_lacks": a.mat} if a.mat else {"gia_tri": True}
    o = {n: k for n, (k, _) in m["o"].items() if k and n}
    bo = [n for n, (k, _) in m["o"].items() if not k]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(
            {
                "dia_chi": a.dia_chi,
                "o": o,
                "goi": {},
                "nut": {a.nut: [luat]},
                "cau_bao": [a.hien] if a.hien else [],
                "cho": 15,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(
        f"Đã ghi {p}\nÔ: {', '.join(o)}"
        + (f'\nChưa đọc được loại của: {", ".join(bo)}. Thêm tay vào mục "o".' if bo else "")
    )


def xem(a):
    if a.ten:
        k = doc(a)
        print(
            k["dia_chi"],
            *(f"  {n}: {v}" for n, v in k["o"].items()),
            "  nút: " + ", ".join(k["nut"]),
            sep="\n",
        )
    else:
        print(*sorted({p.stem for kho in cac_kho(a) for p in kho.glob("*.json")}), sep="\n")


def chay(a, khuon=None, hoi=None):
    from .chay import VI_SAO, doi_go, lam, mo
    from .chay import hoi as hoi_that

    khuon = khuon or doc(a)
    if bool(a.yeu_cau) == bool(a.o):
        raise SystemExit('Cần một trong hai: câu yêu cầu, hoặc --o "nhãn=giá trị".')
    t0 = time.perf_counter()
    may = mo(khuon["dia_chi"], a.an)
    try:
        t1 = time.perf_counter()
        man = may.see(everything=True)
        try:
            if a.o:
                thieu = [x for x in a.o if "=" not in x]
                if thieu:
                    raise KhongChac(f'viết --o "nhãn=giá trị", sai ở: {thieu[0]}')
                lenh = ghep_o(khuon, dict(x.split("=", 1) for x in a.o), a.nut, man)
            else:
                lenh = ghep(khuon, a.yeu_cau, man)
        except KhongChac as loi:
            print(f"Không chạy: {loi}.\nChưa điền và chưa bấm gì.")
            return 2
        t2 = time.perf_counter()
        if a.xem_truoc:
            print(json.dumps(lenh, ensure_ascii=False, indent=1))
            return 0
        kq = lam(may, lenh, hoi or hoi_that)
        tong = time.perf_counter() - BAT_DAU
        giay = {
            "nap": t0 - BAT_DAU,
            "mo_trinh_duyet_va_trang": t1 - t0,
            "soan": t2 - t1,
            "dien_bam": kq["giay_may"],
            "cho_nguoi": kq["giay_cho_nguoi"],
            "tong_khong_tinh_cho_nguoi": tong - kq["giay_cho_nguoi"],
        }
        if a.ghi:  # chỉ ghi thời gian và kết quả, không ghi giá trị đã điền
            with open(a.ghi, "a", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "luc": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "khuon": a.ten or a.viec,
                            "ok": kq["ok"],
                            "ly_do": kq.get("reason"),
                            "cau_hoi": kq["so_cau_hoi"],
                            "giay": {k: round(v, 3) for k, v in giay.items()},
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        print(
            f"{'XONG' if kq['ok'] else 'DỪNG'}. Soạn lệnh {t2 - t1:.3f} s, điền và bấm {kq['giay_may']:.3f} s, chờ bạn trả lời {kq['giay_cho_nguoi']:.1f} s "
            f"({kq['so_cau_hoi']} câu hỏi), mở trình duyệt và trang {t1 - t0:.1f} s. "
            f"Tổng {giay['tong_khong_tinh_cho_nguoi']:.2f} s, không tính chờ bạn. Số lần gọi AI: 0."
        )
        if not kq["ok"]:
            print(
                f"Dừng ở bước {kq.get('buoc_dung')}: {MA.get(kq.get('reason'), kq.get('reason'))}"
            )
            them = {k: v for k, v in kq.items() if k in ("why", "but", "control", "expected")}
            if kq.get("reason") in VI_SAO.values():
                print(f"Nút hoặc ô đang chờ bạn cho phép chưa được bấm: {them.get('control')}")
            elif them:
                print(json.dumps(them, ensure_ascii=False))
        if not a.an:
            doi_go("Nhấn Enter để đóng cửa sổ trình duyệt. ")
        return 0 if kq["ok"] else 1
    finally:
        may.page.close()


def main(argv=None):
    for luong in (sys.stdout, sys.stderr):
        luong.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        prog="khuon", description="Khuôn chạy lại: điền biểu mẫu web lặp lại, không cần AI."
    )
    p.add_argument(
        "--kho", help="thư mục chứa khuôn (mặc định: ~/.ngangtay/khuon, rồi các mẫu đi kèm)"
    )
    con = p.add_subparsers(dest="viec", required=True)
    x = con.add_parser("tao", help="đọc một trang và ghi khuôn, không cần AI")
    (
        x.add_argument("ten"),
        x.add_argument("dia_chi"),
        x.add_argument("--nut", required=True, help="nút được phép bấm"),
    )
    dau = x.add_mutually_exclusive_group(required=True)
    dau.add_argument("--hien", help="câu sẽ hiện khi thành công")
    dau.add_argument("--mat", help="câu sẽ biến mất khi thành công")
    dau.add_argument(
        "--gia-tri", action="store_true", help="thành công thì trang hiện lại giá trị vừa điền"
    )
    x = con.add_parser("xem", help="xem khuôn")
    x.add_argument("ten", nargs="?")
    x = con.add_parser("chay", help="chạy một khuôn")
    (
        x.add_argument("ten"),
        x.add_argument(
            "yeu_cau", nargs="?", help="thử nghiệm: câu yêu cầu, giá trị nên đặt trong nháy đơn"
        ),
    )
    x.add_argument(
        "--o", action="append", metavar="NHÃN=GIÁ TRỊ", help="điền thẳng, không phải hiểu câu chữ"
    )
    x.add_argument("--nut", help="nút cần bấm khi dùng --o; bỏ trống là chỉ điền")
    x.add_argument("--xem-truoc", action="store_true", help="in chuỗi lệnh, không chạy")
    con.add_parser("thu", help="thử trên trang giả ở máy này, không gửi gì ra ngoài")
    for ten in ("chay", "thu"):
        con.choices[ten].add_argument(
            "--ghi", metavar="TỆP", help="ghi thêm thời gian của lượt này vào tệp .jsonl"
        )
    for c in con.choices.values():
        c.add_argument("--an", action="store_true", help="không hiện cửa sổ trình duyệt")
    a = p.parse_args(argv)
    if a.viec == "thu":
        from .trang_thu import KHUON, may_chu

        with may_chu() as goc:
            a.ten = None
            a.yeu_cau, a.o, a.nut, a.xem_truoc = (
                "Điền Customer name là 'Nguyen Van Thu'; Telephone là '0900000000'. Rồi bấm Submit order.",
                None,
                None,
                False,
            )
            return chay(a, {**KHUON, "dia_chi": goc + "/forms/post"})
    return {"tao": tao, "xem": xem, "chay": chay}[a.viec](a)


if __name__ == "__main__":
    sys.exit(main())
