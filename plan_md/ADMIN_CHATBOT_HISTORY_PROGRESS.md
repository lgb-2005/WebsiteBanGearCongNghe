# Kế hoạch và tiến độ: Hội thoại Chatbot trong Admin Dashboard

Ngày lập và cập nhật gần nhất: 15/12/2026.

Tài liệu đầu vào: `C:/Users/ADMIN/Downloads/ADMIN_CHATBOT_HISTORY_PLAN.md`.
Yêu cầu hiện tại: triển khai đầy đủ theo kế hoạch và cập nhật tiến độ. P0–P4 đã hoàn thành checklist; bằng chứng và giới hạn tại ADMIN_CHATBOT_HISTORY_VERIFICATION.md.

## 1. Tổng quan tiến độ

| Giai đoạn | Kết quả bàn giao | Hoàn thành | Trạng thái | Phụ thuộc |
|---|---|---|---|---|
| P0 — Khảo sát và lập kế hoạch | Đối chiếu mã nguồn, xác định ràng buộc, tạo tracker | 4/4 | Hoàn thành | Không |
| P1 — Backend và JSON API | Trang chính, API danh sách, API chi tiết và kiểm thử backend | 8/8 | Hoàn thành | P0 |
| P2 — Sidebar và template | Menu, KPI, danh sách, khung chat, trạng thái giao diện | 6/6 | Hoàn thành | P1 |
| P3 — CSS và JavaScript | Responsive, tìm kiếm, infinite scroll, chọn hội thoại | 8/8 | Hoàn thành | P2 |
| P4 — Kiểm thử và nghiệm thu | Hồi quy, trình duyệt, hiệu năng truy vấn và báo cáo | 7/7 | Hoàn thành checklist | P1–P3 |

**Khảo sát/kế hoạch: 4/4. Triển khai/nghiệm thu: 29/29.** Backend: 22 test Django pass. Hồi quy: 186 pytest pass/283 subtest pass. Nghiệm thu: 2 test pass gồm Chromium và payload dài. System check/diff check pass. Dry-run migration có drift choices có sẵn, không tạo migration; xem báo cáo để biết giới hạn.

Trình tự thực hiện: P0 → P1 → P2 → P3 → P4. Đã hoàn thành triển khai và nghiệm thu trong môi trường test. Chưa commit hoặc deploy. Không có tác vụ chạy nền.

## 2. Phạm vi và quy tắc thiết kế

- Bổ sung `/admin-dashboard/chatbot/`, API danh sách và API chi tiết theo tài liệu gốc.
- Chỉ đọc dữ liệu chatbot; không thay đổi schema, không tạo migration, không gọi LLM khi xem lịch sử.
- Dùng cơ chế `@admin_required` và session `admin_dashboard_user_id` hiện có.
- Giao diện hai cột, dùng lại base admin và class KPI; CSS mới có tiền tố `.admin-chat-*`.
- Không sửa `.env`; dữ liệu mẫu và test chạy trên cơ sở dữ liệu kiểm thử.
- Danh sách chỉ lấy hội thoại có tin nhắn; sắp xếp `-updated_at, -id`.
- Tìm theo tên, email, session, title và ID chính xác với số hoặc `#<id>`.
- Bộ lọc: `all`, `registered`, `guest`, `blocked`.
- Đề xuất KPI toàn cục trên các hội thoại đủ điều kiện, không đổi theo tìm kiếm: số hội thoại, số ChatTurnLog, latency trung bình của log và số log blocked. Log không có conversation không thuộc tập này. Nếu cần đổi định nghĩa, cập nhật tại P1.1 trước khi triển khai.
- `message_count` tính user/assistant; số lượt lấy từ log, không suy ra bằng cách chia đôi số message.
- Thiếu Intent ML/token/latency phải hiển thị chưa có dữ liệu, không mặc định thành 0. Giá trị 0 thực sự vẫn giữ nguyên.
- Sản phẩm, giá và comparison hiển thị từ snapshot lịch sử đã lưu.

### Các điểm cần xử lý từ mã nguồn thực tế

