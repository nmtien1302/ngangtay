# Kiến trúc NgangTay

## Khuôn (từ bản 0.7)

```
khuon/__main__.py ──> khuon/ghep.py ──────────> khuon/chay.py ──> execution/program.py ──> trình duyệt
(lệnh khuon)          (khuôn + giá trị -> run)   (hỏi người dùng khi cổng quyền dừng)
```

- Khuôn là tệp JSON: `dia_chi`, `o` (ô và cách điền), `goi` (tên gọi khác), `nut` (nút được phép dùng và dấu hiệu thành công), `cau_bao`, `cho`. Tìm ở `--kho`, rồi `~/.ngangtay/khuon`, rồi `khuon/mau` đi kèm gói.
- `ghep.py` chỉ dùng thư viện chuẩn và không chạm vào trang. Không chắc thì báo `KhongChac`, trước khi có bước nào chạy.
- `chay.py` dùng đúng cổng quyền của `gate.py`. Trên Windows câu hỏi hiện trong hộp của `safety/box.py`; hệ khác thì hỏi ở cửa sổ lệnh, và không có cửa sổ lệnh nghĩa là không cho phép. Hết giờ, bấm quá nhanh, không hiện được hộp đều là từ chối, và mỗi trường hợp có lời báo riêng.
- Địa chỉ trong khuôn được mở thẳng, không hỏi, vì chính người dùng đã gõ lệnh. Mọi cú bấm vẫn hỏi như thường.

## Bản 0.4: chương trình thay cho ảnh chụp

```
Ứng dụng AI ──MCP──> planning/program_server.py ──> execution/program.py ──> adapters/web.py + page.js ──> Chrome, Edge
                     (hỏi xin phép người dùng)      (chạy từng bước)         (tìm nút theo tên)
```

| Tệp | Việc |
|---|---|
| `execution/program.py` | Nhận chương trình, chạy từng bước, chờ mục tiêu |
| `execution/steps.py` | Bấm, điền, chọn, tải tệp, mở địa chỉ; mỗi bước tự kiểm |
| `execution/conditions.py` | Điều kiện cho `expect` và `then` |
| `execution/lists.py` | `pick`, `record`, `prove`, `remove` |
| `execution/values.py` | Biến `$ten`, so chữ và số, lý do dừng |
| `safety/tiers.py`, `safety/words.py` | Xếp một cú bấm vào mức `ordinary`, `send` hoặc `always`; chỉ ứng dụng Windows mới có mức không hỏi |
| `safety/gate.py` | Cổng chung cho web và Windows: nút có được bấm không, giữ các lần đồng ý |

Màn hình mới chỉ cần một lớp theo `core.Surface`. Các câu hỏi mà `ask` phải trả lời: `see`, `inspect`, `read`, `test`, `locate`, `layer`, `valueOf`, `checked`, `ticked`, `paged`, `within`, `about`, `keyPresses`, `tell`, `fileBox`, `fileNames`, và hai câu có tác động là `focusAll`, `choose`. Các phần dưới đây mô tả chế độ ảnh chụp (`--pixels`).

### Cổng quyền (từ bản 0.6)

```
steps.py ──about, keyPresses──> màn hình: cú bấm này thật ra chạm vào nút nào, tên gì, ở trang nào, hộp thoại nói gì
         ──> tiers.judge ──> không mức | ordinary | send | always ──> gate._gate ──> bấm, hoặc dừng với một `Ask`
program_server.py: hỏi người dùng về `Ask` đó ──có──> gate.grant(Ask)
```

