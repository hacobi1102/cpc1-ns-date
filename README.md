# CPC1 NS Date

Ứng dụng nội bộ theo dõi tồn kho và hạn sử dụng thuốc từ báo cáo NetSuite.

## Chạy trên Windows/LAN

1. Cài Python 3.10 trở lên nếu máy chưa có.
2. Chạy **run.bat**. File tự tạo môi trường .venv và cài requirements.txt.
3. Mở http://localhost:8002 hoặc IP LAN của máy chạy ứng dụng, cổng 8002.
4. Đăng nhập bằng mật khẩu quản trị hoặc mật khẩu xem dữ liệu được cấp.

Chạy run.bat --install-only để kiểm tra/cài thư viện mà không khởi động lịch tự động.

## Cấu trúc

| Thư mục / file | Vai trò |
|---|---|
| app.py | FastAPI và API dashboard |
| core/ | Cấu hình, xác thực, hằng số |
| services/ | Xử lý Excel, NetSuite, gửi email, lịch tự động |
| templates/ | Giao diện HTML, thành phần và tài nguyên thương hiệu |
| static/ | JavaScript và CSS |
| data/ | Báo cáo, cấu hình chính, phiên NetSuite, lịch sử chạy |
| tests/ | Kiểm thử hồi quy |
| docs/ | Tài liệu kỹ thuật và lịch sử sửa lỗi |
| run.bat | Khởi chạy Windows |
| Dockerfile, Procfile, railway.json, nixpacks.toml | Thiết lập triển khai tương ứng từng nền tảng |

## Cấu hình

- data/settings.json là cấu hình chính; settings.json ở gốc là bản dự phòng. Không xóa.
- .env là cấu hình riêng của máy, không đưa lên Git. VIEWER_PASSWORD trong .env cho phép xem và xuất báo cáo; biến môi trường cùng tên được ưu tiên khi triển khai.
- ADMIN_PASSWORD dùng cho quản trị; nếu không cấp qua môi trường, dùng mật khẩu quản trị đã cấu hình. Không dùng mật khẩu mặc định.
- Với Internet/HTTPS, đặt CPC1_COOKIE_SECURE=1 và mật khẩu mạnh; không dùng mật khẩu dùng chung LAN trên Internet.
- Không đưa .venv, __pycache__, .env hay phiên đăng nhập NetSuite vào Git. Dữ liệu vận hành hiện tại vẫn theo cách quản lý của chủ dự án.

## Kiểm thử

Chạy .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests. Các kiểm thử sử dụng dữ liệu giả, không gửi email hoặc truy cập NetSuite thật.

Xem [ghi chú hardening](docs/HARDENING_2026-12-29.md).
- Phiên đăng nhập 30 ngày: dữ liệu phiên lưu riêng trong data/.auth_sessions.sqlite3 và data/.auth_session_key (không đưa lên Git hoặc Docker). Giữ hai file trên máy chủ để phiên sống qua restart; hủy phiên khi đăng xuất hoặc đổi mật khẩu. Với máy dùng chung, chủ động đăng xuất sau khi dùng.

### KDCPC1 ID (SDK 1.2.0)
- SSO mặc định tắt. Đăng ký đúng mã app và URL tại KDCPC1 ID, đặt cấu hình theo .env.example. Không commit khóa thật.
- Không có bảng user riêng: token được kiểm tra trực tuyến (cache tối đa 15 giây), đúng app và chưa bị thu hồi; mọi người được phép là Viewer. Chỉ UID được chỉ định trong SSO_ADMIN_UIDS mới được cấp Admin qua SSO.
- Mật khẩu hiện tại và phiên SQLite 30 ngày được giữ nguyên. Nếu cổng mất kết nối, SSO không cấp quyền; đăng nhập nội bộ vẫn có thể dùng.
- HTTPS là phương án ưu tiên. LAN qua HTTP cần khai báo origin cụ thể và portal nội bộ, chỉ dùng trên mạng tin cậy. Reverse proxy cần loại bỏ query của /auth/sso/callback khỏi access log, không cache route xác thực.
- Sau khi cập nhật cấu hình, khởi động lại tiến trình NS Date (không khởi động lại SSO hay các webapp khác).