1. `ChatTurnLog` không có khóa ngoại đến từng message. Không ghép bằng `zip()`. Đối chiếu câu hỏi/câu trả lời, thời gian và thứ tự; mỗi log chỉ ghép một lần. Không đủ chắc chắn thì giữ log riêng, ghi trạng thái chưa ghép.
2. Nhánh lỗi khởi tạo provider có thể ghi log mà không tạo message assistant. Không dựng tin nhắn giả từ log.
3. Intent ML đọc từ `resolved_aliases['_ml_purchase_intent']`; Fast-Path đọc từ `tool_calls`. Hỗ trợ JSON null, thiếu key và dữ liệu cũ.
4. Link chi tiết khách hàng nhận `Customer.id`, không phải `User.id`; chỉ hiển thị khi có Customer tương ứng.
5. Offset pagination có thể dịch chuyển khi hội thoại được cập nhật giữa các request. Dùng thứ tự phụ theo ID và loại trùng ở client; không cam kết snapshot cố định. Có thao tác tải lại danh sách.

## 3. Checklist theo giai đoạn

### P0 — Khảo sát và lập kế hoạch

- [x] P0.1 — Đọc tài liệu gốc và tách yêu cầu lập kế hoạch khỏi việc triển khai.
- [x] P0.2 — Đọc models chatbot, cơ chế admin session, routes, template/CSS và khung test.
- [x] P0.3 — Xác định rủi ro ghép log, snapshot ML, Fast-Path và quan hệ Customer/User.
- [x] P0.4 — Chia giai đoạn, định nghĩa checklist, phụ thuộc và quy tắc cập nhật tiến độ.

Nghiệm thu: có kế hoạch đối chiếu mã nguồn; chưa tuyên bố tính năng hoặc test đã hoàn thành.

### P1 — Backend và hợp đồng JSON API

File chính: `core/views.py`, `core/urls.py`, `core/tests.py`.

- [x] P1.1 — Chốt cấu trúc response, định nghĩa KPI, message_count, lượt chat, dữ liệu thiếu và quy tắc chọn `?conv=<id>`.
- [x] P1.2 — Viết helper truy vấn: hội thoại có message, select_related user, Exists/Subquery cho trạng thái/preview; tránh N+1 và sai count do join nhiều quan hệ.
- [x] P1.3 — Hoàn thiện tìm kiếm và bốn bộ lọc; hỗ trợ số ID và #ID, không trùng hội thoại khi có nhiều log blocked.
- [x] P1.4 — Khai báo ba route và view GET-only, dùng @admin_required; trang chính dùng build_admin_base_context và load 20 item ban đầu.
- [x] P1.5 — API list: offset mặc định 0, limit mặc định 20/tối đa 50; kiểm tra kiểu/phạm vi; trả items, has_more, next_offset, total. Đề xuất 400 JSON cho tham số không hợp lệ.
- [x] P1.6 — API detail: thông tin owner, link Customer đúng ID, session, messages, products, comparison và trường AI đã chuẩn hóa; xử lý 404.
- [x] P1.7 — Viết bộ ghép log với message, đánh dấu chưa ghép khi mơ hồ; hỗ trợ câu hỏi lặp, log thiếu, lỗi provider và JSON thiếu trường.
- [x] P1.8 — Viết/chạy test backend trọng tâm: quyền cả ba endpoint, GET-only, tìm kiếm, bộ lọc, phân trang, KPI, detail và ghép log; ghi kết quả thực tế.

Nghiệm thu: API đúng hợp đồng; admin hợp lệ nhận 200; không có session admin bị chặn/redirect; không sửa dữ liệu chatbot; không gắn log thiếu chắc chắn vào câu trả lời.

### P2 — Sidebar và template

File chính: `core/templates/core/admin/base.html`, `core/templates/core/admin/chatbot_conversations.html` (mới).

- [x] P2.1 — Thêm menu Hội thoại Chatbot, icon bi-chat-dots, active_panel='chatbot'.
- [x] P2.2 — Tạo template kế thừa base admin, tiêu đề và bốn KPI dùng class hiện có.
- [x] P2.3 — Dựng cột trái: tìm kiếm, bốn bộ lọc, item hội thoại, badge blocked, sentinel và trạng thái tải.
- [x] P2.4 — Dựng header cột phải: tên/email, link Customer nếu có, session đầy đủ, copy, thời gian và số lượt.
- [x] P2.5 — Dựng luồng user/assistant, products, comparison, Chi tiết AI mặc định đóng và nhóm log chưa ghép.
- [x] P2.6 — Bổ sung dữ liệu rỗng, không có kết quả, đang tải, lỗi, phiên hết hạn; kiểm tra render, autoescape và dữ liệu khởi tạo bằng json_script.