- Chỉ đối tượng `Ask` do cổng tạo ra mới mở được cổng. Không bước nào trong chương trình và không lệnh MCP nào tạo được nó.
- `ordinary` (từ bản 0.6.2): nút, liên kết, tab, mục menu mà không có dấu hiệu nào chống lại; ghi nhớ theo origin tới hết phiên, tách riêng với `send`. Hàm `tiers.ordinary` loại ra: trong hộp thoại (`dialog`) hoặc khung nổi có chữ (`popup`), gửi biểu mẫu (`commits`), liên kết sang origin khác, tên hoặc dòng hoặc địa chỉ có chữ về tiền, xóa, ghi đè, từ trong `words.COMMITS`, nút không tên. Từ bản 0.6.5, đáp án A, B, C, D của một câu hỏi có số (`choice` trong `page.js`, `tiers.is_answer`) không bị xét theo nội dung đáp án; mọi dấu hiệu khác vẫn xét.
- `send`: ghi nhớ theo trang (giao thức, tên máy, cổng) hoặc tên ứng dụng, tới hết phiên.
- `always`: gắn với `target`, tức đúng phần tử đó (mã tài liệu, ref, địa chỉ trang, đích của liên kết hoặc biểu mẫu, tên, chữ, dòng và hộp thoại chứa nó); dùng cho một cú bấm, hết hạn sau lần chạy kế tiếp. Ngay trước khi bấm, cổng đọc lại `target`; khác đi thì dừng.
- Web chặn sẵn (từ bản 0.6.1): chỉ `see`, `inspect`, `read`, `expect`, `fill` vào ô chữ và phím soạn thảo trong ô chữ là không hỏi. `goto`, `select`, `upload`, `check`, `press` đều qua cổng. Bấm vào trong shadow DOM thì cổng xét phần tử thật nằm trong đó; vùng đóng kín thì xét phần tử chứa nó.
- Câu hỏi đóng sau `ANSWER_WITHIN` (120 giây). Trả lời muộn, hủy, hoặc trả lời câu đã có câu mới hơn thay thế thì không mở gì.
- `--ask dialog` (từ bản 0.6.3, chỉ Windows): câu hỏi hiện trong hộp của Windows thay cho ứng dụng AI. `safety/box.py` chạy hộp trong một tiến trình riêng, nên đóng được khi hết giờ, khi lượt gọi bị hủy và khi máy chủ tắt. Chỉ thay chỗ hỏi; `Ask`, mức và phạm vi không đổi. Từ bản 0.6.4, `Notice` đưa hộp vào giữa màn hình chính, giữ nó trên cùng, nháy và bíp, không gọi lệnh nào lấy bàn phím. Từ bản 0.6.5, `MouseOnly` lọc hàng đợi thông điệp của hộp: bỏ mọi phím, và bỏ nút chuột bấm trong giây đầu. `adapters/uia/system.py` không gửi phím nào khi hộp đang mở và không đưa hộp vào cây giao diện.
- `--allow ORIGIN NAME`: chỉ mức `send`, chỉ đúng origin.
- Khóa cứng giữ nguyên: `then`, không bấm lại khi chưa rõ kết quả, `pick`, bốn điều kiện của `remove`.
- Màn hình mới phải trả lời `about(ref, x, y)` và `keyPresses(phím)` bằng: `name`, `site`, `role`, `near`, `ref`, `layer`; thêm `final` nếu tự biết chắc nút khó hoàn tác hay không, hoặc `text`, `said`, `hint`, `opaque`, `presses`, `leads`, `target`, `row`, `dialog`, `popup`, `commits`. `tell(ref, việc)` trả lời như vậy cho `select` và `upload`. `address_of(đích)` cho biết `goto` sẽ mở địa chỉ nào.
- Ngoài cổng: `--pixels` và `--computer local` (dùng `safety/rules.py`).

### Ứng dụng Windows (từ bản 0.5)

```
execution/program.py ──> adapters/uia/surface.py ──> system.py ──> UI Automation, SendInput
                         (luật của apps.py)          (chỉ tệp này gọi Windows)
```

| Tệp trong `adapters/uia/` | Việc |
|---|---|
| `tree.py` | Cây giao diện: tìm mục tiêu, trả lời `see`, `inspect`, `read`, các điều kiện |
| `apps.py` | Mỗi ứng dụng được xem gì, bấm gì, dùng phím nào; phím nào phải hỏi người dùng |
| `surface.py` | `core.Surface`: chỉ cửa sổ do nó mở, đúng tệp, đúng thư mục |
| `system.py` | Lấy cả cây trong một lần gọi, bấm bằng lệnh của chính nút, gõ khi người dùng đã buông tay |
| `check.py` | Ba việc kiểm trên máy thật, chấm bằng tệp trên đĩa và registry |

