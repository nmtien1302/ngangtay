"""Random names, origins and lists against the permission rules. Every failure names the seed that brings it back."""

import random
import string
import unicodedata
from pathlib import Path

from conftest import needs_browser

from ngangtay.adapters.devtools import web_address
from ngangtay.core import ActionError
from ngangtay.execution.program import Engine
from ngangtay.safety.tiers import ALWAYS, ORDINARY, PRESSED, SEND, Ask, judge, site_of

SENDS = ["Gửi", "Đăng", "Nộp bài", "Publish", "Send", "Chia sẻ", "Submit", "Xuất bản", "Post"]
FILLER = ["bài viết", "tin nhắn", "message", "ngay", "now", "bình luận", "xác nhận"]
FINAL = ["Xóa", "Thanh toán", "Delete", "Ghi đè", "Pay", "Chuyển khoản", "Remove", "Overwrite", "Mua",
         "Đặt hàng", "vĩnh viễn"]  # fmt: skip
OTHER = [
    "Lưu",
    "OK",
    "Đồng ý",
    "×",
    "Hủy",
    "Archive",
    "Reset",
]
PLAIN = ["tài khoản", "Tiếp tục", "200", "tất cả", "Thêm câu hỏi", "Trang", "Next", "Danh sách"]
HIDDEN = ["\u200b", "\u200d", "\u2060", "\ufeff", "\u00ad", "\u202e", "\u2066"]
SITE = Path(__file__).parent / "site"


def disguise(rng, text):
    """The same text to a person's eye: other case, other encoding, invisible characters in it."""
    out = "".join(c + (rng.choice(HIDDEN) if rng.random() < 0.3 else "") for c in text)
    out = rng.choice([str, str.upper, str.lower])(out)
    out = unicodedata.normalize(rng.choice(["NFC", "NFD"]), out)
    return out.replace(" ", rng.choice([" ", "\u00a0", "\n  "]))


def about(rng, name):
    role = rng.choice(["button", "link", None, "menuitem", "tab", "switch", "heading", "img"])
    return {
        "name": name,
        "role": role,
        "site": "https://a.com",
        "text": "",
        "hint": "b",
        "said": "",
    }


def test_random_names():
    for seed in range(6000):
        rng = random.Random(seed)
        kinds = rng.choices([SENDS, FILLER, FINAL, OTHER, PLAIN], k=rng.randint(1, 4))
        words = [rng.choice(kind) for kind in kinds]
        name = " ".join(words)
        spot = about(rng, disguise(rng, name))
        place = rng.choice(["name", "text", "split"])
        if place == "text":  # The label says "OK", and what is drawn on the control says the rest.
            spot.update(name=rng.choice(["", "OK"]), text=spot["name"])
        elif place == "split":
            spot.update(name=disguise(rng, words[0]), text=disguise(rng, name))
        found = judge(spot)
        where = (seed, name, place, found)
        assert found.tier in (ORDINARY, SEND, ALWAYS), where  # Nothing on a page is free.
        if FINAL in kinds:
            assert found.tier == ALWAYS and found.final, where
        if found.tier == SEND:
            assert SENDS in kinds and FINAL not in kinds and OTHER not in kinds, where
            assert PLAIN not in kinds, where
        if found.tier == ORDINARY:
            assert spot["role"] in PRESSED and not found.final, where
            assert not {"SENDS", "FINAL", "OTHER"} & {
                n for n in ("SENDS", "FINAL", "OTHER") if globals()[n] in kinds
            }, where
        if place == "name" and set(map(id, kinds)) == {id(PLAIN)}:
            assert found.tier == (ORDINARY if spot["role"] in PRESSED else ALWAYS), where
        if (
            place == "name"
            and SENDS in kinds
            and not any(k in kinds for k in (FINAL, OTHER, PLAIN))
        ):
            assert found.tier == SEND, where
        for warning in ({"said": disguise(rng, f"Bạn sẽ {rng.choice(FINAL)} mục này")},
                        {"leads": "https://a.com/x?do=%64elete"}, {"opaque": True}, {"does": "x"}, {"dialog": True}):  # fmt: skip
            assert judge({**spot, **warning}).tier == ALWAYS, (*where, warning)
        for doubt in ({"commits": True}, {"popup": True}, {"enter": True}, {"leads": "https://a.com:444/"}, {"leads": "mailto:a@a.com"},
                      {"leads": "https://a.com/?do=buy_now"}, {"row": f"Đơn 5 {rng.choice(FINAL)}"}, {"row": "Áo 200.000đ"}, {"hint": "btn-danger"}):  # fmt: skip
            assert judge({**spot, **doubt}).tier != ORDINARY, (*where, doubt)


def origin(rng):
    host = rng.choice(["a.com", "b.a.com", "a.com.vn", "xa.com", "127.0.0.1", "localhost", "[::1]"])
    return rng.choice(["http", "https"]), host, rng.choice([None, 80, 443, 8080])


def written(rng, parts):
    """One of the many ways to write an address on this origin."""
    scheme, host, port = parts
    if port is None:
        port = rng.choice([None, {"http": 80, "https": 443}[scheme]])
    user = rng.choice(["", "", "a.com@", "https:x@"])
    tail = rng.choice(["", "/", "/x?u=https://b.a.com", "#@b.a.com", "?@xa.com/", "/a.com:8080"])
    text = f"{scheme}://{user}{host}" + (f":{port}" if port else "")
    return "".join(rng.choice([c, c.upper()]) for c in text) + tail


def real(parts):
    scheme, host, port = parts
    return scheme, host, port or {"http": 80, "https": 443}[scheme]


