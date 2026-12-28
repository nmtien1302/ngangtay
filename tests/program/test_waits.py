"""Small checks of the two waits that failed in the Moodle run: "goto" right after a press that leaves the page, and
"within" on a container the page has not drawn yet. No model, no Moodle.

The pages are not Moodle. wait_site.py is a tiny web site on this computer whose pages answer slowly, redirect,
hang or are not pages; site/wait.html draws a container early, late, twice or never. The numbers go on from the 26
checks in test_rules.py.
"""

import json
import tempfile
import time
from pathlib import Path

import pytest
from conftest import needs_browser
from person import Ordinary
from wait_site import Site

HERE = Path(__file__).parent
WAIT = "file://" + str(HERE / "site" / "wait.html")
LOG = {
    int(n): entry for n, entry in json.loads((HERE / "moodle_log.json").read_text("utf-8")).items()
}
OLD_GOTO = json.loads(LOG[10]["asked"])["args"]["steps"][
    8:10
]  # the press on "Continue" and the goto that failed
OLD_WITHIN = json.loads(LOG[30]["answer"].split("\n--- screen now ---")[0])[
    "target"
]  # the target whose container was not there yet
CONTINUE = OLD_GOTO[0]
LINK = {"click": {"name": "Continue"}}  # the same press where the control is a link, not a button
BOX = {"css": ".box"}
GO = {"role": "button", "name": "Go", "within": BOX}
SPIN = {"css": ".spin", "within": BOX}
FILES = Path(tempfile.mkdtemp(prefix="pcr-files-"))
(FILES / "a.txt").write_text("x", encoding="utf-8")


def go(engine, steps, **more):
    began = time.monotonic()
    result = engine.run({"steps": steps, "view": False, **more})
    result["took"] = round(time.monotonic() - began, 2)
    return result


def at(page):
    return page.evaluate("location.pathname + location.search + location.hash")


def press_then_goto(page, site, start, address="/target?cmid=2", press=CONTINUE):
    """The two steps of the log: press the control that leaves the page, then open another address at once."""
    page.goto(site.base + start)
    site.forget()
    result = go(Ordinary(page), [press, {**OLD_GOTO[1], "goto": site.base + address}])
    return result, site.order(), at(page)


def before(order, first, second):
    return first in order and second in order and order.index(first) < order.index(second)


def box(page, query, steps, **more):
    page.goto(WAIT + ("?" + query if query else ""))
    result = go(Ordinary(page, files=FILES), steps, **more)
    return result, page.evaluate("window.__dump()")


def fault(result, reason, matches):
    """The stop says that the container is at fault, and how many elements fitted it."""
    return (
        result.get("reason") == reason
        and result.get("container") == BOX
        and result.get("container_matches") == matches
        and '"within"' in result.get("why", "")
    )


# ---------- goto ----------
def t27(page, site):
    """Nhật ký cũ, dòng 10: bấm Continue (gửi form) rồi goto ngay, 6 lần: lần nào cũng xong, cú bấm được máy chủ trả lời trước, cuối cùng đứng ở trang đích"""
    runs = [
        press_then_goto(page, site, f"/start?kind=post&server={ms}")
        for ms in (0, 0, 0, 0, 300, 300)
    ]
    ok = all(
        r["ok"]
        and here == "/target?cmid=2"
        and before(order, "POST /submit out", "GET /target in")
        and "goto" not in r
        for r, order, here in runs
    )
    return ok and OLD_GOTO[0] == {
        "click": {"role": "button", "name": "Continue"}
    } and "goto" in OLD_GOTO[1], [(r.get("reason", "ok"), here, order) for r, order, here in runs]


def t28(page, site):
    """goto sau cú bấm vào liên kết và vào form GET, máy chủ trả chậm 300 ms: trang của cú bấm tải xong rồi mới mở địa chỉ mới, không cắt ngang nó"""
    runs = [
        press_then_goto(page, site, f"/start?kind={kind}&server=300", press=LINK)
        for kind in ("link", "get", "link", "get")
    ]
    ok = all(
        r["ok"]
        and here == "/target?cmid=2"
        and before(order, "GET /submit out", "GET /target in")
        and "GET /submit broken" not in order
        for r, order, here in runs
    )
    return ok, [(r.get("reason", "ok"), here, order) for r, order, here in runs]


