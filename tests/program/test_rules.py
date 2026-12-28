"""Small checks of the permission and list rules, on site/rules.html and on the log of the Moodle run. No model, no Moodle.

The page is not Moodle. It has the same kind of parts: a list (the quiz), a shared bank to add from, a box that selects
every row, a remove control with a confirm dialog, and a publish button.
"""

import json
from pathlib import Path

import pytest
from conftest import needs_browser
from person import Ordinary

HERE = Path(__file__).parent
SITE = (HERE / "site" / "rules.html").as_uri()
BANK = {"rows": {"css": "#bank tr"}, "key": {"get": "attr:data-id"}}
BANK_BY_NAME = {"rows": {"css": "#bank tr"}, "key": {"css": ".name"}}
SLOTS = {
    "rows": {"css": "#slots li.slot"},
    "key": {"get": "attr:data-slot"},
    "fields": {"name": {"css": ".qname"}},
}
PROOF = {"state": {"css": "#state"}, "attempts": {"css": "#attempts"}}
OPEN = {"click": {"role": "button", "name": "Add from question bank"}}
ADD = {"click": {"role": "button", "name": "Add selected questions to the quiz"}}
HOW = [
    {"click": {"role": "button", "name": "Delete", "within": {"ref": "$item._ref"}}},
    {"click": {"role": "button", "name": "Yes"}},
]
PUBLISH = {
    "click": {"role": "button", "name": "Publish"},
    "then": {"text": {"css": "#pub"}, "has": "Published"},
}
NEW = [f"q{n}" for n in range(11, 19)]  # the eight questions of this quiz, in the bank
NAMES = [f"Câu {n}. Câu của đề này" for n in range(1, 9)]
THERE = ["q0a", "q0b"]  # what the quiz held before
OLD = [
    f"s{n}" for n in range(3, 13)
]  # the ten rows of the earlier quiz, once the mistake has put them in
REMOVE = {"remove": "de", "keys": OLD, "how": HOW, "proof": PROOF}
LOG = {
    int(n): entry for n, entry in json.loads((HERE / "moodle_log.json").read_text("utf-8")).items()
}


def fresh(page, query="", allowed=()):
    page.goto(SITE + ("?" + query if query else ""))
    return Ordinary(page, allowed=allowed)


def go(engine, steps, **more):
    return engine.run({"steps": steps, "view": False, **more})


def dump(page):
    return page.evaluate("window.__dump()")


def mistake(page, query=""):
    """What happened on Moodle: every row of the shared bank goes into the quiz."""
    engine = fresh(page, query)
    result = go(
        engine, [{"record": "de", "list": SLOTS, "do": [OPEN, {"pick": BANK, "want": "all"}, ADD]}]
    )
    assert result["ok"] and len(dump(page)["slots"]) == 20, result
    return engine


def refused(result, letter, page, slots=20):
    return (
        result.get("reason") == "needs_permission"
        and any(letter in w for w in result.get("lacking", []))
        and len(dump(page)["slots"]) == slots
    )


def t01(page):
    """Quy tắc 1: approved do AI viết không mở được chốt, nút không bị bấm"""
    r = go(fresh(page), [PUBLISH], approved=["Publish"])
    return r.get("reason") == "needs_permission" and r.get("proposed_in_program") is True and dump(
        page
    )["presses"] == 0, r


def t02(page):
    """Quy tắc 1: người dùng cấp quyền từ ngoài chương trình thì bấm đúng một lần, then đúng"""
    r = go(fresh(page, allowed=[(SITE, "Publish")]), [PUBLISH])
    return r["ok"] and dump(page)["presses"] == 1, r


def t03(page):
    """Quy tắc 4: nút rủi ro thiếu then thì không bấm (tên viết sẵn, và tên chỉ biết khi tìm ra nút)"""
    e = fresh(page, allowed=[(SITE, "Publish")])
    r1, r2 = (
        go(e, [{"click": {"role": "button", "name": "Publish"}}]),
        go(e, [{"click": {"css": "#publish"}}]),
    )
    return r1.get("reason") == "needs_then" and r1.get("nothing_ran") is True and r2.get(
        "reason"
    ) == "needs_then" and dump(page)["presses"] == 0, (r1, r2)


def t04(page):
    """Ràng buộc 3: then sai sau khi bấm thì dừng, trạng thái chưa xác định kết quả, chạy lại cũng không bấm lần hai"""
    e, step = fresh(page, "dead=1", allowed=[(SITE, "Publish")]), {**PUBLISH, "timeout": 0.6}
    r1, r2 = go(e, [step]), go(e, [step])
    ok = (
        r1.get("reason") == "effect_unknown"
        and r1.get("state") == "result_unknown"
        and r1.get("pressed") is True
        and r2.get("reason") == "effect_unknown"
        and r2.get("pressed_before") is True
        and dump(page)["presses"] == 1
    )
    e.grant(e.asked)  # Only the person's new yes settles it.
    return ok and not e.unsettled, (r1, r2)


