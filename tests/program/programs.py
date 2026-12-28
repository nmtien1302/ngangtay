"""Programs that a model could write after a first look at each site. Used to test the engine itself."""


def rows_for(questions):
    """The table a model would build from the source: one row per question, with comparable fields."""
    rows = []
    for q in questions:
        mc = q["type"] == "mc"
        rows.append(
            {
                "type": q["type"],
                "stem": q["stem"],
                "options": q["options"] if mc else [],
                "ci": q["correct"] if mc else -1,
                "ci1": q["correct"] + 1 if mc else 0,
                "ans": "" if mc else ("Đúng" if q["correct"] else "Sai"),
                "points": q["points"],
                "pts": str(q["points"]).replace(".", ",") + " đ",
            }
        )
    return rows


def written_out(steps, row):
    """The steps for one row. The model chooses between two kinds of question while it writes, not the engine."""
    out = []
    for step in steps:
        if "if" in step:
            out += step["then" if row["type"] == "tf" else "else"]
        else:
            out.append(step)
    return [{"each": [row], "as": "q", "do": out}]


A_ROW = [
    {"click": {"role": "button", "name": "Thêm câu hỏi"}},
    {
        "if": "tf",
        "then": [
            {"select": {"label": "Loại câu hỏi"}, "option": "Đúng/Sai"},
            {"fill": {"label": "Nội dung câu hỏi"}, "text": "$q.stem"},
            {"check": {"role": "radio", "name": "$q.ans", "exact": True}},
        ],
        "else": [
            {"fill": {"label": "Nội dung câu hỏi"}, "text": "$q.stem"},
            {
                "each": "$q.options",
                "as": "o",
                "do": [{"fill": {"label": "Đáp án $o_letter"}, "text": "$o"}],
            },
            {"check": {"role": "radio", "name": "Đúng", "nth": "$q.ci1"}},
        ],
    },
    {"fill": {"label": "Điểm"}, "text": "$q.points"},
    {"click": {"role": "button", "name": "Lưu câu hỏi"}},
]


def program_a(rows, title, subject, minutes, publish=True, head=True):
    steps = []
    if head:
        steps += [
            {"click": {"role": "button", "name": "Tạo đề mới"}},
            {"fill": {"label": "Tên đề"}, "text": title},
            {"select": {"label": "Môn học"}, "option": subject},
            {"fill": {"label": "Thời gian làm bài (phút)"}, "text": str(minutes)},
            {"click": {"role": "button", "name": "Tiếp tục"}},
        ]
    for row in rows:
        steps += written_out(A_ROW, row)
    if publish:
        steps += [
            {
                "click": {"role": "button", "name": "Xuất bản", "exact": True},
                "then": {"visible": {"role": "button", "name": "Xác nhận xuất bản"}},
            },
            {"check": {"label": "Xáo trộn câu hỏi"}},
            {
                "click": {"role": "button", "name": "Xác nhận xuất bản"},
                "then": {"page_has": "Đề đã được xuất bản"},
            },
            {"expect": {"page_has": "Đề đã được xuất bản"}},
        ]
    return {
        "steps": steps,
        "view": False,
        "approved": ["Xuất bản", "Xác nhận xuất bản"] if publish else [],
    }


B_ROW = [
    {"click": {"role": "button", "name": "＋ Câu mới"}},
    {
        "if": "tf",
        "then": [
            {"click": {"role": "button", "name": "Đúng – Sai"}},
            {"fill": {"label": "Nhập câu hỏi…"}, "text": "$q.stem"},
            {"click": {"css": ".card.editing .choice .mark", "nth": "$q.tfn"}},
        ],
        "else": [
            {"fill": {"label": "Nhập câu hỏi…"}, "text": "$q.stem"},
            {"click": {"role": "button", "name": "＋ Thêm phương án"}},
            {"click": {"role": "button", "name": "＋ Thêm phương án"}},
            {
                "each": "$q.options",
                "as": "o",
                "do": [{"fill": {"label": "Phương án $o_n"}, "text": "$o"}],
            },
            {"click": {"css": ".card.editing .choice .mark", "nth": "$q.ci1"}},
        ],
    },
    {"click": {"css": ".card.editing .row .dd-cur"}},
    {"click": {"css": ".dd-item", "text": "$q.pts", "exact": True}},
    {"click": {"role": "button", "name": "Xong"}},
    {"expect": {"gone": {"css": ".card.editing"}}},  # Saved. Until then the site ignores "Câu mới".
]


def program_b(rows, title, subject, minutes, publish=True):
    for r in rows:
        r["tfn"] = 1 if r["ans"] == "Đúng" else 2
        if r["type"] == "tf":
            r["options"], r["ci"] = ["Đúng"] if r["ans"] == "Đúng" else ["Sai"], 0
    steps = [
        {"click": {"role": "button", "name": "＋ Bài kiểm tra"}},
        {"fill": {"label": "Tiêu đề bài kiểm tra"}, "text": title},
        {"click": {"css": ".dd-cur"}},
        {"click": {"css": ".dd-item", "text": subject, "exact": True}},
        {"fill": {"label": "Số phút"}, "text": str(minutes)},
        {"click": {"role": "button", "name": "Bắt đầu soạn"}},
    ]
    for row in rows:
        steps += written_out(B_ROW, row)
    if publish:
        steps += [
            {
                "click": {"role": "button", "name": "Hoàn tất"},
                "then": {"visible": {"role": "button", "name": "Phát hành", "exact": True}},
            },
            {"click": {"css": ".sheet .mark"}},
            {
                "click": {"role": "button", "name": "Phát hành", "exact": True},
                "then": {"page_has": "đã phát hành"},
            },
            {"expect": {"page_has": "đã phát hành"}},
        ]
    return {
        "steps": steps,
        "view": False,
        "approved": ["Hoàn tất", "Phát hành"] if publish else [],
    }
