"""Ghép yêu cầu vào khuôn, ra chuỗi lệnh `run`. Chỉ dùng thư viện chuẩn, không gọi AI.
Nguyên tắc: còn chữ nào trong yêu cầu không giải thích được thì báo KhongChac, không đoán."""

import re
import unicodedata

NOI = (
    r"(?:la|:|=|chon la|chon|ghi la|ghi|dien la|dien|nhap la|nhap|thi)"  # nối giữa nhãn và giá trị
)
DEM = set(
    """giup minh toi em anh chi voi nhe a ah nha ho dum dien nhap tick tich danh dau o vao cho bieu mau form va roi sau do xong thi
 bam nhan an nut cua la chon ghi them ca phan muc truong thong tin cai nay sau day nhu voi ban oi lam on luon lai di thoi nha dc duoc gium
 nho nhe hay""".split()
)
KHONG_BAM = (
    r"(?:(?:dung|chua|khoan)|khong(?: can| co)?(?= (?:bam|gui|luu|nhan|an)\b))(?: (?:bam|gui|luu|nhan|an|nut|nao|voi|co|can|gi))*"
    r"|chi (?:can )?dien(?: thoi)?|(?:de )?(?:minh|toi|em|anh|chi) (?:se )?(?:tu )?(?:kiem tra|xem lai|bam)[^.;]*"
)
BAO = (
    r"(?:(?:thanh cong|duoc|xong|ok)(?: la| thi)? )?(?:trang|man hinh|no)(?: se)? (?:hien|bao)(?: (?:ra|chu|cau|dong|len))*:? ('[^']+'|[^.,;'\n]+)"
    r"|(?:(?:luu )?(?:xong|thanh cong)(?: thi)? )?(?:cai )?(?:muc|dong)(?: moi)?(?: no)?(?: se)? (?:hien|vao|co)(?: ra| len)? trong danh sach"
)
NGHI = (
    r"\b(?<!kiem )(?:neu|hoac|nham|y toi|khong phai|a khong|doi thanh|sua|xoa|bo qua|tinh|tim|tra|xem|giong|nhu cu|hom qua|cu|nhe|nha|giup"
    r"|roi|xong|bam|luu|thanh toan)\b"
)


class KhongChac(Exception):
    """Không đủ chắc để chạy. Chưa làm gì trên trang."""


def gap(s):
    """Chữ thường, bỏ dấu, giữ nguyên độ dài để vị trí khớp với bản gốc."""
    ra = []
    for c in s:
        d = "d" if c in "đĐ" else (unicodedata.normalize("NFD", c)[0].lower() or c)
        ra.append(d if len(d) == 1 else c)
    return "".join(ra)


def doc_man(man):
    """Đọc chữ của `Engine.see(everything=True)`: ô, nút, dòng trạng thái, nhóm."""
    o, lap, nut, chu, nhom = {}, set(), [], [], []
    for d in man.splitlines():
        if m := re.search(r'\[e\d+\] (\w+) "([^"]*)"(.*)', d):
            loai, ten, duoi = m[1], m[2].strip().rstrip(":").strip(), m[3]
            if loai == "button":
                nut.append(m[2])
            elif loai == "radio" and nhom:
                o.setdefault(nhom[-1], ("radio", []))[1].append(ten)
            elif loai in ("textbox", "combobox", "checkbox", "spinbutton", "searchbox"):
                lua = re.search(r"options: (.*)\)", duoi)
                if ten in o:
                    lap.add(ten)
                o[ten] = (
                    {"combobox": "select", "checkbox": "check"}.get(loai, "fill"),
                    lua[1].split(" | ") if lua else None,
                )
        elif m := re.match(r'(\s*)text "(.*)"', d):
            (nhom if m[1] else chu).append(m[2])
        elif "items like these" in d:
            o.update(
                {
                    x: (None, None)
                    for x in re.findall(r'"([^"]*)"', d.split("):", 1)[-1])
                    if x not in o
                }
            )
    return {"o": o, "nut": nut, "chu": chu, "nhom": nhom if lap else [], "lap": lap, "man": man}


