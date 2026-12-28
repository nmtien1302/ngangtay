# Hướng dẫn cho AI làm việc trong kho mã này

Dùng cho mọi công cụ AI đọc được tệp này. Mọi lệnh là Python, chạy như nhau trên Windows, Linux và macOS. Nếu máy không có lệnh `python`, dùng `python3` hoặc `py -3`.

## Các lệnh

| Việc | Lệnh |
|---|---|
| Cài vào `.venv` | `python install.py` |
| Chứng minh bản cài chạy được | `python scripts/smoke_test.py` |
| Kiểm tài liệu | `python scripts/check_docs.py` |
| Rà trước khi đăng | `python scripts/pre_release_check.py` |
| Chứng minh script rà bắt được lỗi | `python scripts/pre_release_check.py --self-test` |
| Bộ kiểm thử | cài `pip install -e ".[dev]"` trong `.venv`, rồi `pytest -m "not desktop"` |

## Bản đồ mã

- `src/ngangtay/planning/program_server.py`: cổng MCP với bốn lệnh `see`, `inspect`, `read`, `run`. Cú pháp `run` nằm ở `manual.md` cùng thư mục.
- `src/ngangtay/execution/`: chạy từng bước. `src/ngangtay/safety/`: cổng quyền.
- `src/ngangtay/khuon/`: chạy lại biểu mẫu theo khuôn, không gọi AI. Khuôn đi kèm ở `mau/`.
- `skills/`: hướng dẫn cho AI khi dùng NgangTay. Thiết kế chi tiết: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quy tắc

- Không thêm đường nào bỏ qua cổng quyền: không cờ "luôn đồng ý", không biến môi trường, không câu trả lời mặc định là có. Trong bài thử, người trả lời giả chỉ được thay bằng mã của bài thử.
- Nút đã bấm mà chưa rõ kết quả thì không tự bấm lại.
- Không chắc thì dừng và nói lý do, không đoán.
- Phần chạy khuôn không được phụ thuộc vào một AI hay một tài khoản nào.
- Không ghi vào kho: khóa, mật khẩu, đường dẫn hay tên của một máy cụ thể, địa chỉ thư thật, địa chỉ IP thật. Ví dụ dùng `example.com`.
- Số đo chỉ được ghi khi có log gốc, kèm số lượt, máy và phiên bản. Không so nhanh chậm khi chưa có số.
- Thử trên trang thật thì đọc điều khoản và `robots.txt` trước, và chỉ dùng dữ liệu giả.
