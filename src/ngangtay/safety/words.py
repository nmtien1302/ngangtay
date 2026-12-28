"""The words that mark a control as one that may not be undoable, and what the model is told about it."""

from __future__ import annotations

import re

PAY = re.compile(
    r"thanh toán|trả tiền|nạp tiền|rút tiền|chuyển tiền|gửi tiền|chuyển khoản|đặt hàng|đặt mua|\bmua\b|\bpay|"
    r"check ?out|\bbuy\b|purchase|transfer|send money|place order", re.IGNORECASE)  # fmt: skip
DELETE = re.compile(r"xóa|xoá|delete|remove|erase|(vào|dọn|đổ|làm trống) thùng rác|(to|empty) (the )?(trash|bin|recycle)",
                    re.IGNORECASE)  # fmt: skip
OVERWRITE = re.compile(r"ghi đè|thay thế|overwrit|\breplace\b", re.IGNORECASE)
MONEY = re.compile(r"[$€£₫]\s?\d|\d\s?([$€£₫]|(vnd|vnđ|usd|eur)\b)|(\d{4}|[.,]\d{3})\s?(đ|đồng)\b", re.IGNORECASE)  # fmt: skip
"""An amount of money. "0,5 đ" is not one: that is how points are written in a test."""
SEND_WORDS = re.compile(
    r"xuất bản|phát hành|publish|gửi|send|nộp bài|submit|chia sẻ|\bshare|\bđăng(?! nhập| ký| kí| xuất)|\bpost\b|"
    r"giao bài|\bassign|phát đề", re.IGNORECASE)  # fmt: skip
SEND_FILLER = re.compile(
    r"\b(bài( viết| làm| thi)?|câu trả lời|tin( nhắn)?|thư|đề( thi)?|bình luận|trả lời|xác nhận|ngay|này|đi|"
    r"messages?|e?-?mails?|repl(y|ies)|comments?|answers?|confirm|now|this|it)\b", re.IGNORECASE)  # fmt: skip
"""What may stand beside a word for sending. Any other word makes the button one that is asked about every time."""
UNCLEAR = re.compile(
    r"đăng xuất|log ?out|sign ?out|hủy đăng ký|unsubscribe|xác nhận|confirm|hoàn tất|hoàn thành|finish",
    re.IGNORECASE,
)
"""Names of controls that often can't be undone, by kind; `tiers.tier_of` puts them together.
A list of words can't know every such control; it is a floor, not a proof that an unlisted control is harmless."""
HARMLESS = re.compile(r"cancel|close|no|back|hủy|huỷ|hủy bỏ|đóng|không|quay lại|not now|để sau|[×✕]", re.IGNORECASE)  # fmt: skip
"""The buttons of a dialog that leave things as they are."""
COMMITS = re.compile(
    r"\b(lưu|save|áp dụng|apply|cập nhật|update|đồng ý|chấp nhận|accept|agree|approve|(phê )?duyệt|từ chối|reject|decline|ok|okay|"
    r"yes|subscribe|subscription|đăng (ký|kí|nhập)|register|sign ?(up|in)|log ?in|reset|đặt (lại|lịch|chỗ|phòng|vé|cọc)|discard|gỡ|bỏ|"
    r"archive|lưu trữ|clear|làm trống|hủy|huỷ|cancel|revoke|thu hồi|disable|vô hiệu( hóa)?|deactivate|block|chặn|ban|merge|deploy|"
    r"install|uninstall|run|execute|import|restore|khôi phục|invite|mời|end|kết thúc|stop|dừng|start|bắt đầu|join|tham gia|enroll|"
    r"ghi danh|undo|hoàn tác|trash|thùng rác|danger|destructive|destroy|purge|drop|order|book|donate|ủng hộ|quyên góp|withdraw|deposit|"
    r"authorize|allow|cho phép|cấp quyền|grant|giỏ hàng|cart|basket|billing|upgrade|nâng cấp|price|giá|wallet|ví(?! dụ)|số dư|balance|"
    r"giao dịch|transaction|refund|hoàn tiền|vote|bình chọn|transfer|checkout|logout|signout)\b|"
    r"^có\b|\b(vnd|vnđ|usd|eur)\s?\d", re.IGNORECASE)  # fmt: skip
