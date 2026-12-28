# Số đo: khuôn và Haiku 5.5 trên hai trang công khai

Đo ngày 28/12/2026 trên một máy tính xách tay Windows 11, mỗi trang 5 lượt cho mỗi bên, cùng dữ liệu giả. Người thật bấm hộp Yes/No. Đo với ngangtay 0.6.5 và bản khuôn 0.1.1, là hai phần được gộp thành 0.7.0; bản 0.7.0 chưa được đo lại.

| Trung vị, giây (thấp nhất–cao nhất) | Tìm trong tài liệu Python: khuôn | Haiku 5.5 | Biểu mẫu thử của Selenium: khuôn | Haiku 5.5 |
|---|---|---|---|---|
| Tổng, từ lúc giao việc tới khi có kết quả | 7,06 (5,32–7,62) | 12,49 (11,39–19,52) | 7,92 (7,31–9,20) | 11,35 (10,93–16,19) |
| Tổng, không tính chờ người bấm | 5,46 | 9,60 | 4,20 | 8,61 |
| Máy và ứng dụng | 5,46 | 5,57 | 4,20 | 4,02 |
| AI nghĩ | 0 | 4,27 | 0 | 4,67 |
| Chờ người bấm Yes | 1,64 | 2,78 | 3,77 | 2,78 |
| Gửi đúng một lần, đúng giá trị | 5/5 | 5/5 | 5/5 | 5/5 |
| Đạt trọn bộ chấm, gồm cả chữ của trang kết quả | 5/5 | 2/5 | 5/5 | 5/5 |

Trung vị được tính riêng cho từng dòng, nên các dòng không cộng lại thành tổng.

## Vì sao khác nhau

Phần máy chạy của hai bên gần bằng nhau. Khuôn xong sớm hơn chủ yếu vì không có lượt AI nào; Haiku cần 4 lượt gọi AI mỗi lần (lượt đầu ở trang Selenium là 5). Trong 10 lượt, Haiku viết ra 6.959 token, khuôn là 0.

## Kết quả này không nói gì về

- **Việc mới.** Khuôn phải được viết trước, và thời gian viết khuôn không nằm trong bảng. Việc chỉ làm một lần thì khuôn không có lợi thế đã đo được.
- **Trang khác, máy khác, AI khác.** Chỉ có hai trang, 5 lượt mỗi trang, một máy, một buổi. Trang của Selenium là trang làm ra để thử tự động hóa.

## Những điểm hai bên không giống nhau

1. Ở trang Python, Haiku không trả màn hình kết quả trong 3 lượt dù đề yêu cầu, nên bộ chấm tính là không đạt. Lịch sử trình duyệt cho thấy 3 lượt đó vẫn gửi đúng từ khóa, đúng một lần. Vì vậy bảng ghi cả hai cách tính: 10/10 và 7/10.
2. Ở trang Selenium, Haiku cũng không trả màn hình. Bộ chấm dùng chữ mà công cụ đã xác nhận có trên trang.
3. Haiku chạy trong một cuộc trò chuyện có sẵn của ứng dụng, đã quen công cụ, và cũng điều khiển trang qua NgangTay. Phiên mới có thể cho số khác.
4. Khuôn khởi động chương trình và mở trình duyệt mới ở mỗi lượt. Haiku giữ một trình duyệt mở suốt, nhưng chịu độ trễ của ứng dụng.
5. "AI nghĩ" gồm cả đường mạng. Không tách được.
6. Khuôn mở thẳng địa chỉ nên không hỏi quyền mở trang, còn Haiku phải hỏi. Mỗi lượt khuôn có 1 hộp ở trang Python và 2 hộp ở trang Selenium; Haiku có 2 hộp, riêng lượt đầu ở trang Selenium là 3.
7. Giờ của Haiku tính từ lúc ứng dụng gửi yêu cầu AI đầu tiên của lượt. Giờ của khuôn tính từ lúc gọi lệnh tới ngay trước khi đóng trình duyệt.

Bộ chấm được viết trước khi chạy và không sửa sau đó. Nó được thử bằng ba tệp cố tình sai (đáp án sai từ khóa, đáp án sai lựa chọn, kết quả bị sửa) và báo sai ở cả ba.

## Từng lượt

| Trang | Bên | Lượt | Tổng | Máy và ứng dụng | AI nghĩ | Chờ bấm Yes |
|---|---|---|---|---|---|---|
| python-docs | khuôn | 1 | 5,32 | 3,77 | 0 | 1,55 |
| python-docs | khuôn | 2 | 6,83 | 5,12 | 0 | 1,71 |
| python-docs | khuôn | 3 | 7,06 | 5,74 | 0 | 1,32 |
| python-docs | khuôn | 4 | 7,33 | 5,46 | 0 | 1,86 |
| python-docs | khuôn | 5 | 7,62 | 5,98 | 0 | 1,64 |
| python-docs | Haiku 5.5 | 1 | 19,52 | 9,85 | 5,17 | 4,50 |
| python-docs | Haiku 5.5 | 2 | 11,39 | 4,59 | 4,27 | 2,52 |
| python-docs | Haiku 5.5 | 3 | 12,03 | 5,33 | 4,07 | 2,64 |
| python-docs | Haiku 5.5 | 4 | 12,49 | 5,57 | 4,03 | 2,88 |
| python-docs | Haiku 5.5 | 5 | 13,05 | 5,86 | 4,42 | 2,78 |
| selenium-form | khuôn | 1 | 7,31 | 4,45 | 0 | 2,86 |
| selenium-form | khuôn | 2 | 7,65 | 4,08 | 0 | 3,56 |
| selenium-form | khuôn | 3 | 7,92 | 4,07 | 0 | 3,85 |
| selenium-form | khuôn | 4 | 9,20 | 4,20 | 0 | 5,00 |
| selenium-form | khuôn | 5 | 8,05 | 4,28 | 0 | 3,77 |
| selenium-form | Haiku 5.5 | 1 | 16,19 | 4,49 | 7,51 | 4,19 |
| selenium-form | Haiku 5.5 | 2 | 11,19 | 3,04 | 5,57 | 2,58 |
| selenium-form | Haiku 5.5 | 3 | 11,59 | 4,15 | 4,67 | 2,78 |
| selenium-form | Haiku 5.5 | 4 | 10,93 | 3,97 | 4,28 | 2,68 |
| selenium-form | Haiku 5.5 | 5 | 11,35 | 4,02 | 4,44 | 2,88 |
