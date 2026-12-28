# NgangTay

NgangTay làm trọn một việc trên trang web bằng một chuỗi bước chạy liền, tự kiểm từng bước, và hỏi bạn trước mỗi cú bấm có rủi ro. Có hai cách dùng:

- **Khuôn:** lưu một biểu mẫu thành khuôn, những lần sau chỉ đưa giá trị mới. **Không cần AI, không cần tài khoản nào.**
- **Cổng MCP:** ứng dụng AI bất kỳ có hỗ trợ MCP viết chuỗi bước, NgangTay chạy.

**Đây là bản thử nghiệm.** Hãy đọc mục [Giới hạn](#giới-hạn) trước khi dùng cho việc quan trọng. [English summary](#english) ở cuối trang.

![Khuôn điền biểu mẫu thử của Selenium rồi gửi](docs/khuon-selenium.gif)

*Khuôn `selenium-form` chạy trên Windows 11 với bản 0.7.0 và dữ liệu giả ([bản video](docs/khuon-selenium.mp4)). Chỉ quay cửa sổ trình duyệt, nên không thấy hai hộp Yes/No mà người thật đã bấm. Chạy qua chương trình quay phim, có thêm 1,2 giây chờ ở đầu và 2 giây giữ màn hình ở cuối, nên đừng dùng độ dài video làm số đo.*

## Cài đặt

Cần Python 3.11 trở lên và Chrome, Edge hoặc Chromium. Tải mã nguồn từ <https://github.com/nmtien1302/ngangtay>, mở cửa sổ lệnh trong thư mục đó rồi chạy:

```
python install.py
python scripts/smoke_test.py
```

Lệnh đầu cài mọi thứ vào `.venv` trong thư mục này, tải khoảng 85 MB và chiếm khoảng 300 đến 400 MB trên đĩa. Lệnh sau kiểm bản cài bằng trang giả ngay trên máy bạn. Nếu không có lệnh `python`, dùng `python3` (Linux, macOS) hoặc `py -3` (Windows). Gỡ: xóa thư mục này và `~/.ngangtay`.

Trên Linux, thư viện `evdev` có thể phải biên dịch khi cài. Ubuntu cần `sudo apt install build-essential python3-dev`.

## Dùng khuôn, không cần AI

Thử trước với trang giả trên máy bạn. Máy sẽ hỏi, bạn đồng ý thì biểu mẫu mới được gửi:

```
python khuon.py thu
```

Chạy một khuôn đi kèm. `httpbin`, `demoqa` và `selenium-form` là các trang công khai làm ra để thử, chỉ nên gửi dữ liệu giả; `python-docs` tìm trong tài liệu Python:

```
python khuon.py xem
python khuon.py chay httpbin --o "Customer name=Lê An" --o "Pizza Size=Medium" --nut "Submit order"
python khuon.py chay demoqa --o "Full Name=Lê An" --o "Email=an@example.com" --nut "Submit"
python khuon.py chay python-docs --o "Search=pathlib" --nut "search"
```

Tạo khuôn cho biểu mẫu của bạn:

```
python khuon.py tao dang-ky https://example.com/form --nut "Gửi" --hien "Đã nhận"
```

Máy tự đọc các ô trên trang. Bạn cho biết nút được phép bấm và một dấu hiệu thành công: `--hien` (câu sẽ hiện), `--mat` (câu sẽ mất) hoặc `--gia-tri` (trang hiện lại giá trị vừa điền). Khuôn nằm trong `~/.ngangtay/khuon`, là tệp JSON sửa tay được.

- Bỏ `--nut` thì chỉ điền, không gửi. Thêm `--xem-truoc` để xem lệnh mà không chạy.
- `--ghi thoi-gian.jsonl` ghi thời gian của từng lượt, không ghi giá trị đã điền.
- Ô không có trong khuôn, lựa chọn lạ hay trang đã đổi thì máy không chạy và nói lý do.
- Trang cần đăng nhập thì bạn tự đăng nhập một lần trong cửa sổ của NgangTay.

## Dùng với ứng dụng AI

Khai báo với ứng dụng hỗ trợ MCP. `command` là đường dẫn đầy đủ tới `ngangtay` trong `.venv/bin` (Windows: `.venv\Scripts\ngangtay.exe`):

```json
{"mcpServers": {"ngangtay": {"command": "ngangtay", "args": ["serve"]}}}
```

| Lệnh | Việc |
|---|---|
| `see` | Xem trang dưới dạng danh sách nút, ô nhập, chữ |
| `inspect` | Xem mã HTML của một phần tử |
| `read` | Đọc bảng, danh sách thành dữ liệu |
| `run` | Chạy cả chuỗi bước, qua nhiều trang, có vòng lặp theo bảng dữ liệu |

Hướng dẫn viết sẵn cho AI: [AGENTS.md](AGENTS.md), [skills/dien-bieu-mau](skills/dien-bieu-mau/SKILL.md), [skills/viet-lenh-run](skills/viet-lenh-run/SKILL.md). Thiết kế: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Hỏi quyền

Xem, đọc và điền chữ thì không hỏi. Trên web, các việc khác đều hỏi:

- **Một lần cho mỗi trang, tới hết phiên:** nút và liên kết thường; nút chỉ để gửi hoặc đăng.
- **Từng lần:** thanh toán, xóa, ghi đè, lưu, đồng ý, hủy, nút gửi biểu mẫu, nút trong hộp thoại, ô đánh dấu, danh sách chọn, tải tệp lên, phím tắt, và địa chỉ do AI mở.

Khi chạy khuôn, câu hỏi hiện trong hộp Yes/No trên Windows, và ở cửa sổ lệnh trên Linux, macOS. Khi dùng qua MCP, câu hỏi hiện trong ứng dụng AI; ứng dụng không hiện được thì trên Windows thêm `--ask dialog` sau `serve`. Hộp Yes/No chỉ nhận chuột và bỏ qua giây đầu tiên. Bấm No, để quá 120 giây hay hộp không mở được đều là từ chối.

## Tôn trọng trang web

Bạn chịu trách nhiệm về trang mình chạy. Trước khi tạo khuôn, hãy đọc điều khoản và `robots.txt` của trang, và không chạy ở nơi không cho phép công cụ tự động. Đừng dùng NgangTay để gửi hàng loạt, né giới hạn truy cập hay vượt CAPTCHA.

## Số đo

Đo trên hai trang công khai, Windows 11, 5 lượt mỗi trang cho mỗi bên, người thật bấm hộp Yes/No:

| Trung vị, giây (thấp nhất–cao nhất) | Tìm trong tài liệu Python: khuôn | Haiku 5.5 | Biểu mẫu thử của Selenium: khuôn | Haiku 5.5 |
|---|---|---|---|---|
| Tổng, từ lúc giao việc tới khi có kết quả | 7,06 (5,32–7,62) | 12,49 (11,39–19,52) | 7,92 (7,31–9,20) | 11,35 (10,93–16,19) |
| Tổng, không tính chờ người bấm | 5,46 | 9,60 | 4,20 | 8,61 |
| Máy và ứng dụng | 5,46 | 5,57 | 4,20 | 4,02 |
| AI nghĩ | 0 | 4,27 | 0 | 4,67 |
| Chờ người bấm Yes | 1,64 | 2,78 | 3,77 | 2,78 |
| Gửi đúng một lần, đúng giá trị | 5/5 | 5/5 | 5/5 | 5/5 |
| Đạt trọn bộ chấm, gồm cả chữ của trang kết quả | 5/5 | 2/5 | 5/5 | 5/5 |

Trên hai trang này, với việc lặp lại và **khuôn đã viết sẵn**, khuôn xong sớm hơn Haiku 5.5 ở cả hai trang, chủ yếu vì không phải chờ AI. Thời gian viết khuôn không nằm trong bảng. Ở 3 lượt Haiku không đạt trọn bộ chấm, việc gửi vẫn đúng; thiếu phần trả lại màn hình kết quả.

Đừng suy rộng ra việc mới hay trang khác: chỉ có hai trang, 5 lượt mỗi trang, một máy, và trang của Selenium là trang để thử. Haiku chạy trong một cuộc trò chuyện có sẵn. Số đo lấy từ hai phần trước khi gộp (ngangtay 0.6.5, khuôn 0.1.1). Từng lượt và mọi điểm khác nhau giữa hai bên: [docs/SO-DO.md](docs/SO-DO.md).

## Đã thử ở đâu

| Hệ | Bản 0.7.0 này | Các phần của nó ở bản trước |
|---|---|---|
| Linux (Ubuntu, Python 3.13, Chrome ẩn) | Cài từ đầu, `smoke_test.py`, bộ kiểm thử tự động, và một lượt khuôn `demoqa` trên trang thật. Người trả lời câu hỏi quyền là mã | Đã thử |
| Windows 11, Python 3.13 | Cài từ đầu và `smoke_test.py` 8/8, người trả lời là mã. Người thật bấm Yes thì gửi đúng; không ai bấm trong 120 giây thì tự dừng và không gửi. Bộ kiểm thử: 333 bài đạt, 25 bài bỏ qua, không bài nào hỏng | Khuôn gửi đúng 3/3 lượt trên httpbin và 10/10 lượt trên hai trang ở mục Số đo, người thật bấm hộp (ngangtay 0.6.5) |
| macOS | **Chưa thử** | Chưa thử |
| Linux Wayland | Chưa hỗ trợ | Chưa hỗ trợ |

## Giới hạn

- **Khuôn** chỉ dùng cho một biểu mẫu trên một trang. Chưa tải tệp, chưa đi nhiều bước, chưa lặp theo bảng. Ô chọn giờ chưa điền được; ô chọn ngày chưa thử.
- `khuon chay` cũng nhận một câu tự nhiên thay cho `--o`. Phần này đang thử nghiệm: máy từ chối nhiều câu, và có thể điền sai khi giá trị không đặt trong nháy đơn. Nên dùng `--o`.
- **Hộp Yes/No không biết ai đang bấm.** AI có công cụ khác để điều khiển chuột hoặc chạy lệnh trên máy thì bấm được nó. NgangTay chỉ chặn đường đi qua chính nó.
- Máy xếp loại nút theo tên, chữ quanh nút và địa chỉ liên kết. Nút có tên vô hại mà làm việc khác có thể lọt, sau khi bạn đã đồng ý cho trang đó.
- Qua MCP, nút như "Lưu", "Đăng ký", "OK" không bắt buộc có điều kiện kiểm kết quả. Thiếu nó, `run` có thể báo xong dù trang chưa lưu.
- `serve --pixels`, `serve --computer local` và ứng dụng Windows (`--computer windows`) là phần cũ hoặc ít được thử. Hai chế độ đầu nằm ngoài cổng hỏi quyền này.
- Trên Linux, ứng dụng AI phải truyền `DISPLAY` cho NgangTay thì trình duyệt mới mở được.

## English

NgangTay runs a whole browser task as one checked chain of steps and asks you before every risky press. Save a web form as a template and replay it with new values, with no AI and no account: `python khuon.py thu` shows it on a local page. Or connect any MCP app with `ngangtay serve`, and let the AI write the chain. This is an experimental release. Version 0.7.0 was tested on Linux and, more briefly, on Windows 11; macOS is untested. Respect the terms and robots rules of the sites you use.

## Giấy phép

[MIT](LICENSE). Các thư viện phụ thuộc được tải từ PyPI khi cài và giữ giấy phép riêng của chúng; `pynput` và `python-xlib` dùng LGPL. Kho này không chép mã của chúng.
