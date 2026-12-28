---
name: dien-bieu-mau
description: Điền lại một biểu mẫu web đã có khuôn bằng lệnh khuon, không gọi AI ở mỗi bước. Dùng khi người dùng cần nhập nhiều lần vào cùng một biểu mẫu, hoặc muốn tạo khuôn cho một biểu mẫu mới.
---

# Điền biểu mẫu bằng khuôn

Các lệnh dưới đây chạy trong thư mục NgangTay đã cài. Khi `.venv` đang bật, `khuon` thay được cho `python khuon.py`.

1. Xem khuôn đã có và các ô của nó:

   ```
   python khuon.py xem
   python khuon.py xem httpbin
   ```

2. Chưa có thì tạo. Dấu hiệu thành công là một trong ba: `--hien` (câu sẽ hiện), `--mat` (câu sẽ mất), `--gia-tri` (trang hiện lại giá trị vừa điền). Hỏi người dùng nếu không biết chắc.

   ```
   python khuon.py tao dang-ky https://example.com/form --nut "Gửi" --hien "Đã nhận"
   ```

3. Chạy. Mỗi ô là một `--o`. Bỏ `--nut` thì chỉ điền, không gửi. Thêm `--xem-truoc` để xem lệnh mà không chạy.

   ```
   python khuon.py chay httpbin --o "Customer name=Lê An" --o "Telephone=0900000000" --nut "Submit order"
   ```

## Quy tắc

- Người dùng tự trả lời câu hỏi quyền. Không bấm thay, không tìm cách bỏ qua.
- Mã thoát 0: xong. 1: đã dừng giữa chừng, đọc lý do. 2: không chạy vì không chắc, trang chưa bị đụng tới.
- Khi máy báo "đã bấm nhưng chưa thấy dấu hiệu thành công", không chạy lại. Nhờ người dùng nhìn trang trước, vì biểu mẫu có thể đã được gửi.
- Không điền mật khẩu, mã OTP hay số thẻ.
- Chỉ chạy trên trang mà điều khoản và `robots.txt` cho phép.
