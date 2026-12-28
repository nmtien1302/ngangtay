"""How much of the person's yes an action needs.

On a web page everything is asked about, except reading, `fill` in a text field and the few keys that only move or
type (they never come here). What is asked about falls in three tiers. None of them covers another:
- ORDINARY: a button or link that nothing speaks against (`ordinary`), and the lettered answers of a question, whatever
  the answer says (`is_answer`). Once per origin and session.
- SEND: sending, posting, handing in, when the control says that and nothing else. Once per origin and session.
- ALWAYS: all the rest, known or not, and every button of a dialog. Each time, for one press of one control.
A Windows app says itself which actions are final (`adapters.uia.apps`), and only those are asked about.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, NamedTuple
from urllib.parse import unquote, urlsplit

from ..execution.values import norm
from .words import (
    COMMITS,
    FINAL_WORDS,
    HARMLESS,
    MONEY,
    PAY,
    PERMANENT,
    RISKY_ADDRESS,
    SEND_FILLER,
    SEND_WORDS,
    UNCLEAR,
)

ORDINARY, SEND, ALWAYS = "ordinary", "send", "always"
PRESSED = {"button", "link", "tab", "menuitem", "treeitem"}
BOXES = {"checkbox", "radio"}
APPS = re.compile(r"\s*(notepad|explorer|settings):", re.IGNORECASE)
"""Addresses that open a Windows app. `adapters.uia.apps` decides what they may open."""
PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class Ask:
    """What the person is asked for. The gate makes it, and only this very object opens the gate:
    nothing that the model writes can turn into one."""

    site: str
    """The exact origin of a web page (scheme, host and port), or the name of a Windows app."""
    name: str
    tier: str
    target: str = ""
    """Which control exactly: on a page, the element itself, the address it is on, where it leads and the text of its
    row and dialog. When any of these changes, a yes no longer fits."""
    near: str = field(default="", compare=False)
    """What the control belongs to, for the person to read: its row or the dialog around it."""
    leads: str = field(default="", compare=False)
    """The address of a link."""
    final: bool = field(default=True, compare=False)
    """It is known, or must be feared, that this can't be undone. Then "then" is required."""
    again: bool = field(default=False, compare=False)
    """It was pressed once already, and what came of it is not known."""

    @property
    def key(self) -> tuple[str, str]:
        return self.site, plain(self.name).lower()


class Verdict(NamedTuple):
    name: str
    tier: str | None
    final: bool


def plain(text: Any) -> str:
    """The text as a person sees it: without the invisible characters that could split a word."""
    text = unicodedata.normalize("NFKC", "" if text is None else str(text))
    return norm(
        "".join(
            c if unicodedata.category(c) not in ("Cf", "Cc") or c.isspace() else "" for c in text
        )
    )


def tier_of(words: str) -> str | None:
    """What the words say: the tier, or None when they say nothing known. The stricter of two meanings counts."""
    words = plain(words)
    if any(kind.search(words) for kind in FINAL_WORDS):
        return ALWAYS
    if SEND_WORDS.search(words):
        return ALWAYS if MONEY.search(words) else SEND
    return ALWAYS if UNCLEAR.search(words) else None


CROSSES = "×✕✖✗✘❌🗑"  # Drawn on buttons that close, cancel or delete.


def only_sends(words: str) -> bool:
    """Do the words speak of sending, and of nothing else? "Gửi và hủy tài khoản" does not."""
    words = plain(words)
    left = SEND_FILLER.sub(" ", SEND_WORDS.sub(" ", words))
    return tier_of(words) == SEND and not any(c.isalnum() or c in CROSSES for c in left)


LETTERED = re.compile(r"[A-H](?!\w)")
COMMAND = 3
"""Up to this many words, "A. Xóa đề thi" reads as a command and not as the answer to a question."""


def is_answer(about: dict[str, Any], name: str) -> bool:
    """Is this answer A, B, C or D of a question? The page says so by how the list is built (`choice` in page.js), never by
    what the answer says. Where the letter is part of the button's own text, that text may not pay or read as a command."""
    letter = LETTERED.match(name)
    if about.get("role") not in PRESSED or not about.get("choice") or not letter:
        return False
    if about["choice"] == "mark":
        return True
    says = name[letter.end() :]
    if name.endswith("...") or any(kind.search(says) for kind in (PAY, MONEY, PERMANENT)):
        return False
    settles = tier_of(says) is not None or COMMITS.search(says)
    return not settles or len(re.findall(r"\w+", says)) > COMMAND