Thêm ứng dụng: viết một lớp `App` trong `apps.py`.

Phạm vi: chỉ tăng tốc độ thao tác. Việc hiểu và lập kế hoạch vẫn do mô hình của ứng dụng AI đảm nhận.

## 1. Sơ đồ luồng dữ liệu

```mermaid
flowchart TD
    U[Người dùng giao việc] --> M[Mô hình bất kỳ<br/>Claude Code, Codex, Antigravity]
    M -->|MCP: replay, act, look, learn| P[Planning<br/>mcp_server]
    P --> K{Đã học việc này?}
    K -->|có| R[Execution: replay<br/>không gọi mô hình ở từng bước]
    K -->|chưa| B[Execution: act<br/>một lượt gọi, nhiều thao tác]
    R --> V[Perception<br/>mục tiêu còn đúng chỗ không?]
    B --> V
    V -->|đúng| S[Safety<br/>thao tác có khó hoàn tác không?]
    S -->|an toàn| A[Adapter: chuột và bàn phím thật,<br/>hoặc trình duyệt riêng của AI]
    A -->|chờ màn hình đứng yên| V
    V -->|không khớp| H[Trả quyền kèm ảnh mới]
    S -->|bị chặn| H
    H --> M
```

Vòng Perception, Safety, Adapter chạy tại máy trong mili giây. Chỉ mũi tên quay về mô hình mới tốn vài giây.

## 2. Cấu trúc thư mục và interface

```
src/ngangtay/
  core.py                  Computer, ActionError, UserTakeover
  perception/screen.py     so ảnh, tìm mục tiêu, chờ giao diện ổn định
  planning/mcp_server.py   4 công cụ MCP cho mô hình
  execution/actions.py     kiểm tra dữ liệu thao tác
  execution/executor.py    đường nhanh 1: gộp thao tác
  execution/skills.py      đường nhanh 2: học và chạy lại
  safety/rules.py          chặn thao tác khó hoàn tác
  adapters/local.py        chuột, bàn phím, màn hình thật (Windows, macOS, X11)
  adapters/browser.py      trình duyệt và con trỏ riêng của AI
  adapters/devtools.py     mở trình duyệt, nói chuyện qua Chrome DevTools Protocol
  bench/                   bài đo chung cho người và AI
```

**Cắm mô hình khác:** không cần sửa mã. Ứng dụng nào nói được MCP đều dùng được, nên mô hình nằm ngoài gói này.

**Cắm máy khác** (máy ảo, điện thoại, điều khiển từ xa): viết một lớp có đủ các thành phần sau, rồi khai báo entry point `ngangtay.computers` và chạy `ngangtay serve --computer tên`.

```python
class Computer(Protocol):
    size: tuple[int, int]  # kích thước ảnh chụp, cũng là hệ tọa độ của thao tác
    scale: float  # điểm ảnh của ảnh chụp trên mỗi điểm ảnh thật
    opens_pages: bool  # có hiểu thao tác "open" (mở địa chỉ web) không

    def screenshot(self) -> Image: ...
    def zoom(self, region) -> Image: ...
    def perform(self, name, args) -> str | None: ...  # trả về điều mà màn hình không cho thấy
    def close(self) -> None: ...
```

## 3. Trade-off kỹ thuật và rủi ro

### Nút thắt hiệu năng

| Nút thắt | Cách xử lý | Còn lại |
|---|---|---|
| Số lượt gọi mô hình | `act` gộp chuỗi thao tác và trả luôn ảnh cuối, `replay` bỏ lượt gọi ở từng bước | Việc mới vẫn chờ mô hình ít nhất vài lượt |
| Độ trễ chụp màn hình | Đo được khoảng 36 ms ở 1080p trên màn hình ảo, gồm cả thu nhỏ | Màn hình 4K sẽ chậm hơn, chưa đo |
| Chi phí token ảnh | Ảnh được thu nhỏ về tối đa 1568 token thị giác, `look` có thể phóng to một vùng | Chưa gửi riêng phần thay đổi |
| Sai tọa độ click | Ảnh gửi đi đã vừa giới hạn mô hình nên không bị co thêm, tọa độ quy đổi ở một nơi duy nhất | Mô hình vẫn có thể chỉ sai chỗ |
| Chờ cố định | Chờ tới khi màn hình đứng yên, tối đa 1,5 giây | Trang có hoạt ảnh liên tục luôn tốn đủ 1,5 giây |

