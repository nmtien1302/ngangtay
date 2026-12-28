"""Practice tasks. The same seed always gives the same task."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Any

_FAMILY = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi"]
_GIVEN = ["An", "Bình", "Châu", "Dũng", "Hạnh", "Khánh", "Lan", "Phương", "Quỳnh", "Tuấn"]
_PLAIN = dict(zip(_GIVEN, ["an", "binh", "chau", "dung", "hanh", "khanh", "lan", "phuong",
                           "quynh", "tuan"], strict=True))  # fmt: skip


@dataclass(frozen=True)
class Task:
    kind: str
    seed: int
    goal: str
    """The task without its changing details, as an agent passes it to `replay`."""
    values: dict[str, str]
    text: str
    """What the person or the agent is told."""
    page: dict[str, Any]
    answer: dict[str, Any]
    hard: bool = False
    """The page loads slowly and a popup appears in the middle."""


def _form(seed: int, rng: random.Random) -> Task:
    given = rng.choice(_GIVEN)
    values = {
        "name": f"{rng.choice(_FAMILY)} {given}",
        "email": f"{_PLAIN[given]}{rng.randint(10, 99)}@example.com",
        "note": f"Gọi lại lúc {rng.randint(8, 17)} giờ, mã {rng.randint(1000, 9999)}",
    }
    text = (
        f"Thêm khách hàng. Họ tên: {values['name']}. Email: {values['email']}. "
        f"Ghi chú: {values['note']}. Rồi bấm Lưu."
    )
    return Task("form", seed, "Thêm khách hàng", values, text, {}, values)


def _invoice(seed: int, rng: random.Random) -> Task:
    codes = [f"HD-{n}" for n in rng.sample(range(1000, 9999), 40)]
    code = codes[rng.randrange(18, 40)]
    rows = [[c, f"{rng.choice(_FAMILY)} {rng.choice(_GIVEN)}"] for c in codes]
    text = f"Tìm hóa đơn {code} trong bảng, đánh dấu ô Đã trả của nó, rồi bấm Lưu."
    return Task("invoice", seed, "Đánh dấu hóa đơn đã trả", {"code": code}, text,
                {"rows": rows}, {"paid": [code]})  # fmt: skip


def _board(seed: int, rng: random.Random) -> Task:
    cards = ["Viết báo cáo", "Gọi khách", "Đặt vé", "Sửa hợp đồng"]
    rng.shuffle(cards)
    card = rng.choice(cards)
    text = f"Kéo thẻ “{card}” sang cột Xong, rồi bấm Lưu."
    return Task("board", seed, "Kéo thẻ sang cột Xong", {"card": card}, text,
                {"cards": cards}, {"done": [card]})  # fmt: skip


def _rename(seed: int, rng: random.Random) -> Task:
    files = ["anh.png", "bao-cao.docx", "du-lieu.csv", "ghi-chu.txt"]
    new = f"ban-cuoi-{rng.randint(100, 999)}.docx"
    text = f"Bấm chuột phải vào tệp bao-cao.docx, chọn Đổi tên, đặt tên {new}, rồi bấm Lưu."
    return Task("rename", seed, "Đổi tên tệp bao-cao.docx", {"new": new}, text,
                {"files": files}, {"files": [new if f == files[1] else f for f in files]})  # fmt: skip


_MAKERS = {"form": _form, "invoice": _invoice, "board": _board, "rename": _rename}
KINDS = tuple(_MAKERS)


def make(kind: str, seed: int, hard: bool = False) -> Task:
    return replace(_MAKERS[kind](seed, random.Random(f"{kind}-{seed}")), hard=hard)