"""Words of controls that settle something: they save, agree, cancel, book or spend. A yes for a site's ordinary buttons does
not cover them. A floor, like the lists above."""
SELECT_ALL = re.compile(r"\b(select|check|tick|mark|toggle)\s+(all|everything)\b|chọn\s+(tất\s+cả|hết|toàn\s+bộ)|"
                        r"đánh\s+dấu\s+(tất\s+cả|hết)|tích\s+(tất\s+cả|hết)", re.IGNORECASE)  # fmt: skip
"""A control that selects every row of a list, also rows the program never read."""
RISKY_ADDRESS = re.compile(
    r"delete|remove|destroy|purge|log[-_ ]?out|sign[-_ ]?out|unsubscribe|checkout|\bpay|transfer|xóa|xoá",
    re.IGNORECASE,
)
"""An address can act too: opening a link that deletes or logs out does the same as pressing it. Fewer words than for
controls, because addresses are also how a program moves around."""
ON_SELECTED = re.compile(r"\bselected\b|đã chọn|được chọn|đang chọn", re.IGNORECASE)
"""A control that acts on whatever rows are selected at that moment."""
PERMANENT = re.compile(r"permanent|cannot be undone|can't be undone|can not be undone|irreversibl|vĩnh viễn|không thể hoàn tác|"
                       r"không thể khôi phục|không thể phục hồi", re.IGNORECASE)  # fmt: skip
FINAL_WORDS = (PAY, DELETE, OVERWRITE, PERMANENT)
"""What is asked about every time."""
HIDDEN = re.compile(
    r"hidden|not visible|unpublished|not published|draft|private|\bẩn\b|nháp|chưa (xuất bản|phát hành|công bố|đăng)|riêng tư",
    re.IGNORECASE,
)
NOT_HIDDEN = re.compile(
    r"(\bnot|no longer|isn't|không( còn)?|hết)\s+(hidden|draft|private|ẩn|nháp)", re.IGNORECASE
)
SHOWN = re.compile(
    r"visible|published|public|hiển thị|đã (xuất bản|phát hành|công bố|đăng)|công khai|đang mở",
    re.IGNORECASE,
)
NO_ATTEMPTS = re.compile(
    r"no attempts|not attempted|never attempted|chưa có lượt|chưa ai làm|không có lượt",
    re.IGNORECASE,
)
WHY_PERMISSION = ('The person has not allowed this. "approved" in a program is only your '
                  "proposal: a program can't give itself permission. ")  # fmt: skip
WHY_SEND = WHY_PERMISSION + ("Do what else can be done first, then ask the person. A yes covers sending and posting on this site or app for the "
                             "rest of the session, and nothing else.")  # fmt: skip
WHY_ORDINARY = WHY_PERMISSION + ("A yes covers the ordinary buttons and links of this site (exact origin) for the rest of the session. It does not "
                                 "cover sending, dialogs, forms, or what pays, deletes, overwrites, saves or agrees.")  # fmt: skip
WHY_ALWAYS = WHY_PERMISSION + ("This one is asked about every time. A yes is good for one press of this very control, in the next run only, so make that press the next "
                               "thing you do.")  # fmt: skip
WHY_THEN = ('A control that may not be undoable needs "then": one condition, written as for "expect", that becomes true only when '
            "the press worked. It is checked right after the press, before anything else runs.")  # fmt: skip
WHY_PICK = ('This would select every row, also rows the program never named. Use "pick" with the identifiers of the rows you want: '
            "it selects exactly those and reads the list back.")  # fmt: skip
WHY_UNKNOWN = ('The control was pressed once, and what "then" describes did not show in time. The result is not known (chưa xác định kết quả): '
               "it may or may not have happened. No program presses this control again in this session until the person has decided. "
               "Look at the page with see or read, and tell the person what you find.")  # fmt: skip
WHY_UNKNOWN_ADDRESS = ("This address may do something that can't be undone. It was sent off once and did not open as expected, so whether "
                       "the server acted on it is not known (chưa xác định kết quả). It is not opened again in this session until the "
                       "person has decided. Look at the page with see or read, and tell the person what you find.")  # fmt: skip
