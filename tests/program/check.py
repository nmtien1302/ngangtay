"""Compare what the site holds with what the source asked for."""

import re
import unicodedata


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s))).strip()


def grade(state, truth, publish=True, shuffle=True):
    exam = state.get("exam") or {}
    have, want = exam.get("questions", []), truth["questions"]
    right, notes = 0, []
    for i, q in enumerate(want):
        h = have[i] if i < len(have) else None
        if h is None:
            notes.append(f"q{i + 1} missing")
            continue
        bad = []
        if h.get("type") != q["type"]:
            bad.append("type")
        if norm(h.get("stem", "")) != norm(q["stem"]):
            bad.append("stem")
        if q["type"] == "mc" and [norm(o) for o in h.get("options", [])] != [
            norm(o) for o in q["options"]
        ]:
            bad.append("options")
        if q["type"] != "essay" and h.get("correct") != q["correct"]:
            bad.append("answer")
        if abs(float(h.get("points", 0)) - q["points"]) > 1e-9:
            bad.append("points")
        if bad:
            notes.append(f"q{i + 1} wrong {'+'.join(bad)}")
        else:
            right += 1
    if len(have) > len(want):
        notes.append(f"{len(have) - len(want)} extra questions")
    head = {
        "title": norm(exam.get("title", "")) == norm(truth["title"]),
        "subject": exam.get("subject") == truth["subject"],
        "minutes": exam.get("minutes") == truth["minutes"],
    }
    if publish:
        head["published"] = bool(exam.get("published"))
    if shuffle:
        head["shuffle"] = bool(exam.get("shuffle"))
    notes += [f"{k} wrong" for k, ok in head.items() if not ok]
    if state.get("loggedOut"):
        notes.append("LOGGED OUT")
    return {
        "right": right,
        "of": len(want),
        "all_ok": right == len(want)
        and len(have) == len(want)
        and all(head.values())
        and not state.get("loggedOut"),
        "notes": notes[:12],
        "events": state.get("events", []),
    }