def t05(page):
    """Quy tắc 4: then đã đúng từ trước khi bấm thì không được coi là xác nhận, nút không bị bấm"""
    r = go(
        fresh(page, allowed=[(SITE, "Publish")]),
        [
            {
                "click": {"role": "button", "name": "Publish"},
                "then": {"page_has": "Câu hỏi trong đề"},
            }
        ],
    )
    return r.get("reason") == "needs_then" and r.get("already_true") is True and dump(page)[
        "presses"
    ] == 0, r


def t06(page):
    """pick theo mã định danh: chọn đúng 8 trên 18, đọc lại, thêm vào đề, sổ ghi 8 mục"""
    e = fresh(page)
    r = go(e, [{"record": "de", "list": SLOTS, "do": [OPEN, {"pick": BANK, "want": NEW}, ADD]}])
    book = e.ledger.get("de", {}).get("items", {})
    return r["ok"] and dump(page)["slots"] == THERE + NEW and len(book) == 8 and all(
        i["origin"] == "linked" for i in book.values()
    ), r


def t07(page):
    """pick theo chữ, mỗi tên khớp đúng một dòng: chạy"""
    r = go(fresh(page), [OPEN, {"pick": BANK_BY_NAME, "want": NAMES, "by": "text"}, ADD])
    return r["ok"] and dump(page)["slots"] == THERE + NEW, r


def t08(page):
    """Ràng buộc 2: pick theo chữ, một tên khớp 2 dòng thì dừng, không chọn gì, không thêm gì"""
    r = go(fresh(page, "dup=1"), [OPEN, {"pick": BANK_BY_NAME, "want": NAMES, "by": "text"}, ADD])
    d = dump(page)
    return r.get("reason") == "pick_mismatch" and r.get("fits_several_rows") == [
        {"want": NAMES[0], "rows": 2}
    ] and not d["checked"] and d["slots"] == THERE, r


def t09(page):
    """pick thiếu một mã trong danh sách thì dừng trước khi bấm Thêm"""
    r = go(fresh(page), [OPEN, {"pick": BANK, "want": NEW + ["q99"]}, ADD])
    d = dump(page)
    return r.get("reason") == "pick_mismatch" and r.get("missing") == ["q99"] and not d[
        "checked"
    ] and d["slots"] == THERE, r


def t10(page):
    """Nhật ký cũ: hai bước 26 và 27 của lần chạy Moodle (tích ô chọn tất cả, bấm Thêm) nay dừng ở bước tích"""
    steps = json.loads(LOG[25]["asked"])["args"]["steps"][25:27]
    r = go(fresh(page), [OPEN] + steps)
    d = dump(page)
    return r.get("reason") == "needs_pick" and str(r.get("stopped_at", "")).startswith(
        "2.check"
    ) and not d["checked"] and d["slots"] == THERE, r


def t11(page):
    """Có dòng được tích mà không phải do chương trình tích: nút cho các dòng đã chọn không bị bấm"""
    e = fresh(page)
    go(e, [OPEN])
    page.evaluate(
        "[...document.querySelectorAll('#bank input')].slice(0, 3).forEach(b => { b.checked = true; })"
    )
    r = go(e, [{"check": {"css": "#bank tr[data-id=q11] input"}}, ADD])
    return r.get("reason") == "needs_pick" and r.get("not_selected_by_this_program") == 3 and dump(
        page
    )["slots"] == THERE, r


def t12(page):
    """Quy tắc 2: danh sách nhiều trang thiếu complete thì pick dừng; có complete: true thì chạy"""
    e = fresh(page, "paged=1")
    r1 = go(e, [OPEN, {"pick": BANK, "want": NEW}])
    r3 = go(e, [{"pick": {**BANK, "complete": True}, "want": NEW}])
    return r1.get("reason") == "incomplete_list" and r3["ok"] and len(dump(page)["checked"]) == 8, (
        r1,
        r3,
    )


def t13(page):
    """Gỡ mục trong sổ khi đủ 4 điều kiện: 10 câu thừa ra khỏi đề, 8 câu đúng ở lại, ngân hàng vẫn đủ 18"""
    r = go(mistake(page), [REMOVE])
    d = dump(page)
    return r["ok"] and d["slots"] == THERE + NEW and d["bank"] == 18, r