def t29(page, site):
    """Trang hỏi máy chủ rồi mới rời đi (fetch xong mới chuyển trang): goto chờ câu trả lời và trang kế, rồi mới mở địa chỉ của mình"""
    r, order, here = press_then_goto(page, site, "/start?kind=fetch&server=200")
    ok = (
        r["ok"]
        and here == "/target?cmid=2"
        and before(order, "POST /api out", "GET /submit in")
        and before(order, "GET /submit out", "GET /target in")
    )
    return ok, (r.get("reason", "ok"), here, order)


def t30(page, site):
    """Trang tự rời đi 40 ms sau cú bấm (script hẹn giờ): nằm trong hạn 0,1 giây sau cú bấm nên vẫn được chờ, 3 lần"""
    runs = [press_then_goto(page, site, "/start?kind=timer&late=40") for _ in range(3)]
    ok = all(
        r["ok"] and here == "/target?cmid=2" and before(order, "GET /submit out", "GET /target in")
        for r, order, here in runs
    )
    return ok, [(r.get("reason", "ok"), here, order) for r, order, here in runs]


def t31(page, site):
    """Bị cắt ngang: trang tự rời đi sau 250 ms khi địa chỉ của goto còn chờ máy chủ (ERR_ABORTED như nhật ký): mở lại đúng một lần sau khi trang kia tải xong, có ghi lại"""
    r, order, here = press_then_goto(page, site, "/start?kind=timer&late=250", "/slowpage?ms=600")
    note = (r.get("goto") or [{}])[0]
    ok = (
        r["ok"]
        and here == "/slowpage?ms=600"
        and site.seen("/slowpage") == 2
        and site.seen("/slowpage", "broken") == 1
        and before(order, "GET /submit out", "GET /slowpage out")
        and "opened_again_after" in note
    )
    return ok, (r.get("reason", "ok"), here, order, note)


def t32(page, site):
    """Quy tắc 4 cho địa chỉ rủi ro: bị cắt ngang thì KHÔNG mở lại, dừng với "chưa xác định kết quả"; lần chạy sau bị từ chối, máy chủ không nhận thêm yêu cầu nào"""
    address = site.base + "/delete?id=3&delay=600"
    step = {"goto": address, "then": {"page_has": "Deleted"}}
    page.goto(site.base + "/start?kind=timer&late=250")
    site.forget()
    engine = Ordinary(page)
    go(engine, [step])  # The person is asked for this address, and says yes.
    engine.grant(engine.asked)
    r1 = go(engine, [CONTINUE, step])
    time.sleep(0.8)
    r2 = go(engine, [step])
    ok = (
        r1.get("reason") == "effect_unknown"
        and r1.get("state") == "result_unknown"
        and r1.get("pressed") is True
        and "ERR_ABORTED" in r1.get("but", "")
        and r2.get("reason") == "effect_unknown"
        and r2.get("pressed_before") is True
        and site.seen("/delete") == 1
    )
    return ok, (r1, r2, site.order())


def t33(page, site):
    """Không báo lỗi giả: chuyển hướng 302, chuỗi 302, chuyển hướng bằng script, thẻ meta, chuyển sang tên miền khác, địa chỉ về với tham số phụ, chỉ đổi phần sau dấu #, mở lại đúng địa chỉ cũ"""
    engine, got = Ordinary(page), []
    for address, landing in (("/redir", "/target?from=redir&extra=1"), ("/redir2", "/target?from=redir&extra=1"), ("/jsredir", "/target?via=js"),
                             ("/meta", "/target?via=meta"), ("/xredir", "/target?from=x"), ("/xjsredir", "/target?via=xjs"),
                             ("/target?x=1#a", "/target?x=1#a"), ("/target?x=1#b", "/target?x=1#b"), ("/target?x=1#b", "/target?x=1#b")):  # fmt: skip
        r = go(engine, [{"goto": site.base + address}, {"expect": {"page_has": "Target"}}])
        got.append((address, r["ok"], at(page) == landing, r.get("goto"), r["took"]))
    return all(
        ok and landed and note is None and took < 3.0 for _, ok, landed, note, took in got
    ), got