Nghiệm thu: template render đúng các tình huống; menu active đúng; dữ liệu thiếu không gây lỗi render; dữ liệu đầu vào không được đánh dấu safe tùy tiện.

### P3 — CSS và tương tác JavaScript

File chính: `core/static/core/css/admin-dashboard.css`, `core/static/core/js/admin-chatbot.js` (mới).

- [x] P3.1 — CSS .admin-chat-*: grid khoảng 340px/minmax(0,1fr), cuộn độc lập, min-height:0 cho vùng cuộn, màu/viền đồng bộ dashboard.
- [x] P3.2 — Responsive dưới 992px: danh sách/chi tiết có nút quay lại; xử lý session/URL/JSON dài, chiều cao màn hình nhỏ và focus bàn phím.
- [x] P3.3 — Khởi tạo JS riêng qua admin_extra_js; đọc initial state và URL được tạo từ Django reverse thay vì rải URL hard-code.
- [x] P3.4 — Infinite scroll với IntersectionObserver, root đúng vùng cuộn, khóa request, cập nhật has_more/offset và loại trùng ID.
- [x] P3.5 — Tìm kiếm debounce 300ms, lọc không reload; reset phân trang; hủy hoặc bỏ response cũ khi query đổi.
- [x] P3.6 — Chọn hội thoại, active item, tải detail, bỏ response lỗi thời, render đúng và cuộn đến tin cuối; cập nhật ?conv=<id>.
- [x] P3.7 — Toggle AI, copy session có phản hồi, định dạng VND/thời gian, render products/comparison; dùng textContent cho dữ liệu chat và log.
- [x] P3.8 — Xử lý lỗi mạng, retry, redirect hết session admin, hủy request, không có kết quả và hết danh sách; kiểm tra thao tác thực tế.

Nghiệm thu: tìm kiếm và cuộn không reload; chọn nhanh nhiều hội thoại không hiển thị nhầm; lỗi không tạo vòng fetch liên tục; nội dung chat không thực thi HTML/script.

### P4 — Kiểm thử và nghiệm thu cuối

File chính: `core/tests.py` và báo cáo kết quả trong tracker này; có thể tách báo cáo nếu kết quả dài.

- [x] P4.1 — Bổ sung/hoàn tất test quyền: anonymous, user thường, staff không có session dashboard, admin hợp lệ; ID sai và phương thức không hỗ trợ.
- [x] P4.2 — Test biên tìm kiếm/phân trang/KPI: trang cuối, offset vượt tổng, limit sai, nhiều log blocked, thời gian trùng và dữ liệu rỗng.
- [x] P4.3 — Test detail: câu hỏi lặp, thiếu assistant/log, trường JSON null/sai kiểu, Intent unavailable, products/comparison và nội dung chứa HTML/script.
- [x] P4.4 — Chạy Django system check, test core và hồi quy chatbot; ghi pass/fail/skip cùng nguyên nhân và giới hạn môi trường.
- [x] P4.5 — Kiểm thử trình duyệt desktop/tablet/mobile: tìm kiếm, lọc, tải thêm, chọn hội thoại, AI, copy, reload URL, lỗi mạng và hết phiên.
- [x] P4.6 — Kiểm tra số query theo batch để phát hiện N+1; kiểm tra sidebar/reviews/orders không hồi quy giao diện; đánh giá payload detail hội thoại dài.
- [x] P4.7 — Rà diff/phạm vi file, không migration/đổi schema, không lộ cấu hình; cập nhật checklist, kết quả kiểm thử và giới hạn còn lại.

Nghiệm thu: kiểm tra liên quan đạt hoặc có lỗi/giới hạn được ghi rõ; không đánh dấu hoàn thành phần trình duyệt khi mới có test backend; các thao tác xem lịch sử không ghi Message/Conversation/ChatTurnLog.

## 4. Lệnh xác minh dự kiến

Các lệnh đã chạy bằng Python trong .venv với --settings=techgear.test_settings hoặc --ds=techgear.test_settings để dùng SQLite test database. Kết quả và lệnh đầy đủ tại ADMIN_CHATBOT_HISTORY_VERIFICATION.md.