def lap_lenh(khuon, m, chon, nut, cau_bao=None):
    """chon: [(nhãn, nhóm hoặc None, giá trị)]; nut: tên nút, hoặc None khi chỉ điền."""
    buoc = []
    for n, nhom, gt in chon:
        kieu = khuon["o"].get(n)
        if not kieu:
            raise KhongChac(f"ô chưa có trong khuôn: {n}")
        if n not in m["o"]:
            raise KhongChac(f"trang không có ô: {n}. Trang có thể đã đổi")
        if n in m["lap"] and not nhom:
            raise KhongChac(f"có nhiều ô tên {n}, chưa rõ nhóm nào")
        d = {"label": n, **({"within": {"css": "fieldset", "has_text": nhom}} if nhom else {})}
        if kieu in ("check", "uncheck"):
            buoc.append({kieu: d})
        elif kieu in ("select", "radio"):
            lua = m["o"][n][1]
            dung = next((c for c in lua or [gt] if gap(c) == gap(gt)), None)
            if not dung:
                raise KhongChac(f"{n} không có lựa chọn {gt}")
            buoc.append(
                {"select": d, "option": dung}
                if kieu == "select"
                else {
                    "check": {
                        "role": "radio",
                        "name": dung,
                        "within": {"css": "fieldset", "has_text": n},
                    }
                }
            )
        else:
            if not gt:
                raise KhongChac(f"thiếu giá trị: {n}")
            buoc.append({"fill": d, "text": gt})
    if not buoc:
        raise KhongChac("không thấy ô nào trong yêu cầu")
    if len({(n, g) for n, g, _ in chon}) < len(chon):
        raise KhongChac("một ô được nhắc hai lần")
    if nut is None:
        return {"steps": buoc}
    if nut not in khuon["nut"]:
        raise KhongChac(f"nút chưa có trong khuôn: {nut}")
    if nut not in m["nut"]:
        raise KhongChac(f"trang không có nút: {nut}. Trang có thể đã đổi")
    luat = next((x for x in khuon["nut"][nut] if x.get("khi") is None or x["khi"] in m["chu"]), {})
    if cau_bao:
        then = {"page_has": cau_bao}
    elif luat.get(
        "gia_tri"
    ):  # giá trị dài nhất vừa điền mà trang chưa có: ít trùng ngẫu nhiên nhất
        ung = [
            b["text"]
            for b in buoc
            if "fill" in b and len(b["text"]) > 1 and b["text"] not in m["man"]
        ]
        if not ung:
            raise KhongChac("không có giá trị nào đủ rõ để biết đã thành công")
        then = {"page_has": max(ung, key=len)}
    else:
        then = {k: luat[k] for k in ("page_has", "page_lacks") if k in luat}
    if len(then) != 1:
        raise KhongChac("khuôn chưa ghi dấu hiệu thành công cho trang này")
    ((kieu, cau),) = then.items()
    if (kieu == "page_has") == (cau in m["man"]):
        raise KhongChac("dấu hiệu thành công đã đúng sẵn trước khi bấm")
    return {
        "steps": [
            *buoc,
            {
                "click": {"role": "button", "name": nut, "exact": True},
                "then": then,
                "timeout": khuon.get("cho", 5),
            },
        ]
    }


def ghep_o(khuon, gia_tri, nut, man):
    """Cách chắc nhất: gia_tri = {"nhãn" hoặc "nhóm/nhãn": giá trị}. Không phải hiểu câu chữ."""
    m, chon = doc_man(man), []
    ten = {gap(n): n for n in khuon["o"]} | {gap(a): n for a, n in khuon.get("goi", {}).items()}
    for khoa, gt in gia_tri.items():
        nhom, _, nhan = khoa.rpartition("/")
        n = ten.get(gap(nhan.strip()))
        if not n:
            raise KhongChac(f"ô chưa có trong khuôn: {khoa}")
        if khuon["o"][n] in ("check", "uncheck") and gap(gt.strip()) not in (
            "co",
            "1",
            "x",
            "yes",
            "true",
        ):
            raise KhongChac(f"ô {n} chỉ nhận giá trị 'có'. Không muốn đổi thì bỏ ô này ra")
        chon.append((n, nhom or None, gt))
    return lap_lenh(khuon, m, chon, nut)