def t34(page, site):
    """Hạn chờ trang cũ: trang của cú bấm 5 giây chưa trả lời, hạn đặt 1 giây: goto không treo, đi tiếp sau khoảng 1 giây và ghi rõ đã không chờ thêm"""
    page.goto(site.base + "/start?kind=link&server=5000")
    site.forget()
    r = go(Ordinary(page), [LINK, {"goto": site.base + "/target?after=slow", "timeout": 1.0}])
    note = (r.get("goto") or [{}])[0]
    ok = (
        r["ok"]
        and at(page) == "/target?after=slow"
        and 0.9 <= r["took"] < 3.0
        and note.get("did_not_wait_longer_for") == "a page that was still loading"
    )
    return ok, (r, site.order())


def t35(page, site):
    """Hạn chờ trang mới: máy chủ 3 giây mới trả lời mà hạn là 1 giây thì dừng sau khoảng 1 giây với lý do rõ; trang có ảnh không bao giờ tải xong vẫn dùng được và có ghi lại; lệnh sau đó vẫn chạy"""
    engine = Ordinary(page)
    go(engine, [{"goto": site.base + "/target?start=1"}])
    r1 = go(engine, [{"goto": site.base + "/slowpage?ms=3000", "timeout": 1.0}])
    r2 = go(engine, [{"goto": site.base + "/hangimg", "timeout": 1.0}])
    hang = at(page)
    r3 = go(
        engine, [{"goto": site.base + "/target?after=hang"}, {"expect": {"page_has": "Target"}}]
    )
    ok = (
        r1.get("reason") == "browser"
        and "did not answer within 1 s" in r1.get("why", "")
        and r1["took"] < 3.0
        and r2["ok"]
        and hang == "/hangimg"
        and r2["took"] < 3.0
        and (r2.get("goto") or [{}])[0].get("still_loading") is True
        and r3["ok"]
        and at(page) == "/target?after=hang"
    )
    return ok, (r1, r2, r3)


def t36(page, site):
    """Địa chỉ không mở ra trang (tệp tải xuống, trả lời rỗng 204): dừng với lý do rõ, chỉ gửi một yêu cầu, không thử lại"""
    engine = Ordinary(page)
    go(engine, [{"goto": site.base + "/target?start=2"}])
    site.forget()
    r1, r2 = (
        go(engine, [{"goto": site.base + "/download"}]),
        go(engine, [{"goto": site.base + "/nocontent"}]),
    )
    ok = (
        all(
            r.get("reason") == "browser" and "did not open as a page" in r.get("why", "")
            for r in (r1, r2)
        )
        and site.seen("/download") == 1
        and site.seen("/nocontent") == 1
        and at(page) == "/target?start=2"
    )
    return ok, (r1, r2, site.order())


# ---------- within ----------
def t37(page, site):
    """Nhật ký cũ, dòng 30: đúng dạng đích đã hỏng (ô chọn trong một dòng của hộp thoại) ngay sau cú bấm mở hộp thoại, các dòng hiện muộn 400 ms: chờ rồi tick đúng dòng"""
    target = {**OLD_WITHIN, "within": {**OLD_WITHIN["within"], "has_text": "Câu 2. Câu hỏi số 2"}}
    r, dump = box(
        page, "rows=400", [{"click": {"role": "button", "name": "Open bank"}}, {"check": target}]
    )
    shape = (
        set(OLD_WITHIN) == {"css", "within"}
        and set(OLD_WITHIN["within"]) == {"css", "has_text"}
        and "matched 0 elements" in LOG[30]["answer"]
    )
    return r["ok"] and dump["log"] == ["tick q2"] and shape, (r, dump, OLD_WITHIN)


