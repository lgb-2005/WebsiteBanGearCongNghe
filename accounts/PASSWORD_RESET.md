# Quên mật khẩu qua email OTP

Truy cập `/accounts/quen-mat-khau/` hoặc bấm **Quên mật khẩu?** tại trang đăng nhập.

1. Nhập email đã đăng ký để yêu cầu mã OTP.
2. Nhập mã 6 chữ số trong email trong vòng 10 phút.
3. Sau khi xác thực, đặt và xác nhận mật khẩu mới trong vòng 5 phút.
4. Đăng nhập lại bằng mật khẩu mới. Các phiên đăng nhập cũ sẽ hết hiệu lực.
   Với tài khoản quản trị, nút đăng nhập sau khi hoàn tất dẫn tới trang đăng nhập quản trị.

## Chuẩn bị môi trường

Chạy migration trên cơ sở dữ liệu của ứng dụng:

```powershell
.venv/Scripts/python.exe manage.py migrate
```

Cài các dependency trong `requirements.txt`, bao gồm `django-anymail` để dùng Brevo.

Ứng dụng hỗ trợ hai cách gửi email, cấu hình mẫu có trong `.env.example`:

- **Brevo API:** đặt `BREVO_API_KEY` và `DEFAULT_FROM_EMAIL`. Địa chỉ gửi phải
  được xác minh trong tài khoản Brevo của bạn. Khi khóa API có giá trị,
  ứng dụng tự chọn backend Brevo; không cần tên đăng nhập/mật khẩu SMTP.
- **SMTP:** để trống `BREVO_API_KEY`, rồi đặt `EMAIL_HOST`, `EMAIL_PORT`,
  `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.
  Với Gmail, dùng mật khẩu ứng dụng cho `EMAIL_HOST_PASSWORD`.

Khóa API và mật khẩu thật chỉ đặt trong `.env` hoặc biến môi trường máy chủ;
không đưa vào Git. Yêu cầu gửi qua SMTP và Brevo đều có timeout 15 giây.
Lệnh `manage.py` tự nạp `.env`; khi triển khai qua máy chủ, cần bảo đảm các biến
này được cấp cho tiến trình ứng dụng. Đặt `DJANGO_SECRET_KEY` cố định và giữ kín
để phiên khôi phục hoạt động ổn định khi chạy nhiều tiến trình hoặc khởi động lại.

## Quy tắc

- OTP được sinh bằng bộ sinh số ngẫu nhiên mật mã và chỉ lưu bản băm.
- Tối đa 5 lần nhập sai cho mỗi mã; nhập sai định dạng cũng tính một lần.
- Gửi lại sau ít nhất 60 giây; tối đa 5 email/địa chỉ/giờ và 20 yêu cầu/IP/giờ.
- Hạn mức lưu trong cơ sở dữ liệu, dùng chung giữa các tiến trình ứng dụng.
  IP lấy từ `REMOTE_ADDR`; cần cấu hình proxy của môi trường triển khai đúng
  nếu muốn phân biệt từng IP khách hàng sau reverse proxy.
- Mã mới vô hiệu mã và quyền đặt lại mật khẩu trước đó của cùng tài khoản.
- Quyền đặt lại gắn với trình duyệt yêu cầu mã, chỉ dùng một lần. Đổi email,
  đổi mật khẩu hoặc khóa tài khoản cũng vô hiệu quyền đã cấp.
- Email không tồn tại, bị khóa hoặc chưa có mật khẩu đều nhận thông báo gửi
  chung, và không được gửi mã.
- Mật khẩu mới được kiểm tra theo `AUTH_PASSWORD_VALIDATORS` của Django.
- Lỗi gửi email qua SMTP hoặc Brevo không tạo quyền khôi phục; người dùng được thông báo thử lại sau.
  Nếu đang đổi email, trang giữ lại biểu mẫu và email vừa nhập khi gửi lỗi hoặc
  bị giới hạn, để người dùng có thể sửa hoặc thử lại.

## Kiểm thử

```powershell
.venv/Scripts/python.exe manage.py test accounts --settings=techgear.test_settings
```

Kiểm thử dùng SQLite tạm và hộp thư trong bộ nhớ, không gửi email ra ngoài.
Kiểm thử Brevo giả lập phản hồi HTTP của nhà cung cấp, bao gồm gửi thành công,
khóa API không hợp lệ và hết hạn mức, không gọi API thật.
Để nghiệm thu gửi email thực tế, dùng một tài khoản thử có email bạn kiểm soát,
thực hiện đủ ba bước rồi kiểm tra đăng nhập bằng mật khẩu mới.