```powershell
python manage.py check
python manage.py test core
python -m pytest chatbot/tests
```

Test phân quyền cần tạo session `admin_dashboard_user_id`; chỉ force_login không mô phỏng đủ cơ chế dashboard.

## 5. Quy tắc cập nhật tiến độ

1. Khi bắt đầu một giai đoạn, chuyển thành Đang thực hiện và ghi mã công việc đang làm.
2. Chỉ đánh dấu [x] khi có thay đổi hoặc bằng chứng đáp ứng đầu việc. Viết code xong nhưng chưa kiểm tra thì ghi rõ trong nhật ký, chưa đóng đầu việc yêu cầu test.
3. Sau mỗi giai đoạn, cập nhật bảng tổng quan, số đầu việc hoàn thành, ngày cập nhật và kết quả kiểm thử.
4. Nếu bị chặn, ghi đầu việc, nguyên nhân và bước xử lý; giữ nguyên các mục chưa xác minh.
5. Nếu đổi phạm vi, bổ sung checklist và cập nhật mẫu số, không gộp việc mới vào mục đã hoàn thành.
6. Mỗi lần tiếp tục triển khai tính năng này, đọc tracker trước và cập nhật tracker sau phần công việc thực sự hoàn thành. Đây là cập nhật theo phiên làm việc, không phải tác vụ tự động chạy nền.
7. Báo cáo cho người dùng theo mẫu: Giai đoạn hiện tại / Việc đã xong / Kết quả kiểm tra / Việc tiếp theo / Vướng mắc nếu có.

## 6. Ước lượng

| Giai đoạn | Thời gian dự kiến |
|---|---|
| P0 — Khảo sát và lập kế hoạch | Đã hoàn thành phần lập kế hoạch |
| P1 — Backend và kiểm thử trọng tâm | 1,5–2 ngày |
| P2 — Sidebar và template | 0,5–1 ngày |
| P3 — CSS và JS | 1–1,5 ngày |
| P4 — Nghiệm thu/hồi quy | 1 ngày |

Phần còn lại khoảng 4–5,5 ngày làm việc cho một lập trình viên. Đây là ước lượng, không phải lịch chạy tự động hay cam kết thời hạn.

## 7. Nhật ký và bằng chứng

| Ngày | Giai đoạn | Công việc/bằng chứng | Kiểm thử | Tiếp theo |
|---|---|---|---|---|
| 15/12/2026 | P0 | Đọc tài liệu nguồn; đối chiếu chatbot/models.py, chatbot/engine.py, core/views.py, core/urls.py, core/tests.py, base admin, CSS và route Customer; tạo tracker | Chưa chạy; chưa triển khai | P1.1 |

Giới hạn: kiểm thử bằng SQLite, chưa đo MySQL/production; offset có thể dịch chuyển; detail trả toàn bộ lịch sử. Dry-run migration phát hiện drift choices có sẵn ở ChatTurnLog.status và Banner.position; không sửa models/migration. Xem ADMIN_CHATBOT_HISTORY_VERIFICATION.md.


### Nhật ký triển khai bổ sung — 15/12/2026

- P1: thêm truy vấn, ba route/view GET-only, session admin và no-store; 22 test backend pass. Helper list 2 query/batch, detail 3 query khi owner đã load.
- P2: thêm sidebar, template, KPI, khung chat và JSON khởi tạo an toàn.
- P3: hoàn thiện CSS/JS, infinite scroll/debounce, request cancellation, AI/comparison/copy/URL, responsive; sửa lỗi link đăng nhập bị ẩn khi hết phiên ở mobile.
- P4: 186 pytest pass, 283 subtest pass; Chromium desktop/mobile/tablet và reviews/orders pass; đo 500 lượt/1.000 tin nhắn: 1.147.369 byte, 5 SQL query, 40,4 ms trên một mẫu SQLite test client.
- Rà diff sạch; không chỉnh .env/models/engine/migration. Dry-run migration báo drift có sẵn; báo cáo và ảnh tại ADMIN_CHATBOT_HISTORY_VERIFICATION.md.
- Phạm vi bổ sung so với 7 file tính năng dự kiến: script nghiệm thu có thể chạy lại và ba ảnh, không thêm dependency.