def ordinary(about: dict[str, Any], words: str, answer: bool = False) -> bool:
    """Is this a button or link that moves around in a site or works on a draft, as far as anyone can tell? Every sign of
    a form, a question, money, deleting or settling something says no, and so does what can't be read. For an answer of a
    question, its own text and row are no such sign. All the others count as for any button."""
    leads = str(about.get("leads") or "")
    if about.get("role") not in PRESSED or any(about.get(k) for k in ("commits", "popup", "enter")):
        return False
    if leads and site_of(leads) != about["site"]:  # Another site, a mail, a script.
        return False
    row = about.get("row") or ""
    if answer:
        words = row = ""
    elif not any(c.isalnum() for c in words) or any(c in CROSSES for c in words):
        return False
    if tier_of(words) is not None:
        return False
    address = "" if not leads else " ".join(urlsplit(leads)[2:])
    signs = [words, re.sub(r"[\W_]+", " ", unquote(address)), re.sub(r"[\W_]+", " ", str(about.get("hint") or ""))]  # fmt: skip
    if any(kind.search(plain(sign)) for sign in signs for kind in (*FINAL_WORDS, COMMITS)):
        return False
    around = plain(f"{words} {row} {about.get('said') or ''}")
    return not any(kind.search(around) for kind in (*FINAL_WORDS, MONEY))


def judge(about: dict[str, Any]) -> Verdict:
    """The name to show, the tier (None: not asked about), and whether the result must be proven with "then".
    `about` is what the surface says about the control."""
    name, shown = plain(about.get("name")), plain(about.get("text"))
    if (
        about.get("final") is not None
    ):  # A Windows app knows what the control does, whatever its name says.
        final = bool(about["final"])
        return Verdict(name or "a control without a name", ALWAYS if final else None, final)
    if about.get("address"):
        return Verdict(name, ALWAYS, bool(RISKY_ADDRESS.search(unquote(name))))
    if about.get("does"):
        return Verdict(plain(about["does"]), ALWAYS, False)
    if about.get("opaque"):
        return Verdict(
            f"{name} (a part of the page that belongs to another site)".strip(), ALWAYS, True
        )
    if not (name or shown):
        return Verdict(f"a control without a name ({plain(about.get('hint'))})", ALWAYS, True)
    words = f"{name} {shown}"
    answer = is_answer(about, name)
    known = None if answer else tier_of(words)
    if shown and (
        known != tier_of(name) or not name or about.get("enter")
    ):  # Its label says less than what is drawn on it.
        name = f"{name} [{shown[:80]}]".strip()
    around = plain(about.get("said"))
    warns = any(kind.search(around) for kind in (*FINAL_WORDS, MONEY))
    # "OK" under "Delete the order?" deletes. "Cancel" there is asked about too, but needs no "then".
    feared = (warns and not HARMLESS.fullmatch(name)) or bool(
        RISKY_ADDRESS.search(unquote(str(about.get("leads") or "")))
    )
    if about.get("enter"):  # Enter in a box of its own is how a chat sends.
        words = shown or "send"
        feared = feared or known == ALWAYS
        known = known or SEND
    final = feared or known is not None
    if not feared and not about.get("dialog"):
        if not answer and only_sends(words) and about.get("role") not in BOXES:
            return Verdict(name, SEND, final)
        if ordinary(about, words, answer):
            return Verdict(name, ORDINARY, final)
    return Verdict(name, ALWAYS, final)


def site_of(address: str) -> str:
    """The origin of an address. What has none, such as a file, is a site of its own."""
    try:
        parts = urlsplit(address.strip())
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return address
    scheme = parts.scheme.lower()
    if scheme not in PORTS or not host:
        return address.split("?")[0].split("#")[0]
    host = f"[{host}]" if ":" in host else host
    return f"{scheme}://{host}" + (f":{port}" if port not in (None, PORTS[scheme]) else "")


def about_address(address: str) -> dict[str, Any]:
    """An address can act as a link can, so opening one is asked about as well."""
    if APPS.match(address):
        return {"name": address, "site": address.split(":")[0].strip().lower(), "final": False}
    return {"name": address, "site": site_of(address), "target": address, "address": True}