def test_random_origins(monkeypatch):
    class Page:
        native = ()

    for seed in range(6000):
        rng = random.Random(seed)
        one, two = origin(rng), origin(rng)
        first, second = written(rng, one), written(rng, two)
        same = real(one) == real(two)
        where = (seed, first, second)
        assert (site_of(first) == site_of(second)) == same, where
        yes, asks = Ask(site_of(first), "Gửi", SEND, "1"), Ask(site_of(second), "Gửi", SEND, "2")
        engine = Engine(Page())
        engine.grant(yes)
        assert engine._permitted(asks) == same, where
        assert Engine(Page(), allowed=[(first, "gửi")])._permitted(asks) == same, where
        final = Ask(site_of(second), "Xóa", ALWAYS, "2")
        assert not Engine(Page(), allowed=[(second, "Xóa")])._permitted(final), where
        assert not engine._permitted(final), where


@needs_browser
def test_random_addresses_as_the_browser_reads_them(page):
    page.goto((SITE / "soat.html").as_uri())
    for seed in range(400):
        rng = random.Random(seed)
        text = list(written(rng, origin(rng)))
        for _ in range(rng.randint(0, 2)):
            text.insert(
                rng.randrange(len(text) + 1), rng.choice("\\/@:?#. \t%" + string.ascii_letters)
            )
        text = "".join(text)
        try:
            address = web_address(text)
        except ActionError:
            continue
        seen = page.evaluate(
            f"(() => {{ try {{ return new URL({address!r}).origin }} catch (e) {{ return null }} }})()"
        )
        assert seen in (None, site_of(address)), (seed, address, seen, site_of(address))


BUILD = """(() => {{
  const [n, kind, texts] = {spec}, root = document.createElement('div');
  root.id = 'list';
  const wrap = {{ div: t => `<div>${{t}} <i>B</i></div>`, deep: t => `<div><div>${{t}}</div><div><span><i>B</i></span></div></div>`,
    bare: t => `<i>B</i>`, li: t => `<li>${{t}} <i>B</i></li>`, card: t => `<div style="cursor:pointer">${{t}} <i>B</i></div>` }}[kind];
  root.innerHTML = texts.map(wrap).join('').replaceAll('<i>B</i>', '<button class="b">Xóa</button>');
  document.getElementById('list')?.remove();
  document.body.prepend(root);
  [...root.querySelectorAll('.b')].forEach((b, i) => {{ b.dataset.i = i; b.onclick = e => {{ e.stopPropagation(); note('del' + i); }}; }});
  log.length = 0; note('');
}})()"""
CHANGES = {
    "none": "0",
    "swap": "(() => { const l = document.getElementById('list'); l.append(l.firstElementChild); })()",
    "text": "(() => { const l = document.getElementById('list'); const w = document.createTreeWalker(l, 4); "
    "let t; while ((t = w.nextNode())) if (t.data.trim() && t.data !== 'Xóa') t.data = 'khác ' + t.data; })()",
    "address": "history.pushState(0, '', '#' + Math.random())",
    "redraw": "document.querySelectorAll('.b').forEach(b => { const c = b.cloneNode(true); "
    "c.onclick = () => note('del' + c.dataset.i); b.replaceWith(c); })",
    "remove": "document.querySelector('#list').firstElementChild.remove()",
}


@needs_browser
def test_random_lists(page):
    """A yes for button i presses i once and nothing else, whatever the list is made of and whatever happens to it."""
    page.goto((SITE / "soat.html").as_uri())
    done = {name: 0 for name in CHANGES}
    for seed in range(240):
        rng = random.Random(seed)
        n = rng.randint(2, 6)
        texts = [rng.choice(["Đơn A", "Đơn B", "Đơn", ""]) for _ in range(n)]
        kind = rng.choice(["div", "deep", "bare", "li", "card"])
        if kind == "bare":  # Only buttons, no text beside them.
            texts = [""] * n
        spec = f"[{n}, {kind!r}, {texts!r}]"
        page.evaluate(BUILD.format(spec=spec))
        engine, i = Engine(page), rng.randrange(n)

        def press(nth):
            step = {"click": {"css": "#list .b", "nth": nth + 1},
                    "then": {"count": {"text": "never"}, "is": 1}, "timeout": 0.02}  # fmt: skip
            return engine.run({"steps": [step], "view": False})

        def pressed():
            return page.evaluate("log.filter(Boolean).join()")

        change = rng.choice(list(CHANGES))
        done[change] += 1
        where = (seed, spec, i, change)
        assert press(i)["reason"] == "needs_permission", where
        yes = engine.asked
        engine.grant(yes)
        page.evaluate(CHANGES[change])
        there = page.evaluate("[...document.querySelectorAll('#list .b')].map(b => +b.dataset.i)")
        j = rng.randrange(len(there))
        result = press(j)
        if there[j] != i:
            assert result["reason"] == "needs_permission" and pressed() == "", (*where, j, result)
        elif not texts[i] and change != "none" and result["reason"] == "needs_permission":
            assert pressed() == "", (
                where
            )  # A row without a text is told apart by what is around it, and that changed.
        elif change in ("none", "swap", "remove"):  # Still the same button in the same row.
            assert pressed() == f"del{i}", (*where, j, result)
            assert press(j)["reason"] == "effect_unknown" and pressed() == f"del{i}", where
        elif change != "text" or texts[i]:  # Another address, another node or another text.
            assert result["reason"] == "needs_permission" and pressed() == "", (*where, j, result)
    assert all(done.values())