### Môi trường không lý tưởng

| Tình huống | Hành vi | Kiểm thử |
|---|---|---|
| Trang tải chậm | `replay` chờ mục tiêu hiện ra, tối đa 5 giây | có, chậm 1,5 giây |
| Popup bất ngờ | Vùng mục tiêu tối đi hoặc bị che nên dừng, mô hình đóng popup, rồi chạy tiếp từ bước đó | có |
| Độ phân giải khác | Ảnh mẫu được co giãn theo tỉ lệ rồi tìm lại vị trí | có, học ở 1080p, chạy ở 1366x768 và 2560x1440 |
| Mục tiêu dời chỗ | Tìm lại, chỉ nhận khi có đúng một nơi khớp | có |
| Dữ liệu trong bảng đã khác | So từng ô nhỏ của ảnh mẫu, chỉ một từ khác cũng làm hỏng ô đó | có, đổi thứ tự hàng |

### Rủi ro

- **Khớp hình không hiểu ngữ nghĩa.** Hai nút giống hệt nhau ở đúng vị trí cũ vẫn bị coi là một. Vì vậy ảnh cuối luôn trả về cho mô hình kiểm tra.
- **Giá trị không được gõ ra** (chọn trong danh sách, tìm hàng trong bảng) không thể thay bằng giá trị mới. Thao tác đã học chỉ chạy lại khi giá trị đó giữ nguyên.
- **Các ngưỡng khớp hình** được chỉnh trên một trang thử duy nhất. Cần đo lại trên nhiều ứng dụng.
- **Trình duyệt riêng** mở một cổng điều khiển trên chính máy này. Chương trình khác đang chạy trên máy cũng có thể dùng cổng đó khi trình duyệt đang mở.
- **DPI khác nhau** (Windows 125%, 150%) chưa được bù khi chuyển thao tác giữa hai máy.
- **Bộ lọc an toàn** chỉ đọc chữ và phím, không biết hậu quả của cú bấm.

### So với công trình gần nhất

Tôi mới đọc qua bản tóm tắt tự động của các bài này, chưa đối chiếu toàn văn.