def t38(page, site):
    """Vùng chứa hiện muộn 300 ms: click, expect và upload đều chờ rồi chạy"""
    r1, d1 = box(page, "box=300", [{"click": GO}])
    r2, _ = box(page, "box=300", [{"expect": {"visible": GO}}])
    r3, d3 = box(
        page, "box=300", [{"upload": {"css": "input[type=file]", "within": BOX}, "file": "a.txt"}]
    )
    return r1["ok"] and d1["log"] == ["go b1"] and r2["ok"] and r3["ok"] and d3["files"] == [
        ["a.txt"]
    ], (r1, r2, r3)


def t39(page, site):
    """Vùng chứa không hiện: click và upload chờ đến hết hạn (không dừng ngay) rồi dừng, ghi rõ lỗi nằm ở vùng chứa; không có gì bị bấm"""
    r1, d1 = box(page, "box=never", [{"click": GO, "timeout": 0.6}])
    r2, _ = box(
        page,
        "box=never",
        [{"upload": {"css": "input[type=file]", "within": BOX}, "file": "a.txt", "timeout": 0.6}],
    )
    ok = (
        all(fault(r, "not_found", 0) and 0.55 <= r["took"] < 2.5 for r in (r1, r2))
        and d1["log"] == []
    )
    return ok, (r1, r2)


def t40(page, site):
    """Vùng chứa trùng hai: chờ đến hết hạn rồi dừng, ghi rõ có 2 vùng khớp; trùng tạm thời trong 300 ms thì chờ rồi chạy"""
    r1, d1 = box(page, "twin=1", [{"click": GO, "timeout": 0.6}])
    r2, d2 = box(page, "twinfor=300", [{"click": GO}])
    return fault(r1, "ambiguous", 2) and 0.55 <= r1["took"] < 2.5 and d1["log"] == [] and r2[
        "ok"
    ] and d2["log"] == ["go b1"], (r1, r2)


def t41(page, site):
    """Sai cú pháp vẫn dừng ngay dù hạn là 3 giây: css hỏng và khóa lạ trong within; vùng chứa gọi bằng ref đã mất cũng dừng ngay"""
    r1, _ = box(page, "", [{"click": {"name": "Go", "within": {"css": "div["}}, "timeout": 3}])
    r2, _ = box(page, "", [{"click": {"name": "Go", "within": {"csss": ".box"}}, "timeout": 3}])
    page.goto(WAIT)
    engine = Ordinary(page)
    ref = engine.read({"rows": BOX, "fields": {}})["rows"][0]["_ref"]
    page.evaluate("document.querySelector('.box').remove()")
    r3 = go(engine, [{"click": {"name": "Go", "within": {"ref": ref}}, "timeout": 3}])
    ok = (
        r1.get("reason") == "bad_target"
        and r2.get("reason") == "bad_target"
        and r3.get("reason") == "stale_ref"
        and all(r["took"] < 1.0 for r in (r1, r2, r3))
    )
    return ok, (r1, r2, r3)


def t42(page, site):
    """ "Đã biến mất" không tính là đạt khi vùng chứa chưa từng hiện: gone, not visible, count bằng 0 và then của một cú bấm đều không đạt, có ghi lỗi ở vùng chứa"""
    tests = [
        {"gone": SPIN},
        {"not": {"visible": SPIN}},
        {"count": SPIN, "is": 0},
        {"any": [{"gone": SPIN}, {"page_has": "không có chữ này"}]},
    ]
    runs = [box(page, "box=never", [{"expect": test, "timeout": 0.6}])[0] for test in tests]
    r5, d5 = box(
        page,
        "box=never",
        [
            {
                "click": {"role": "button", "name": "Open bank"},
                "then": {"gone": SPIN},
                "timeout": 0.6,
            }
        ],
    )
    ok = all(
        r.get("reason") == "expect_failed" and "within" in r.get("fault", "") and r["took"] >= 0.55
        for r in [*runs, r5]
    )
    return ok, (runs, r5)


