# Nghiệm thu Hội thoại Chatbot trong Admin Dashboard

Ngày: 15/12/2026. Triển khai hoàn thành P1–P4 theo `ADMIN_CHATBOT_HISTORY_PROGRESS.md`.

## Kết quả chức năng

- Trang `/admin-dashboard/chatbot/` và menu Hội thoại Chatbot, bốn KPI toàn cục.
- API list GET-only, tìm tên/email/session/title/ID, bộ lọc all/registered/guest/blocked, offset/limit có validation, giới hạn 50.
- API detail GET-only trả user/assistant, products/comparison lịch sử, metrics AI, aliases, tools, Fast-Path và snapshot ML.
- Dùng session admin riêng; phản hồi lịch sử có Cache-Control no-store.
- Ghép log theo nội dung và khoảng thời gian, chỉ ghép ứng viên duy nhất. Log không đủ bằng chứng giữ riêng; không tạo tin nhắn giả và không sửa engine.
- Tìm kiếm debounce 300ms, infinite scroll, retry, hủy/bỏ response cũ, URL conv, copy session, giao diện desktop/mobile/tablet và thông báo hết phiên hiển thị ngoài hai pane.
- CSS riêng trang chatbot; sidebar mobile thu gọn ngang, các trang admin khác giữ bố cục hiện tại.

## Kiểm thử đã chạy

Môi trường: Python trong `.venv`, Django 6.0.6, SQLite test database trong bộ nhớ, Chromium qua Playwright đã cài tại máy. Không chạy kiểm thử trên cơ sở dữ liệu production; live server test tự đóng sau khi kết thúc.

| Lệnh | Kết quả |
|---|---|
| `.venv/Scripts/python.exe manage.py check --settings=techgear.test_settings` | Pass, không có system check issue |
| `.venv/Scripts/python.exe manage.py test core --settings=techgear.test_settings --noinput` | 22/22 pass |
| `.venv/Scripts/python.exe -m pytest core/tests.py chatbot/tests --ds=techgear.test_settings -q` | 186 pass, 283 subtest pass, 25,41 giây; 23 warning staticfiles |
| `.venv/Scripts/python.exe plan_md/verify_admin_chatbot_history.py` | 2/2 pass: bài Chromium và bài payload dài |
| `git diff --check` | Pass |
| `manage.py makemigrations --check --dry-run --settings=techgear.test_settings` | Phát hiện drift có sẵn ở chatbot/core; xem mục giới hạn |

Các warning đến từ middleware WhiteNoise: thư mục `staticfiles/` chưa tồn tại trong môi trường test. Bài trình duyệt dùng StaticLiveServerTestCase để phục vụ static và đã xác minh JS/CSS thực tế.

### Backend

- Chặn anonymous, user thường, staff chỉ force_login mà thiếu session dashboard và session mang ID user thường trên cả ba endpoint.
- GET-only, no-store, ID không tồn tại, conv sai định dạng, offset/limit/status sai.
- Tìm kiếm theo các trường, ID/#ID, trim/case-insensitive; loại hội thoại rỗng; nhiều log blocked không nhân bản kết quả.
- Phân trang không trùng trên tập ổn định, thứ tự phụ theo ID, trang cuối và offset vượt tổng.
- KPI toàn cục không đổi theo query; loại log không thuộc tập hội thoại hợp lệ.
- Snapshot giá, comparison, token 0/null, ML unavailable và JSON null/sai kiểu.
- Log lỗi provider thiếu assistant không làm lệch lượt tiếp theo; câu hỏi lặp, log mơ hồ và log thiếu được xử lý riêng.
- Không render/count message tool vào luồng khách/trợ lý; link Customer đúng ID; hiển thị rỗng hợp lệ.
- JSON ban đầu escape chuỗi đóng script; các request xem không đổi Conversation/Message/ChatTurnLog và không gọi ChatEngine.process.

### Chromium