| Công trình | Điểm giống | Điểm NgangTay làm khác |
|---|---|---|
| [UFO²](https://arxiv.org/abs/2504.14603) | Gộp thao tác, kiểm tra trước mỗi bước | UFO² kiểm tra bằng Windows UI Automation, ở đây bằng hình ảnh nên không phụ thuộc hệ điều hành |
| [PreAct](https://arxiv.org/abs/2606.17929) | Chạy lại việc đã làm, báo cáo nhanh hơn 8,5 đến 13 lần trên WebArena | PreAct lỡ bước thì giao cả việc cho tác tử, ở đây chạy tiếp từ bước bị lỡ |
| [EchoPath](https://arxiv.org/abs/2609.16635) | Tìm lại mục tiêu bằng ảnh mẫu, thay chữ gõ | EchoPath so điểm toàn vùng, ở đây so thêm từng ô nhỏ và độ sáng |

Riêng ý tưởng "nhớ và chạy lại" **không còn mới**. Nếu viết bài báo, đóng góp cần nằm ở chỗ khác, chẳng hạn chạy tiếp từ bước lỡ hoặc phép đo người và AI trên cùng một đồng hồ.

## 4. Các bước triển khai MVP

1. **Đã xong:** hai đường nhanh, cổng MCP, bài đo, kiểm thử trên màn hình ảo Linux.
2. **Kiểm tra trên Windows thật** bằng `ngangtay selftest`, nhất là gõ tiếng Việt khi UniKey đang bật.
3. **Đo người thật** bằng `ngangtay time`, vài người, mỗi bài ít nhất 5 lần.
4. **Đo AI thật** trên cùng bài đó, có và không có NgangTay. Đây là con số quyết định thuật toán có đạt mục tiêu hay không.
5. **Sau đó mới mở rộng:** đọc cây giao diện (UI Automation) để thay giá trị trong danh sách, chỉ gửi vùng màn hình thay đổi để giảm token.

## Số đo của bản 0.3: AI thật tạo bài kiểm tra trên Moodle

Claude Opus 5.6 đọc nguồn rồi dùng `act` để tạo bài trên Moodle 4.5 chạy trong máy ảo Linux. Kết quả được đối chiếu với nguồn qua cơ sở dữ liệu của Moodle.

| Bài | Tổng | Máy thao tác | Lượt gọi | Số thao tác | Câu đúng |
|---|---|---|---|---|---|
| 10 câu, lần đầu gặp trang (mã trước khi sửa) | 61 s | 28,6 s, có khoảng 11 s chờ thừa | 18 | 47 | 10/10 |
| 8 câu, đã biết bố cục trang (bản 0.3) | 46,5 s | 14,9 s | 7 | 32 | 8/8 |

- Mỗi bài chạy một lần, chưa có người làm cùng bài để so sánh. Hai bài khác nhau, nên chênh lệch không phải mức tăng tốc của bản 0.3.
- Ở cả hai bài, đồng hồ bắt đầu lúc tệp câu hỏi được ghi ra, nên không gồm lúc AI đọc nguồn và soạn tệp. Với bài 10 câu, điều này suy từ giờ của tệp và nhật ký máy chủ. Tính từ lúc có nguồn tới khi xong thì bài 10 câu mất khoảng 86 s, bài 8 câu khoảng 61 s, gồm cả lúc đăng nhập và chuẩn bị.
- Ở bài 8 câu, một lượt có 17,2 s chờ mô hình trong khi các lượt khác từ 1,4 đến 6,2 s.
- AI làm bài cũng là AI đã dựng Moodle, viết nguồn và biết trước đường dẫn các trang.
- Nguồn của cả hai bài do chính AI viết để thử. Moodle nhận tệp câu hỏi, nên AI không phải gõ từng câu.
- Đăng nhập được làm trước khi bấm giờ.

## Số đo trên Windows 11 thật, trình duyệt riêng

`ngangtay selftest --computer browser`, thao tác viết sẵn, không có mô hình AI. Trung vị của ba lần, lần nào cũng đúng 8/8. Lần đầu / chạy lại: biểu mẫu 3,6 / 1,9 s, hóa đơn 6,9 / 1,8 s, kéo thẻ 2,1 / 0,9 s, đổi tên tệp 2,8 / 1,4 s.

Trước khi sửa, một trong ba lần bị treo khi chụp trang, nhiều khả năng do cửa sổ bị thu nhỏ. Kiểm thử tự động trên Linux không tái hiện được lỗi này.

## Số đo của bản 0.2, trình duyệt riêng

`ngangtay selftest --computer browser`, màn hình ảo Linux, Chrome, mỗi ô đo một lần, tất cả đều đúng kết quả: biểu mẫu 1,6 s, hóa đơn 1,6 s, kéo thẻ 0,7 s, đổi tên tệp 1,2 s khi chạy lại.

## Số đo của bản 0.1

`ngangtay selftest`, màn hình ảo 1920x1080, Chrome, mỗi ô là khoảng của hai lần chạy, tất cả đều đúng kết quả.

| Bài | Lần đầu | Chạy lại | Người thạo việc, ước tính |
|---|---|---|---|
| Biểu mẫu 3 ô | 3,3 đến 3,9 s | 2,4 đến 2,6 s | khoảng 28 s |
| Tìm hóa đơn trong bảng | 4,8 đến 4,9 s | 1,9 đến 2,1 s | 13,3 s |
| Kéo thẻ | 1,8 s | 0,9 s | 6,4 s |
| Đổi tên tệp | 2,4 đến 2,5 s | 1,4 đến 1,5 s | 13,8 s |

Đọc bảng này cẩn thận:

- Đây là tốc độ của **tay**, không phải của AI. Một đoạn mã được cho biết trước vị trí nút đã làm thay mô hình, nên thời gian mô hình suy nghĩ chưa được tính.
- Cột người dùng là **công thức** Keystroke-Level Model (gõ 0,28 s một phím, trỏ 1,1 s, chuẩn bị 1,35 s), chưa phải người thật.