def ghep(khuon, yeu_cau, man):
    """Hiểu một câu yêu cầu. Giá trị đặt trong nháy đơn thì chắc hơn."""
    m = doc_man(man)
    y = unicodedata.normalize("NFC", yeu_cau).strip()
    g = gap(y)
    che = re.sub(
        r"(?<!\w)'[^']*'", lambda x: "\0" * len(x[0]), g
    )  # giá trị trong nháy: không tìm nhãn ở đó
    vet, cau_bao = [], None  # vet: các khúc đã hiểu (đầu, cuối, loại, tên)

    def trong(x):
        return any(a < x.end() and x.start() < b for a, b, *_ in vet)

    for x in re.finditer(BAO, g):
        if x[1]:
            cau_bao = y[x.start(1) : x.end(1)].strip("' ")
            if re.search(r"\b(?:loi|neu|hoac)\b", gap(cau_bao)):
                raise KhongChac("câu báo thành công không rõ")
            if x[1][0] != "'":  # không có nháy thì chỉ nhận câu khuôn đã biết, tránh dính chữ thừa
                biet = [c for c in khuon.get("cau_bao", []) if gap(c) == gap(cau_bao)]
                if not biet:
                    raise KhongChac(f"câu báo không có nháy và chưa có trong khuôn: {cau_bao}")
                cau_bao = biet[0]
        vet.append((x.start(), x.end(), "bao", None))
    for x in re.finditer(rf"(?<!\w)(?:{KHONG_BAM})(?!\w)", che):
        goc = y[x.start() : x.end()].split()[0].lower()  # "Dũng" bỏ dấu cũng thành "dung"
        if not trong(x) and (
            gap(goc) not in ("dung", "chua", "khoan", "khong")
            or goc in ("đừng", "chưa", "khoan", "không", "dung", "chua", "khong")
        ):
            vet.append((x.start(), x.end(), "khong_bam", None))
    ten = [(n, "o", n) for n in {*khuon["o"], *m["o"]}] + [
        (a, "o", n) for a, n in khuon.get("goi", {}).items()
    ]
    ten += [(n, "nut", n) for n in {*m["nut"], *khuon["nut"]}] + [(n, "nhom", n) for n in m["nhom"]]
    for chu, loai, n in sorted(ten, key=lambda z: -len(z[0])):
        for x in re.finditer(rf"(?<!\w){re.escape(gap(chu))}(?!\w)", che) if chu else ():
            if not trong(x):
                vet.append((x.start(), x.end(), loai, n))
    vet.sort()
    chon, nut, khong, nhom, dau, thua, i = [], [], False, None, 0, [], 0
    while i < len(vet):
        a, b, loai, n = vet[i]
        ke = vet[i + 1][0] if i + 1 < len(vet) else len(y)
        thua.append(che[dau:a])
        dau = b
        if loai == "nhom":
            nhom = n
        elif loai == "nut":
            nut.append((n, a))
        elif loai == "khong_bam":
            khong = True
        elif loai == "o":
            cua = nhom
            if (
                i + 1 < len(vet)
                and vet[i + 1][2] == "nhom"
                and g[b:ke].strip() in ("cua", "cho", "")
            ):
                i += 1
                cua, dau = vet[i][3], vet[i][1]
                b, ke = dau, vet[i + 1][0] if i + 1 < len(vet) else len(y)
            gt = None
            if khuon["o"].get(n) not in ("check", "uncheck", None):
                s = b + re.match(rf"\s*{NOI}?\s*", g[b:ke]).end()
                if y[s : s + 1] == "'" and (h := y.find("'", s + 1)) > 0:
                    gt, dau = y[s + 1 : h], h + 1
                else:
                    khuc = y[s:ke]
                    h = re.search(r"[,;\n]|\.(?:\s|$)|\s(?:va|roi|sau do|xong)\b", gap(khuc))
                    h = h.start() if h else len(khuc)
                    gt, dau = khuc[:h].strip(), s + h
                    tu = [w if w[0].isupper() else gap(w) for w in gt.split()] or [
                        ""
                    ]  # "Lê An": chữ hoa là tên, không phải chữ đệm
                    if (
                        len(tu) > 8
                        or tu[0] in DEM - {"ghi", "them"}
                        or tu[-1] in DEM
                        or re.search(NGHI, gap(gt))
                    ):
                        raise KhongChac(
                            f"giá trị của {n} không chắc: {gt!r}. Hãy đặt trong nháy đơn"
                        )
            chon.append((n, cua, gt))
        i += 1
    thua.append(che[dau:])
    la = [w for w in re.findall(r"[^\s.,;:!]+", " ".join(thua)) if w not in DEM]
    if la:
        raise KhongChac("có chữ chưa hiểu: " + " ".join(la[:6]))
    if khong and nut or len({n for n, _ in nut}) > 1:
        raise KhongChac("không rõ phải bấm nút nào")
    if not khong and not nut:
        raise KhongChac("không rõ có bấm nút hay không. Thêm 'rồi bấm ...' hoặc 'đừng bấm'")
    if nut and chon and nut[0][1] < max(a for a, _, loai, _ in vet if loai == "o"):
        raise KhongChac("nút được nhắc trước khi điền xong")
    return lap_lenh(khuon, m, chon, nut[0][0] if nut else None, cau_bao)