- Infinite scroll thực tế qua 20 → 40 → 46 hội thoại, không trùng ID.
- Tìm session/email, bộ lọc, chuyển hội thoại, reload URL conv.
- Dữ liệu HTML độc hại được hiển thị dạng chữ, không tạo img và không chạy onerror.
- Sản phẩm/giá lịch sử, bảng comparison, mở AI và Intent 72%.
- Copy session được đọc lại từ clipboard để kiểm chứng.
- Desktop 1440×1000, mobile 390×844 và tablet 820×1180; không tràn ngang ở mobile/tablet, quay lại danh sách hoạt động.
- Mô phỏng response list/detail chậm: lựa chọn mới nhất được giữ.
- Mô phỏng lỗi mạng: hiện retry và tải lại thành công.
- Xóa cookie admin thực tế: API redirect và hiện link đăng nhập lại, kể cả khi ở danh sách mobile.
- Trang reviews/orders trả 200 và vẫn có sidebar dọc trên mobile; không nhận class giới hạn riêng của chatbot.
- Không có lỗi JavaScript `pageerror` trong bài kiểm tra.

Ảnh đã xem lại:

- [Desktop](chatbot_history_verification/desktop.png)
- [Mobile](chatbot_history_verification/mobile.png)
- [Tablet](chatbot_history_verification/tablet.png)

## Số query và payload

- Helper list dùng 2 SQL query cho cả batch 1 và batch 20: count và batch; không tăng query theo số item.
- Helper detail dùng 3 query khi owner đã được load, cho cả hội thoại rỗng và lịch sử 1.000 tin nhắn.
- Bài API guest 500 lượt/1.000 tin nhắn/500 log: **5 SQL query**, **1.147.369 byte**, **40,4 ms**; mọi log đều được ghép đúng trong dữ liệu mẫu.
- Đây là một mẫu đo bằng Django test client trên SQLite, không phải benchmark production hoặc p95. Detail trả toàn bộ lịch sử theo phạm vi ban đầu; hội thoại rất dài có thể tạo response lớn.

## Phạm vi file

Sửa: `core/views.py`, `core/urls.py`, `core/tests.py`, `core/templates/core/admin/base.html`, `core/static/core/css/admin-dashboard.css`.

Tạo: `core/templates/core/admin/chatbot_conversations.html`, `core/static/core/js/admin-chatbot.js`, tracker/báo cáo này, `plan_md/verify_admin_chatbot_history.py` và ba ảnh nghiệm thu.

Không sửa `.env`, models, engine hoặc migration. Không commit/deploy trong phiên này. File untracked `chatbot/eval/LIVE_VERIFICATION_2026-11-10.md` đã có trước, không thuộc thay đổi.

## Giới hạn được ghi nhận

1. Chưa xác minh MySQL hoặc dữ liệu production. Kiểm thử cô lập không chứng minh thời gian phản hồi trên tập dữ liệu thực tế.
2. Offset có thể dịch chuyển khi hội thoại mới/cũ được cập nhật giữa hai request. Client loại trùng ID nhưng không bảo đảm không bỏ sót trong tập đang thay đổi; có nút tải lại.
3. Không có FK message-log nên ghép dựa trên bằng chứng nội dung/thời gian, không thể chứng minh tuyệt đối quan hệ lịch sử. Trường hợp mơ hồ được giữ ở nhóm log chưa ghép.
4. Dry-run migration phát hiện `chatbot/0003_alter_chatturnlog_status.py` và `core/0003_alter_banner_position.py` sẽ cần tạo do choices hiện tại không khớp migration. `git diff HEAD -- core/models.py chatbot/models.py chatbot/migrations core/migrations` không có thay đổi: drift này tồn tại trước tính năng. Không tạo hai migration đó vì yêu cầu giữ nguyên schema/migration.
5. Widget chatbot chung của website vẫn xuất hiện theo base template hiện tại; ảnh nghiệm thu thể hiện vị trí nút nổi trên mobile.

## Cách chạy lại

Chạy các lệnh trong bảng với `.venv` hiện có. Script Playwright tự tạo dữ liệu QA và test database, chụp ảnh vào `plan_md/chatbot_history_verification/`, rồi dọn test database và đóng browser/server. Không cần sửa `.env` hoặc tạo tài khoản QA trong database thật.