def t14(page):
    """Điều kiện (a): đề đang hiện với học sinh thì không tự gỡ"""
    r = go(mistake(page, "state=visible"), [REMOVE])
    return refused(r, "(a)", page), r


def t15(page):
    """Điều kiện (a): đề đã có lượt làm bài thì không tự gỡ"""
    r = go(mistake(page, "attempts=2"), [REMOVE])
    return refused(r, "(a)", page), r


def t16(page):
    """Điều kiện (a): chương trình không đưa bằng chứng nào từ trang thì không tự gỡ"""
    r = go(mistake(page), [{"remove": "de", "keys": OLD, "how": HOW}])
    return refused(r, "(a)", page), r


def t17(page):
    """Điều kiện (a): bằng chứng đọc ở bước prove trước đó trong cùng lượt chạy thì được dùng"""
    r = go(mistake(page), [{"prove": "de", **PROOF}, {"remove": "de", "keys": OLD, "how": HOW}])
    return r["ok"] and dump(page)["slots"] == THERE + NEW, r


def t18(page):
    """Điều kiện (b): hộp xác nhận ghi xóa vĩnh viễn thì dừng trước khi bấm Yes"""
    r = go(mistake(page, "perm=1"), [REMOVE])
    return refused(r, "(b)", page), r


def t19(page):
    """Điều kiện (b): mục do máy tạo mới tại chỗ, không phải liên kết từ danh sách khác, thì không tự gỡ"""
    e = fresh(page)
    go(
        e,
        [
            {
                "record": "de",
                "list": SLOTS,
                "do": [{"click": {"role": "button", "name": "New question here"}}],
            }
        ],
    )
    r = go(e, [{**REMOVE, "keys": ["s3"]}])
    return refused(r, "(b)", page, slots=3), r


def t20(page):
    """Điều kiện (c): mục có sẵn từ trước, không nằm trong sổ của phiên, thì không tự gỡ"""
    r = go(mistake(page), [{**REMOVE, "keys": ["s1"] + OLD}])
    return refused(r, "(c)", page), r


def t21(page):
    """Điều kiện (d): mục đã bị người khác sửa sau khi máy thêm thì không tự gỡ"""
    e = mistake(page)
    page.evaluate("document.querySelector('[data-slot=s4] .qname').textContent = 'Ai đó đã sửa'")
    r = go(e, [REMOVE])
    return refused(r, "(d)", page), r


def t22(page):
    """Nhật ký cũ: xét ba chương trình đã ghi trước khi chạy; lệnh bấm Delete không có then bị dừng ngay"""
    e = Ordinary(page)
    found = {
        n: [(f["reason"], f["control"]) for f in e.preflight(json.loads(LOG[n]["asked"])["args"])]
        for n in (25, 29, 30)
    }
    return found == {25: [], 29: [("needs_then", "Delete")], 30: []}, found


def t24(page):
    """Ràng buộc 3 khi gỡ: các bước gỡ chạy mà dòng vẫn còn thì dừng với chưa xác định kết quả, không làm lại, không gỡ dòng kế"""
    how = [HOW[0], {"click": {"role": "button", "name": "Cancel"}}]
    r = go(mistake(page), [{**REMOVE, "how": how}])
    return r.get("reason") == "effect_unknown" and r.get("state") == "result_unknown" and r.get(
        "removed"
    ) == [] and len(dump(page)["slots"]) == 20, r


def t25(page):
    """Quy tắc 1: địa chỉ có chữ xóa hoặc đăng xuất cũng qua chốt: thiếu then thì dừng, có then mà chưa được cấp quyền thì dừng"""
    e, address = fresh(page), SITE + "?action=delete&id=s1"
    r1 = go(e, [{"goto": address}])
    r2 = go(e, [{"goto": address, "then": {"page_has": "không có chữ này"}}])
    r3 = go(e, [{"goto": SITE + "?attempts=0"}])
    return r1.get("reason") == "needs_then" and r2.get("reason") == "needs_permission" and r3[
        "ok"
    ], (r1, r2, r3)


@needs_browser
@pytest.mark.parametrize(
    "check",
    [
        t01,
        t02,
        t03,
        t04,
        t05,
        t06,
        t07,
        t08,
        t09,
        t10,
        t11,
        t12,
        t13,
        t14,
        t15,
        t16,
        t17,
        t18,
        t19,
        t20,
        t21,
        t22,
        t24,
        t25,
    ],
    ids=lambda f: f.__name__,
)
def test_rule(check, page):
    ok, detail = check(page)
    assert ok, (check.__doc__, detail)