def t43(page, site):
    """ "Đã biến mất" đạt đúng lúc: hộp hiện muộn có chữ "Đang tải" và chữ ấy mất ở 600 ms thì đạt sau đó chứ không đạt ngay; hộp từng hiện rồi cả hộp mất thì đạt"""
    r1, _ = box(page, "box=300&spinfor=600", [{"expect": {"gone": SPIN}}])
    r2, d2 = box(page, "spin=1&vanish=300", [{"expect": {"gone": SPIN}}])
    return r1["ok"] and r1["took"] >= 0.8 and r2["ok"] and 0.25 <= r2["took"] < 2.0 and d2[
        "boxes"
    ] == 0, (r1, r2)


def t44(page, site):
    """Vùng chứa chưa có trong bước optional: bước ấy được bỏ qua, không dừng chương trình"""
    r1, d1 = box(page, "box=never", [{"click": GO, "optional": True}])
    return r1["ok"] and r1["took"] < 1.5 and d1["log"] == [], (r1, d1)


def t45(page, site):
    """Quy tắc 2 không lọt khi vùng chứa chưa hiện: phép xem "danh sách có nhiều trang không" trả "chưa biết" chứ không trả "không có dấu hiệu"; pick trong hộp hiện muộn vẫn dừng vì thiếu complete"""
    rows = {"css": "li", "within": BOX}
    page.goto(WAIT + "?box=never&paged=1")
    unknown = page.ask("paged", rows)
    r1, _ = box(
        page,
        "box=300&paged=1",
        [{"pick": {"rows": rows, "key": {"get": "attr:data-id"}}, "want": ["r1"]}],
    )
    r2, _ = box(
        page,
        "box=300&paged=1",
        [
            {
                "pick": {"rows": rows, "key": {"get": "attr:data-id"}, "complete": True},
                "want": ["r1"],
            }
        ],
    )
    r3, _ = box(
        page,
        "box=never&paged=1",
        [{"pick": {"rows": rows, "key": {"get": "attr:data-id"}}, "want": ["r1"], "timeout": 0.6}],
    )
    ok = (
        isinstance(unknown, dict)
        and "open" in unknown
        and r1.get("reason") == "incomplete_list"
        and fault(r3, "not_found", 0)
    )
    return ok and r2["ok"] and r2["lists"] == [{"pick": 1, "of": 2}], (unknown, r1, r2, r3)


def t46(page, site):
    """Danh sách đang được vẽ lại không bị coi là "đã biến mất": hộp bị gỡ rồi vẽ lại sau 60 ms, hoặc sau khi máy chủ trả lời 500 ms, vẫn còn chữ "Đang tải": gone và then đều không đạt"""
    again = "spin=1&redraw=200&gap=60"
    asks = "spin=1&redraw=200&api=" + site.base + "/api?delay=500"
    r1, d1 = box(page, again, [{"expect": {"gone": SPIN}, "timeout": 1.2}])
    r2, d2 = box(page, asks, [{"expect": {"gone": SPIN}, "timeout": 1.5}])
    r3, _ = box(page, asks, [{"expect": {"not": {"visible": SPIN}}, "timeout": 1.5}])
    r4, _ = box(
        page,
        again,
        [
            {
                "click": {"role": "button", "name": "Open bank"},
                "then": {"gone": SPIN},
                "timeout": 1.2,
            }
        ],
    )
    ok = (
        all(r.get("reason") == "expect_failed" and r["took"] >= 1.1 for r in (r1, r2, r3, r4))
        and d1["boxes"] == 1
        and d2["boxes"] == 1
    )
    return ok, (r1, r2, r3, r4)


@pytest.fixture(scope="module")
def site():
    site = Site()
    yield site
    site.close()


@needs_browser
@pytest.mark.parametrize(
    "check",
    [
        t27,
        t28,
        t29,
        t30,
        t31,
        t32,
        t33,
        t34,
        t35,
        t36,
        t37,
        t38,
        t39,
        t40,
        t41,
        t42,
        t43,
        t44,
        t45,
        t46,
    ],
    ids=lambda f: f.__name__,
)
def test_wait(check, page, site):
    ok, detail = check(page, site)
    assert ok, (check.__doc__, detail)
