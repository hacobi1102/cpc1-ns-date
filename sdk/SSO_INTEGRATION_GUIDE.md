# Hướng dẫn Tích hợp Chuẩn KDCPC1 ID (Hybrid SSO)

> **Mục đích tài liệu:** Đây là tài liệu đặc tả độc lập (Self-Contained Drop-in Guide) dành cho **Lập trình viên** và **AI Coding Agent** (Antigravity, Cursor, Claude Code, Copilot...).
> Khi tạo mới hoặc tích hợp một Web App có sẵn vào hệ thống đăng nhập dùng chung **KDCPC1 ID (`id.kdcpc1.com`)**, bạn chỉ cần chép **2 file cốt lõi** từ thư mục `sdk/` của repo `SSO-Login-CPC1` sang repo ứng dụng đích:
> 1. `kdcpc1_sso.py` — SDK Python thuần (0 thư viện ngoài, tương thích Python 3.10+). *(Nếu Web App viết bằng Node.js / Next.js / PHP / Go, chỉ cần chép file `.md` này).*
> 2. `SSO_INTEGRATION_GUIDE.md` — File hướng dẫn này (đặt vào `docs/` hoặc thư mục gốc của repo đích để AI đọc).
>
> **Mở rộng đồng bộ toàn bộ giao diện Web App con (Tùy chọn khuyến nghị):** Nếu muốn toàn bộ các trang của Web App con (Header, Menu, Bảng dữ liệu, Bộ lọc, Thẻ KPI, Form, Modal) có cùng chuẩn thiết kế **Enterprise Light Swiss v1.2 (`#3db6b8`)** giống hệt Cổng SSO, hãy chép thêm **`sdk/WEBAPP_UI_GUIDE.md`** và thư mục **`sdk/ui-kit/`** sang repo đích.

---

## SDK 1.2.0

### Nâng cấp ứng dụng đang dùng SDK 1.1

1. Thay bản sao `kdcpc1_sso.py` và kiểm tra `SDK_VERSION == "1.2.0"`. Khởi động lại ứng dụng con sau khi chạy kiểm thử. Không cần thay khóa dùng chung.
2. Cấu hình đúng mã ứng dụng và đường dẫn để máy chủ ứng dụng gọi được `/api/verify`. Kiểm tra cả LAN nếu dùng. Tài khoản mới cần được cấp quyền mở ứng dụng trên cổng.
3. Giữ thời điểm hết hạn tuyệt đối từ `verify_token()`. Với cookie chuyển tiếp giữa các máy chủ, thay thời hạn cố định bằng `remaining_seconds(info)`. Cổng đăng nhập cho chọn 8 giờ, 1 ngày, 7 ngày hoặc 30 ngày. Mở ứng dụng khác không bắt đầu lại thời hạn.
4. Xác minh lại trên từng yêu cầu được bảo vệ. Nếu phiên ứng dụng đã hết mà cookie SSO còn hiệu lực, xác minh lại trước khi tạo phiên ứng dụng. Khi đổi người dùng, xóa quyền và trạng thái của người trước.
5. Với `raise_unavailable=True`, bắt `SSOVerificationUnavailable` để tạm từ chối yêu cầu và giữ phiên chờ thử lại. Kết quả `None` biểu thị vé không được chấp nhận. Xem mẫu ở mục 5.4.
6. Thử đăng nhập từ hai trình duyệt. Vào **Tài khoản → Thiết bị** trên cổng và thu hồi một phiên. Kiểm tra riêng cả hai trình duyệt sau khi hết thời gian lưu kết quả. Thử thêm tình huống mất kết nối và khôi phục cổng.

## Prompt Mẫu Giao Việc Cho AI Agent Tại Repo Đích

Sau khi chép `kdcpc1_sso.py` và `SSO_INTEGRATION_GUIDE.md` sang repo đích, chọn 1 trong 2 câu lệnh mẫu dưới đây giao cho AI:

### Kịch bản A — Khi Xây Mới Web App Từ Đầu (Khuyến nghị chuẩn hóa ngay từ đầu)

```text
Hãy đọc kỹ file SSO_INTEGRATION_GUIDE.md và kdcpc1_sso.py trong repo này, sau đó thiết kế hệ thống Tài khoản, Phân quyền RBAC và Trang đăng nhập chuẩn KDCPC1 ID (Hybrid SSO) cho ứng dụng mới với mã app_slug="<ten_slug_app>".
Áp dụng hướng dẫn SDK 1.2.0 bên trên, đặc biệt là hạn tuyệt đối, thu hồi từng thiết bị và xử lý khi cổng tạm mất kết nối.

1. Thiết kế bảng users theo đúng Mục 5.1 & 5.2: khóa chính id (INTEGER), mọi bảng nghiệp vụ chỉ nối khóa ngoại vào users.id (cấm nối vào username), có cột sso_uid (unique nullable), employee_code, email, phone và password_hash mặc định "!sso_only".
2. Hỗ trợ chạy song song Dual-Origin: cả tên miền *.kdcpc1.com (HTTPS qua Reverse Proxy) lẫn IP mạng LAN nội bộ (SSO_LAN_PORTAL_URL=auto, Handoff ?sso_token= và Adaptive Secure Cookie).
3. Giữ khả năng chạy độc lập (SSO_ENABLED=0) hoặc tài khoản admin cứu hộ cục bộ (SSO_ALLOW_LOCAL_LOGIN=1, đăng nhập được bằng cả username và employee_code); cho phép Admin tạo trước user SSO không cần mật khẩu và sửa được cả username lẫn employee_code.
4. Áp dụng hàm đồng bộ sync_or_provision_sso_user() theo Mục 5.3 (ưu tiên sso_uid -> employee_code -> email -> username, tự cập nhật định danh mới từ SSO không tách đôi tài khoản).
5. Dựng trang login.html và liên kết Header theo đúng bảng màu & bố cục chuẩn KDCPC1 ID tại Mục 6 (#3db6b8 / #1f7f85, nút SSO chính, link đổi tài khoản ?switch=1, khối <details> cứu hộ nội bộ, bảo vệ CSRF).
6. Tại trang Quản trị User của Admin, tạo nút "Đồng bộ User từ KDCPC1 ID" (POST /api/users/sync-from-sso gọi client.fetch_directory_users()) và tùy chọn nhập dự phòng từ file Excel xuất của SSO (POST /api/users/import-from-sso-excel) theo Mục 9 để kéo danh bạ nhân sự về gán quyền trước khi họ đăng nhập lần đầu, bảo toàn 100% role/scope của user đã có.
7. Viết bộ kiểm thử tự động (pytest) giả lập qua verify_transport và directory_transport xác minh đăng nhập SSO, thu hồi phiên, đồng bộ danh bạ từ SSO và đổi đồng thời username + employee_code không tạo trùng user.
```

### Kịch bản B — Khi Tích Hợp Vào Web App Đã Có Sẵn Bảng User

```text
Hãy đọc kỹ file SSO_INTEGRATION_GUIDE.md và kdcpc1_sso.py trong repo này, sau đó tích hợp đăng nhập Hybrid SSO (KDCPC1 ID) cho ứng dụng hiện có với mã app_slug="<ten_slug_app>".
Áp dụng hướng dẫn SDK 1.2.0 bên trên, đặc biệt là hạn tuyệt đối, thu hồi từng thiết bị và xử lý khi cổng tạm mất kết nối.

1. Bổ sung cột sso_uid và employee_code (auto-migrate an toàn cho DB hiện hữu); hỗ trợ đồng thời cả 2 chế độ: Cookie dùng chung *.kdcpc1.com và Handoff ?sso_token= trên mạng LAN/localhost.
2. Giữ khả năng chạy độc lập (SSO_ENABLED=0) hoặc đăng nhập tài khoản cục bộ dự phòng (SSO_ALLOW_LOCAL_LOGIN=1).
3. Ánh xạ người dùng theo thứ tự ưu tiên sso_uid -> employee_code -> email -> username, tự đồng bộ thay đổi từ Cổng SSO, tôn trọng allowed_apps và thu hồi phiên qua /api/verify.
4. Đồng bộ giao diện login.html theo chuẩn màu KDCPC1 ID (#3db6b8 / #1f7f85) tại Mục 6; bảo vệ CSRF cho POST /login, POST /logout và hỗ trợ Reverse Proxy HTTPS (X-Forwarded-Proto).
5. Tạo đủ 2 chiều đồng bộ danh sách User dành riêng cho Admin: chiều xuất lên SSO (GET /api/users/export-sso-excel theo Mục 8, tuyệt đối không xuất password_hash) để nhập consolidate lần đầu, và chiều kéo danh bạ từ Cổng SSO về App con (POST /api/users/sync-from-sso qua client.fetch_directory_users() theo Mục 9) để cập nhật nhân sự mới mà không ghi đè quyền cục bộ.
6. Viết bộ kiểm thử tự động (pytest) giả lập qua verify_transport và directory_transport mà không cần gọi mạng thật tới cổng SSO.
```

---

## 1. Đăng Ký Ứng Dụng Trên Cổng KDCPC1 ID (Bước Bắt Buộc)

Trước khi chạy thử luồng chuyển hướng, Quản trị viên mở trang `/admin` trên Cổng **KDCPC1 ID** (`http://localhost:3680/admin` hoặc `https://id.kdcpc1.com/admin`):

1. **Tạo Ứng dụng mới (Mục Ứng dụng):**
   - **Mã ứng dụng (`slug`):** Chữ thường `a-z`, số `0-9`, `-` hoặc `_`, dài `2–64` ký tự, **không** đặt là `none` (ví dụ: `sm2057p`, `hr-portal`, `kho-gsp`).
   - **Địa chỉ gốc (`base_url`):** URL chính xác của Web App, ví dụ `https://baocao.kdcpc1.com` hoặc `http://localhost:3688`. *(Cổng SSO dùng `base_url` này để mở whitelist chống Open Redirect cho tham số `return_to`)*.
   - **URL nội bộ LAN (`lan_url`, tùy chọn cho Dual-Origin):** Khai báo `auto:<cổng>` (ví dụ `auto:3688`) nếu app chạy cùng máy chủ SSO, hoặc URL cố định `http://192.168.1.x:3688` để App Launcher và `return_to` chạy song song trên mạng LAN ngay cả khi mất Internet.
2. **Phân quyền người dùng:**
   - Từ v1.2, tài khoản mới tạo qua quản trị hoặc nhập Excel mà chưa chỉ định quyền sẽ nhận `none`. Chỉ cấp `*` khi chủ động cho phép mọi ứng dụng. Tài khoản hiện có giữ quyền đã cấp.
   - Nếu giới hạn theo từng nhân sự, tích chọn app tương ứng trên `/admin` (hoặc nhập cột `Quyền App` khi Import Excel). Giá trị `"none"` nghĩa là khóa toàn bộ ứng dụng con.
3. **Đồng bộ khóa bí mật (`SSO_SHARED_SECRET`):**
   - Chuỗi ngẫu nhiên tối thiểu **32 byte** (khuyến nghị 64 ký tự hex), đặt giống hệt nhau giữa `.env` của Cổng SSO và `.env` (hoặc cấu hình quản trị) của Web App con.

---

## 2. Kiến Trúc Xác Thực Kép & Cấu Trúc Token

KDCPC1 ID vận hành theo cơ chế **Hybrid Stateless HMAC + Stateful Revocation Check**:

1. **Cùng tên miền cha (`*.kdcpc1.com`):**
   - Cổng `https://id.kdcpc1.com` đặt cookie `kdcpc1_sso` với `Domain=.kdcpc1.com; HttpOnly; SameSite=Lax; Secure`.
   - Mọi Web App con (`https://app1.kdcpc1.com`, `https://app2.kdcpc1.com`) tự động đọc được cookie `kdcpc1_sso` ngay trong request đầu tiên mà không cần redirect qua lại.
2. **Chuyển tiếp giữa các máy chủ**
   - Cookie dùng chung trên cùng máy chủ dù khác cổng. Khi khác máy chủ và ngoài miền cookie chung, cổng ID chỉ gắn `?sso_token=` cho đường dẫn kết thúc bằng `/sso/callback` đã được chấp thuận.
   - Chỉ nhận vé trên tuyến callback, xác minh trước khi lưu cookie, che tham số khỏi nhật ký và chuyển hướng ngay về đường dẫn sạch. Dùng HTTPS và cấu hình proxy tin cậy.
3. **Xác minh và thu hồi**
   - `verify_token_local()` kiểm tra chữ ký, hạn và quyền trong vé. Gọi `verify_token()` để xác minh trạng thái trên cổng.
   - Với vé có `sid`, SDK gọi `/api/verify` khi chưa có kết quả còn hạn. Mỗi tiến trình lưu tối đa 1.024 kết quả thành công trong tối đa 15 giây. Đặt `verify_ttl=0` để xác minh trực tuyến mỗi lần. Việc thu hồi có thể trễ đến hết thời gian lưu. Dù còn cache, SDK luôn kiểm tra hạn của vé.
   - Vé thiết bị không được chấp nhận chỉ dựa vào chữ ký khi mất kết nối, kể cả khi ứng dụng cũ bật `offline_fallback`. Kiểm tra kết nối đến cổng trước khi nâng cấp.
   - Vé cũ thiếu `sid` vẫn giữ hạn ban đầu. Ở chế độ tương thích, vé cũ dùng TTL mặc định 60 giây, TTL bằng 0 chỉ kiểm tra cục bộ và `offline_fallback=True` cho phép dùng vé cũ còn hạn khi lỗi kết nối. Bật `CPC1_SSO_STRICT_VERIFY=1` hoặc `raise_unavailable=True` để cả vé cũ cũng phải được kiểm tra trực tuyến với cache tối đa 15 giây.
   - Khi bật `raise_unavailable=True`, lỗi kết nối, HTTP 408, 429 hoặc 5xx làm SDK phát sinh `SSOVerificationUnavailable` sau khi hết đường xác minh khả dụng. Nếu tắt, SDK trả về `None` khi không thể xác minh vé thiết bị.

### Đặc tả định dạng chuỗi Token (`kdcpc1_sso`)

Chuỗi token gồm 2 phần ngăn cách bởi dấu chấm `.`:

```text
<payload_base64url_nopad>.<hmac_sha256_base64url_nopad>
```

- `payload_base64url_nopad`: Chuỗi JSON UTF-8 được mã hóa Base64 URL-safe bỏ dấu `=`.
- `hmac_sha256_base64url_nopad`: `HMAC-SHA256(key=SSO_SHARED_SECRET_utf8, msg=payload_base64url_nopad_ascii)`, mã hóa Base64 URL-safe bỏ dấu `=`.
- Các trường bên trong JSON Payload gốc:
  - `uid` (`int`): ID người dùng trên Cổng SSO.
  - `sub` (`str`): Tên đăng nhập chuẩn hóa (`username`).
  - `emp` (`str`): Mã nhân viên (`employee_code`, viết hoa, có thể rỗng).
  - `name` (`str`): Họ và tên đầy đủ.
  - `email` (`str`): Địa chỉ Email (chữ thường, có thể rỗng).
  - `phone` (`str`): Số điện thoại.
  - `dept` (`str`): Phòng ban / Đơn vị.
  - `title` (`str`): Chức danh.
  - `admin` (`bool`): Quyền Quản trị viên toàn cục trên Cổng SSO.
  - `apps` có giá trị `"*"` khi được cấp toàn bộ, `[]` khi chưa có quyền hoặc danh sách mã ứng dụng như `["sm2057p", "kho-gsp"]`.
  - `tv` (`int`): Phiên bản token (`token_version`), tăng lên mỗi khi đổi mật khẩu, khóa tài khoản, hạ quyền admin hoặc thu hẹp `allowed_apps`.
  - `sid` là mã phiên thiết bị do cổng cấp. Vé cũ có thể thiếu trường này.
  - `iat`, `exp` (`int`): Unix timestamp lúc cấp và lúc hết hạn.

API trả hồ sơ trong `user`. SDK bổ sung `expires_at` và `sid` từ vé đã xác minh. Dưới đây là ví dụ kết quả của `KDCPC1SSOClient.verify_token(tok)`.

```python
{
    "uid": 1,
    "username": "nguyenvana",
    "employee_code": "CPC1-0123",
    "full_name": "Nguyễn Văn A",
    "email": "vana@kdcpc1.com",
    "phone": "0912345678",
    "department": "Phòng Kinh doanh",
    "title": "Chuyên viên",
    "is_admin": False,
    "allowed_apps": "*" ,      # hoặc ["sm2057p", ...]
    "token_version": 2,
    "expires_at": 1800000000,  # exp gốc, tính bằng giây Unix
    "sid": "a" * 32,  # None nếu vé cũ không có mã thiết bị
}
```

---

## 3. Các Endpoint Chuẩn Của Cổng SSO (`id.kdcpc1.com`)

| Endpoint | Phương thức | Tham số / Header | Mô tả & Phản hồi |
| :--- | :---: | :--- | :--- |
| `/healthz` | `GET` | Không | Kiểm tra kết nối sống: `200 {"ok": true, "service": "kdcpc1_sso"}`. |
| `/sso/authorize` | `GET` | `?return_to=<url>&app=<slug>` | Nếu đã đăng nhập SSO & đủ quyền `app`: redirect `303` về `return_to` (kèm cookie `.kdcpc1.com` hoặc `?sso_token=`). Nếu chưa: chuyển sang `/login`. |
| `/login` | `GET` | `?return_to=<url>&app=<slug>&switch=1` | Dùng khi nút **"Đổi tài khoản khác"** trên app con muốn buộc mở lại màn hình chọn tài khoản SSO. |
| `/api/verify` | `GET`, `POST` | Header `Authorization: Bearer <tok>` + `?app=<slug>` *(hoặc JSON `{"token": "...", "app": "..."}`)* | `200 {"valid": true, "user": {...}}`<br>`401 {"valid": false, "reason": "invalid_or_expired" \| "user_inactive" \| "token_revoked"}`<br>`403 {"valid": false, "reason": "app_forbidden"}` |
| `/api/directory/users` | `GET` | Header `Authorization: Bearer <dir_tok>` + `?app=<slug>&include_inactive=0\|1` | Cổng Server-to-Server kéo danh bạ nhân sự có quyền `<slug>` (xác thực vé dịch vụ HMAC ngắn hạn `kdcpc1_dir_v1:`, TTL `60s`): `200 {"ok": true, "app": "...", "count": N, "users": [...]}` |
| `/logout` | `GET`, `POST` | `?return_to=<url>` | Xóa phiên & cookie `kdcpc1_sso` trên Cổng SSO, redirect `303` về `return_to` (nếu nằm trong whitelist) hoặc `/login`. |
| `/account?view=devices` | `GET` | Cookie SSO | Người dùng xem và thu hồi phiên trên thiết bị khác. Vé đã thu hồi bị từ chối với `401 session_revoked`. |
| `/account` | `GET` | Không | Trang tự đổi mật khẩu, cập nhật hồ sơ, Email OTP và đăng xuất mọi thiết bị của người dùng SSO. |

---

## 4. Biến Môi Trường Chuẩn Cho Web App Con (`.env`)

Thêm khối cấu hình sau vào `.env.example` của ứng dụng đích (tuyệt đối **không** commit khóa thật vào Git):

```env
# --- Kết nối Cổng đăng nhập dùng chung KDCPC1 ID ---
SSO_ENABLED=0
SSO_PORTAL_URL=https://id.kdcpc1.com
# Chạy song song Domain + LAN IP (mặc định auto: tự khớp cổng 3680 theo IP LAN của request; điền http://192.168.x.x:3680 nếu khác máy)
SSO_LAN_PORTAL_URL=auto
# URL nội bộ tùy chọn để backend gọi /api/verify nhanh không qua Internet (vd: http://127.0.0.1:3680)
SSO_INTERNAL_URL=
SSO_SHARED_SECRET=<chuoi_bi_mat_ngau_nhien_toi_thieu_32_ky_tu_trung_voi_cong_sso>
SSO_APP_SLUG=<ma_ung_dung_viet_thuong>
SSO_COOKIE_NAME=kdcpc1_sso
SSO_VERIFY_TTL=15
CPC1_SSO_STRICT_VERIFY=1

# Chế độ cấp tài khoản lần đầu vào app con:
#   active  = Tự động tạo user hoạt động ngay với vai trò SSO_DEFAULT_ROLE
#   pending = Tự động ghi nhận user nhưng khóa tạm (is_active=False) chờ Admin app phân quyền chi tiết
#   off     = Chỉ cho phép nhân sự đã được tạo sẵn tài khoản trong DB của app con
SSO_PROVISION_MODE=active
SSO_DEFAULT_ROLE=viewer
# Chỉ áp dụng cho tài khoản mới nếu chủ ứng dụng cho phép cấp quyền quản trị từ cổng
SSO_SYNC_ADMIN=0
SSO_ALLOW_LOCAL_LOGIN=1
SSO_AUTO_REDIRECT=0
```

---

## 5. Chuẩn Thiết Kế Module Tài Khoản & Backend Cho App Mới (Python / FastAPI)

### 5.1. Nguyên Tắc Phân Tầng 2 Lớp (2-Tier RBAC) & Khóa Ngoại Bất Biến

Khi thiết kế một ứng dụng mới trong hệ sinh thái `*.kdcpc1.com`, luôn tuân thủ 4 nguyên tắc kiến trúc sau:

1. **Tách bạch Định danh (Tầng 1) và Phân quyền Nghiệp vụ (Tầng 2):**
   - **Cổng SSO (`id.kdcpc1.com`)** quản lý tập trung mật khẩu `bcrypt`, Email OTP, Google OAuth2, thu hồi phiên (`token_version`) và quyền mở ứng dụng (`allowed_apps`).
   - **Bảng `users` của App con** chỉ lưu hồ sơ đồng bộ + vai trò/phạm vi nghiệp vụ đặc thù của riêng app đó (`role`, `permissions`, `province_scope`, khách hàng phụ trách...).
2. **Cấm tuyệt đối dùng `username` hay `employee_code` làm khóa ngoại:**
   - Mọi bảng nghiệp vụ (`orders`, `reports`, `customers`, `audit_logs`...) **bắt buộc nối khóa ngoại vào `users.id` (`INTEGER`)**. Nhờ đó khi Admin đổi `username` (ví dụ đổi mã tạm `u_010530` sang `lybh`) hoặc sửa `employee_code` trên Cổng SSO, toàn bộ dữ liệu lịch sử vẫn gắn đúng người 100%.
3. **Bắt buộc có cột `sso_uid` (`INTEGER UNIQUE NULLABLE`):**
   - Lưu `sso_info["uid"]` (ID số nguyên bất biến trên Cổng SSO). Kể cả khi Admin sửa đồng thời cả `username`, `employee_code` và `email` trên SSO, App con vẫn nhận ra đúng bản ghi `users` cũ và không bao giờ tạo nhầm tài khoản thứ 2 trắng quyền.
4. **Quy tắc Quản trị User trên App con:**
   - Cho phép Admin App con **tạo trước tài khoản không cần mật khẩu** → tự gán `password_hash = "!sso_only"` để phân quyền Tỉnh/Nhóm/Khách hàng trước khi nhân sự đăng nhập lần đầu.
   - Mở khóa cho Admin App con sửa được cả `username` và `employee_code` (kiểm tra chống trùng không phân biệt hoa/thường).
   - Đăng nhập dự phòng cục bộ (`POST /login`) chấp nhận nhập cả `username` lẫn `employee_code`.

### 5.2. Mẫu Schema Bảng `users` Chuẩn (SQLAlchemy 2.0)

```python
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

SSO_ONLY_HASH = "!sso_only"  # Đánh dấu user đăng nhập qua SSO, không có mật khẩu riêng

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sso_uid: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    employee_code: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)

    password_hash: Mapped[str] = mapped_column(String(200), default=SSO_ONLY_HASH)
    role: Mapped[str] = mapped_column(String(32), default="viewer")       # admin / manager / viewer
    permissions: Mapped[str] = mapped_column(Text, default="[]")          # JSON list quyền chi tiết
    scope_json: Mapped[str] = mapped_column(Text, default="")             # Phạm vi Tỉnh / Đơn vị (tùy app)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
```

### 5.3. Khởi tạo SDK Client & Hàm Đồng bộ `sync_or_provision_sso_user()`

```python
from typing import Any, Callable
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .kdcpc1_sso import KDCPC1SSOClient

_client: KDCPC1SSOClient | None = None
_verify_transport: Callable[[str, str | None], tuple[int, dict[str, Any]]] | None = None
_directory_transport: Callable[[str, bool], tuple[int, dict[str, Any]]] | None = None

def set_verify_transport(fn: Callable[[str, str | None], tuple[int, dict[str, Any]]] | None) -> None:
    """Dùng trong pytest để giả lập phản hồi /api/verify không cần gọi mạng thật."""
    global _verify_transport, _client
    _verify_transport = fn
    _client = None

def set_directory_transport(fn: Callable[[str, bool], tuple[int, dict[str, Any]]] | None) -> None:
    """Dùng trong pytest để giả lập phản hồi /api/directory/users không cần gọi mạng thật."""
    global _directory_transport, _client
    _directory_transport = fn
    _client = None

def get_sso_client(settings) -> KDCPC1SSOClient | None:
    global _client
    if not (settings.SSO_ENABLED and settings.SSO_PORTAL_URL and len(settings.SSO_SHARED_SECRET.encode("utf-8")) >= 32):
        return None
    if _client is None:
        _client = KDCPC1SSOClient(
            portal_url=settings.SSO_PORTAL_URL,
            verify_url=getattr(settings, "SSO_INTERNAL_URL", "") or None,
            shared_secret=settings.SSO_SHARED_SECRET,
            app_slug=settings.SSO_APP_SLUG,
            cookie_name=settings.SSO_COOKIE_NAME,
            verify_ttl=settings.SSO_VERIFY_TTL,
            offline_fallback=False,
            fallback_verify_url="",  # Chỉ dùng máy chủ đã cấu hình
            raise_unavailable=True,
            verify_transport=_verify_transport,
            directory_transport=_directory_transport,
        )
    return _client

def sync_or_provision_sso_user(db: Session, sso_info: dict[str, Any], settings) -> tuple[User | None, str | None]:
    """Khớp tài khoản theo sso_uid -> employee_code -> email -> username; chống tách đôi khi đổi tên trên SSO."""
    uname = str(sso_info.get("username") or "").strip()
    if not uname:
        return None, "Dữ liệu từ Cổng SSO thiếu tên đăng nhập."
    raw_uid = sso_info.get("uid")
    sso_uid = int(raw_uid) if isinstance(raw_uid, int) or (str(raw_uid or "").isdigit() and int(raw_uid) > 0) else None
    emp = str(sso_info.get("employee_code") or "").strip().upper() or None
    email = str(sso_info.get("email") or "").strip().lower() or None
    fname = str(sso_info.get("full_name") or "").strip()
    is_sso_admin = bool(sso_info.get("is_admin", False))

    u: User | None = None
    matched_by_uid = False
    if sso_uid is not None:
        u = db.scalar(select(User).where(User.sso_uid == sso_uid))
        matched_by_uid = u is not None
    if u is None and emp:
        cand = db.scalar(select(User).where(func.upper(User.employee_code) == emp))
        if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
            u = cand
    if u is None and email:
        cand = db.scalar(select(User).where(func.lower(User.email) == email))
        if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
            u = cand
    if u is None:
        for u_cand in ([uname.lower(), uname[2:].lower()] if uname.lower().startswith("u_") else [uname.lower()]):
            cand = db.scalar(select(User).where(func.lower(User.username) == u_cand))
            if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
                u = cand
                break

    if u is not None:
        if sso_uid and u.sso_uid != sso_uid and not db.scalar(select(User.id).where(User.sso_uid == sso_uid, User.id != u.id)):
            u.sso_uid = sso_uid
        # Tự cập nhật sang username mới trên SSO (tránh đè mã 010xxx bằng tiền tố tạm u_010xxx)
        target_u = uname.lower()
        is_temp_prefix = target_u.startswith("u_") and target_u[2:] == u.username.lower()
        if (matched_by_uid or u.password_hash == SSO_ONLY_HASH) and not is_temp_prefix and u.username.lower() != target_u:
            if not db.scalar(select(User.id).where(func.lower(User.username) == target_u, User.id != u.id)):
                u.username = target_u
        if fname and u.full_name != fname:
            u.full_name = fname
        if email and u.email != email and not db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != u.id)):
            u.email = email
        if emp and u.employee_code != emp and not db.scalar(select(User.id).where(func.upper(User.employee_code) == emp, User.id != u.id)):
            u.employee_code = emp
        # Giữ quyền của tài khoản hiện có trong ứng dụng.
        db.commit()
        if not u.is_active:
            return None, f"Tài khoản '{u.username}' đang bị khóa hoặc chờ cấp quyền dữ liệu."
        return u, None

    pm = settings.SSO_PROVISION_MODE
    if pm == "off":
        return None, f"Tài khoản '{uname}' chưa được khai báo trên hệ thống này."
    role = "admin" if (settings.SSO_SYNC_ADMIN and is_sso_admin) else settings.SSO_DEFAULT_ROLE
    is_active = True if role == "admin" else (pm != "pending")
    u = User(
        sso_uid=sso_uid,
        username=uname.lower(),
        employee_code=emp,
        full_name=fname or uname,
        email=email,
        password_hash=SSO_ONLY_HASH,
        role=role,
        is_active=is_active,
        must_change_password=False,
    )
    db.add(u)
    db.commit()
    if not is_active:
        return None, f"Tài khoản '{u.username}' đã được ghi nhận. Vui lòng chờ Quản trị viên duyệt phân quyền."
    return u, None
```

### 5.4. Adaptive Secure Cookie & Ba Route Bắt Buộc (`/auth/sso/login`, `/auth/sso/callback`, `/logout`)

Để chạy song song trên cả tên miền HTTPS (`https://<app>.kdcpc1.com`) và mạng LAN HTTP (`http://192.168.x.x:<port>`), đặt `SessionMiddleware(..., https_only=False)` kèm lớp bọc tự gắn `; Secure` khi đi qua HTTPS:

```python
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from .kdcpc1_sso import SSOVerificationUnavailable, remaining_seconds, resolve_portal_url_for_host

class ProxySecureCookieMiddleware:
    """Tự động gắn cờ Secure cho cookie phiên cục bộ khi đi qua HTTPS Proxy, giữ HTTP thường cho LAN."""
    def __init__(self, app, cookie_name: str = "app_session"):
        self.app = app
        self.prefix = f"{cookie_name}="

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not _is_https(Request(scope)):
            await self.app(scope, receive, send)
            return
        async def _send(message):
            if message["type"] == "http.response.start":
                hdrs = []
                for k, v in message.get("headers", []):
                    if k.lower() == b"set-cookie":
                        s = v.decode("latin-1")
                        if s.startswith(self.prefix) and "; secure" not in s.lower():
                            v = (s + "; Secure").encode("latin-1")
                    hdrs.append((k, v))
                message = {**message, "headers": hdrs}
            await send(message)
        await self.app(scope, receive, _send)

router = APIRouter()

def _is_https(request: Request) -> bool:
    xf_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return xf_proto == "https" or request.url.scheme == "https"

def _external_url(request: Request, path: str) -> str:
    proto = "https" if _is_https(request) else request.url.scheme
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    return f"{proto}://{host}{path}"

def _portal_url_for(request: Request) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    return resolve_portal_url_for_host(host, settings.SSO_PORTAL_URL, settings.SSO_LAN_PORTAL_URL)

@router.get("/auth/sso/login")
def sso_login_start(request: Request, switch: int = Query(0)):
    client = get_sso_client(settings)
    if client is None:
        return RedirectResponse("/login", status_code=303)
    portal_base = _portal_url_for(request)
    cb_url = _external_url(request, "/auth/sso/callback")
    if switch:
        q = urlencode({"return_to": cb_url, "app": client.app_slug or "", "switch": "1"})
        return RedirectResponse(f"{portal_base}/login?{q}", status_code=303)
    return RedirectResponse(client.login_url(cb_url, portal_url=portal_base), status_code=303)

def verify_for_request(client, ticket):
    try:
        return client.verify_token(ticket)
    except SSOVerificationUnavailable:
        raise HTTPException(503, "KDCPC1 ID tạm thời chưa phản hồi.",
                            headers={"Retry-After": "3"}) from None


@router.get("/auth/sso/callback")
def sso_callback(request: Request, sso_token: str = Query(""), db=Depends(get_db)):
    client = get_sso_client(settings)
    if client is None:
        return RedirectResponse("/login", status_code=303)

    tok = sso_token.strip() or request.cookies.get(client.cookie_name, "")
    sso_info = verify_for_request(client, tok)
    if sso_info is None or not remaining_seconds(sso_info):
        request.session.clear()
        raise HTTPException(401, "Phiên SSO không hợp lệ, đã hết hạn hoặc chưa được cấp quyền ứng dụng.")

    user, deny_err = sync_or_provision_sso_user(db, sso_info, settings)
    if deny_err or user is None:
        raise HTTPException(403, deny_err or "Tài khoản chưa được kích hoạt.")

    csrf_val = request.session.get("_csrf", "")
    request.session.clear()
    if csrf_val:
        request.session["_csrf"] = csrf_val
    request.session["uid"] = user.id
    request.session["auth_source"] = "sso"
    request.session["sso_sub"] = sso_info["username"]
    request.session["sso_uid"] = str(sso_info["uid"])
    request.session["sso_exp"] = sso_info["expires_at"]

    resp = RedirectResponse("/", status_code=303)
    if sso_token.strip():
        resp.set_cookie(
            key=client.cookie_name,
            value=sso_token.strip(),
            max_age=remaining_seconds(sso_info),
            httponly=True,
            samesite="lax",
            secure=_is_https(request),
            path="/",
        )
    return resp

@router.api_route("/logout", methods=["GET", "POST"])
async def logout(request: Request):
    if request.method == "POST":
        form = await request.form()
        verify_csrf(request, str(form.get("csrf_token") or ""))
    else:
        if (request.headers.get("sec-fetch-site") or "").strip().lower() == "cross-site":
            raise HTTPException(403, "Từ chối yêu cầu đăng xuất chéo miền.")

    client = get_sso_client(settings)
    was_sso = (request.session.get("auth_source") == "sso") or bool(client and request.cookies.get(client.cookie_name))
    if client and request.cookies.get(client.cookie_name):
        client.clear_cache(request.cookies[client.cookie_name])
    request.session.clear()
    if client is not None and was_sso:
        portal_base = _portal_url_for(request)
        ret = _external_url(request, "/login?local=1")
        resp = RedirectResponse(client.logout_url(ret, portal_url=portal_base), status_code=303)
        resp.delete_cookie(key=client.cookie_name, path="/")
        return resp
    return RedirectResponse("/login", status_code=303)
```

Trong hàm kiểm tra quyền truy cập, nếu `auth_source` là `sso`, hãy gọi `verify_for_request` trên cookie hiện tại trước khi đọc dữ liệu nghiệp vụ. Kiểm tra thêm trạng thái tài khoản và quyền cục bộ của ứng dụng.

```python
def verify_existing_sso_session(request, client):
    info = verify_for_request(client, request.cookies.get(client.cookie_name))
    if (not info or str(info["uid"]) != request.session.get("sso_uid")
            or info["expires_at"] != request.session.get("sso_exp")):
        request.session.clear()
        raise HTTPException(401, "Cần xác thực lại với KDCPC1 ID.")
    return info
```

Khi cổng tạm mất kết nối, trả 503 và cho phép thử lại mà vẫn giữ phiên ứng dụng. Nếu đã bật đăng nhập dự phòng, giữ trang và biểu mẫu nội bộ truy cập được ngay cả khi trình duyệt còn cookie SSO. Vẫn yêu cầu xác thực nội bộ và CSRF.

---

## 6. Chuẩn Giao Diện Trang Đăng Nhập Đồng Bộ KDCPC1 ID (Rút Gọn Độc Lập)

> **Gợi ý:** Khung dưới đây là bản rút gọn tự chứa 1 file dành cho các ứng dụng chỉ muốn đồng bộ nhanh trang `login.html`. Nếu bạn muốn chuẩn hóa **toàn bộ giao diện ứng dụng con** (Header sáng nối Kho App SSO, User Menu, Bảng dữ liệu, KPI, Tab WAI-ARIA, Modal `<dialog>`, bộ Logo/Favicon chính thức), hãy sử dụng trọn bộ **`sdk/ui-kit/`** kèm đặc tả tại **`sdk/WEBAPP_UI_GUIDE.md`**.

Để các ứng dụng con có nhận diện đồng bộ với Cổng **KDCPC1 ID** mà không cần chép toàn bộ file CSS lớn của cổng trung tâm, hãy áp dụng đúng bảng token màu chuẩn (đạt tương phản WCAG 2.2 AA) và khung `login.html` gọn nhẹ dưới đây:

### 6.1. Bảng Mã Màu Thương Hiệu Chuẩn KDCPC1 ID

| Vai trò hiển thị | Mã màu | Quy tắc sử dụng |
| :--- | :---: | :--- |
| Thanh điểm nhấn đỉnh thẻ / Header | `#3db6b8` | `border-top: 4px solid #3db6b8` trên thẻ đăng nhập & `3px` trên Header chính |
| Nút hành động chính (Primary CTA) | `#1f7f85` | Nền nút chính chữ trắng (`hover: #1a666c`, `active: #185258`) |
| Liên kết & Nhãn nhấn thương hiệu | `#1a666c` | Link phụ *"Đổi tài khoản khác"*, huy hiệu SSO (nền nhạt `#f0fafa`) |
| Nền trang đăng nhập (`auth-bg`) | `#f4f8f9` | Kèm 2 quầng sáng nhẹ `radial-gradient` màu `rgba(61,182,184,0.14)` |
| Viền thẻ / Viền ô nhập liệu | `#d8e3e8` / `#8291a6` | Viền thẻ `#d8e3e8`, viền input `1px solid #8291a6`, focus ring `#1f7f85` |

### 6.2. Khung `login.html` Mẫu Gọn Nhẹ (Tự Chứa CSS, Không Phụ Thuộc Thư Viện)

```html
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Đăng nhập — {{ app_title }}</title>
  <style>
    :root { --b400:#3db6b8; --b600:#1f7f85; --b700:#1a666c; --bg:#f4f8f9; --ink:#0f172a; --muted:#475569; --bd:#d8e3e8; --ctrl:#8291a6; }
    * { box-sizing:border-box; }
    input::-ms-reveal, input::-ms-clear { display:none !important; }
    body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:16px;
      font-family:"Segoe UI",Inter,system-ui,sans-serif; color:var(--ink); background:var(--bg);
      background-image:radial-gradient(circle at 14% 16%,rgba(61,182,184,.14),transparent 40%),radial-gradient(circle at 86% 84%,rgba(31,127,133,.09),transparent 44%); }
    .card { width:100%; min-width:0; max-width:448px; overflow-wrap:anywhere; background:#fff; border:1px solid var(--bd); border-top:4px solid var(--b400);
      border-radius:16px; box-shadow:0 1px 2px rgba(15,23,42,.04),0 8px 24px -14px rgba(11,42,47,.14); overflow:hidden; }
    .hd { padding:24px 24px 16px; text-align:center; border-bottom:1px solid #f1f5f9; }
    .hd h1 { margin:8px 0 4px; font-size:20px; font-weight:700; }
    .hd p { margin:0; font-size:12.5px; color:var(--muted); }
    .bd { padding:24px; display:flex; flex-direction:column; gap:14px; }
    .alert { padding:10px 12px; border-radius:10px; font-size:13px; background:#fff1f2; border:1px solid #fda4af; color:#9f1239; }
    .btn { display:inline-flex; align-items:center; justify-content:center; gap:8px; width:100%; min-height:44px; text-align:center;
      padding:8px 16px; border-radius:10px; font-size:14px; font-weight:600; text-decoration:none; border:1px solid transparent; cursor:pointer; }
    .btn-primary { background:var(--b600); color:#fff; }
    .btn-primary:hover { background:var(--b700); }
    .btn-dark { background:#1e293b; color:#fff; }
    .link { color:var(--b700); font-size:12.5px; font-weight:600; text-decoration:none; }
    .link:hover { text-decoration:underline; }
    .lbl { display:block; font-size:13px; font-weight:600; margin-bottom:5px; }
    .inp { width:100%; min-height:40px; padding:8px 12px; border:1px solid var(--ctrl); border-radius:10px; font-size:14px; }
    @media (max-width: 639.98px), (pointer: coarse), (any-pointer: coarse) {
      .inp { min-height:44px; font-size: max(16px, 1rem); }
    }
    .inp:focus { outline:none; border-color:var(--b600); box-shadow:0 0 0 3px rgba(40,156,160,.22); }
    details { border-top:1px solid #e2e8f0; padding-top:12px; }
    summary { cursor:pointer; font-size:12.5px; font-weight:600; color:var(--muted); user-select:none; }
  </style>
</head>
<body>
  <main class="card">
    <div class="hd">
      <img src="/static/images/cpc1-logo.png" alt="CPC1" width="56" height="56" onerror="this.style.display='none'">
      <h1>{{ app_title }}</h1>
      <p>Hệ thống thuộc hệ sinh thái <strong style="color:#1a666c">*.kdcpc1.com</strong></p>
    </div>
    <div class="bd">
      {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}

      {% if sso_enabled %}
      <a href="/auth/sso/login" class="btn btn-primary">Đăng nhập bằng KDCPC1 ID (SSO)</a>
      <div style="text-align:center">
        <a href="/auth/sso/login?switch=1" class="link">Đổi sang tài khoản KDCPC1 ID khác</a>
      </div>

      {% if allow_local_login %}
      <details {% if force_local %}open{% endif %}>
        <summary>Đăng nhập mật khẩu dự phòng nội bộ (Admin / Offline)</summary>
        <form method="post" action="/login" style="margin-top:12px;display:flex;flex-direction:column;gap:10px">
          <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
          <div><label class="lbl" for="u">Tài khoản hoặc Mã NV</label><input id="u" name="username" required autocomplete="username" class="inp"></div>
          <div><label class="lbl" for="p">Mật khẩu</label><input id="p" name="password" type="password" required autocomplete="current-password" class="inp"></div>
          <button type="submit" class="btn btn-dark">Đăng nhập nội bộ</button>
        </form>
      </details>
      {% endif %}

      {% else %}
      <form method="post" action="/login" style="display:flex;flex-direction:column;gap:12px">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <div><label class="lbl" for="u2">Tài khoản hoặc Mã NV</label><input id="u2" name="username" required autofocus autocomplete="username" class="inp"></div>
        <div><label class="lbl" for="p2">Mật khẩu</label><input id="p2" name="password" type="password" required autocomplete="current-password" class="inp"></div>
        <button type="submit" class="btn btn-primary">Đăng nhập</button>
      </form>
      {% endif %}
    </div>
  </main>
</body>
</html>
```

---

## 7. Tích Hợp Cho Web App Ngoài Python (Node.js / Next.js / PHP / Go)

Với các ứng dụng không viết bằng Python, không cần dùng `kdcpc1_sso.py`; chỉ cần kết nối theo đúng giao thức chuẩn:

1. **Bắt đầu đăng nhập:**
   Chuyển hướng trình duyệt tới:
   `https://id.kdcpc1.com/sso/authorize?return_to=https://<ten_mien_app>/auth/sso/callback&app=<app_slug>`
2. **Nhận Callback & Đọc Token**
   Lấy token từ query `?sso_token=` (khi cổng chuyển tiếp giữa hai máy chủ khác miền cookie) hoặc từ cookie `kdcpc1_sso` (nếu chung `*.kdcpc1.com`).
3. **Xác minh trên cổng cho mỗi yêu cầu được bảo vệ. Có thể kiểm tra cục bộ trước khi gọi cổng.**
   - **Bắt buộc kiểm tra trực tuyến với đúng mã ứng dụng.**
     ```javascript
     const res = await fetch(`${process.env.SSO_PORTAL_URL}/api/verify?app=${process.env.SSO_APP_SLUG}`, {
       headers: { Authorization: `Bearer ${token}` },
       signal: AbortSignal.timeout(2500),
     });
     if (res.status === 408 || res.status === 429 || res.status >= 500) throw new Error("sso_unavailable");
     const data = await res.json();
     if (!res.ok || data.valid !== true) throw new Error(data.reason || "sso_invalid");
     const ssoUser = data.user; // { uid, username, employee_code, full_name, email, is_admin, allowed_apps, token_version }
     ```
   - **Bước tùy chọn trước khi gọi API.** Chỉ kiểm tra chữ ký và hạn cục bộ sẽ không phát hiện thiết bị bị thu hồi.
     ```javascript
     import crypto from "node:crypto";

     export function verifyKdcpc1TokenLocal(token, sharedSecret, appSlug) {
       if (!token || !token.includes(".")) return null;
       const [rawB64, sigB64] = token.split(".", 2);
       const expected = crypto
         .createHmac("sha256", Buffer.from(sharedSecret, "utf8"))
         .update(rawB64, "ascii")
         .digest("base64url");
       const a = Buffer.from(sigB64);
       const b = Buffer.from(expected);
       if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;

       const payload = JSON.parse(Buffer.from(rawB64, "base64url").toString("utf8"));
       if (!payload || (payload.exp || 0) <= Math.floor(Date.now() / 1000)) return null;

       const apps = payload.apps;
       if (appSlug) {
         if (apps === null || apps === undefined || apps === "" || apps === "none") return null;
         if (apps !== "*") {
           const list = (Array.isArray(apps) ? apps : String(apps).split(","))
             .map((s) => String(s).trim().toLowerCase())
             .filter((s) => s && s !== "none");
           if (!list.includes("*") && !list.includes(appSlug.toLowerCase())) return null;
         }
       }
       return payload;
     }
     ```

---

## 8. Xuất Danh Sách User Từ Web App Đang Có Để Nhập Vào Cổng SSO

Khi tích hợp một **Web App đang vận hành sẵn** (đã có bảng `users` riêng) vào Cổng **KDCPC1 ID**, ứng dụng con cần cung cấp một nút **"Xuất Excel cho Cổng SSO"** (chỉ dành cho `admin`) để trích xuất danh sách nhân sự hiện hữu sang đúng mẫu Excel **11 cột** của Cổng SSO, sau đó nhập vào trang `/admin` của Cổng SSO bằng chế độ **Hợp nhất (`consolidate`)**.

### 8.1. Đặc Tả Chuẩn 11 Cột Excel Của Cổng SSO (`.xlsx`)

Sheet đầu tiên của tệp `.xlsx` phải có dòng tiêu đề (dòng 1) khớp chính xác 11 cột sau:

| STT | Tiêu đề cột chuẩn | Bắt buộc | Quy tắc kiểm tra trên Cổng SSO | Giá trị xuất khuyến nghị từ Web App con |
| :-: | :--- | :-: | :--- | :--- |
| 1 | `Mã NV` | Tùy chọn | In hoa `^[A-Z0-9_-]{2,32}$`, không trùng dạng SĐT `0xxxxxxxxx`, duy nhất | `user.employee_code` (nếu có) hoặc `""` |
| 2 | `Username *` | **Có** | Chữ thường `^[a-z][a-z0-9._-]{1,63}$`, bắt đầu bằng chữ cái, **không** chứa `@`, duy nhất | Chuẩn hóa từ `user.username` (xem hàm `_to_sso_username` bên dưới) |
| 3 | `Họ và Tên *` | **Có** | Chuỗi khác rỗng | `user.full_name` (nếu trống thì lấy `user.username`) |
| 4 | `Số điện thoại` | Tùy chọn | 10 chữ số bắt đầu bằng `0` (hoặc `+84`), duy nhất; nên định dạng ô Text `@` | `user.phone` hoặc `""` |
| 5 | `Email` | Tùy chọn | Chữ thường, đúng định dạng `name@domain.tld` (`<= 200` ký tự), duy nhất | `user.email` hoặc `""` |
| 6 | `Phòng ban` | Tùy chọn | Văn bản tự do | `user.department` / tên chi nhánh / `""` |
| 7 | `Chức vụ` | Tùy chọn | Văn bản tự do | Chức danh hoặc ghi chú vai trò cũ, ví dụ `SM2057P (manager)` |
| 8 | `Mật khẩu khởi tạo` | Tùy chọn | Nếu nhập phải `>= 6` ký tự; **để trống `""`** khi xuất từ Web App con | **Luôn xuất `""`** *(Tuyệt đối không xuất `password_hash` / `bcrypt`)* |
| 9 | `Quyền App` | Tùy chọn | `"*"`, `"none"`, hoặc danh sách `slug` cách nhau dấu phẩy | Điền `<app_slug>` của ứng dụng đang xuất |
| 10 | `Vai trò` | Tùy chọn | `"admin"` (quản trị Cổng SSO) hoặc `"user"` (nhân sự thường) | Điền `"user"` kể cả cho quản trị viên ứng dụng con |
| 11 | `Đang hoạt động` | Tùy chọn | `"1"` / `"true"` (hoạt động) hoặc `"0"` / `"false"` (khóa) | `"1"` nếu `user.is_active` bật, ngược lại `"0"` |

### 8.2. Mẫu API Xuất Excel Trên Web App Python (FastAPI + `openpyxl`)

```python
import io, re
from datetime import datetime
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

router = APIRouter()

SSO_EXPORT_HEADERS = [
    "Mã NV",
    "Username *",
    "Họ và Tên *",
    "Số điện thoại",
    "Email",
    "Phòng ban",
    "Chức vụ",
    "Mật khẩu khởi tạo",
    "Quyền App",
    "Vai trò",
    "Đang hoạt động",
]

def _to_sso_username(raw_uname: str, used: set[str], app_slug: str) -> str:
    """Chuẩn hóa username sang [a-z][a-z0-9._-]{1,63}, bỏ phần @domain nếu username cũ là email và chống trùng."""
    base = (raw_uname or "").strip().lower()
    if "@" in base:
        base = base.split("@", 1)[0]
    s = re.sub(r"[^a-z0-9._-]", "_", base)
    if not s:
        s = f"user_{app_slug}"
    if not s[0].isalpha():
        s = "u_" + s
    if len(s) < 2:
        s = s + "0"
    s = s[:58]
    candidate = s
    idx = 2
    while candidate in used:
        suffix = f"_{idx}"
        candidate = f"{s[:64 - len(suffix)]}{suffix}"
        idx += 1
    used.add(candidate)
    return candidate

@router.get("/api/users/export-sso-excel")
def export_users_for_sso(db=Depends(get_db), _admin=Depends(require_admin)):
    """Chỉ Admin mới được phép xuất danh sách tài khoản sang định dạng chuẩn KDCPC1 ID."""
    users = get_all_local_users(db)  # Lấy danh sách user từ DB cục bộ
    app_slug = (settings.SSO_APP_SLUG or "my_app").strip().lower()

    wb = Workbook()
    ws = wb.active
    ws.title = f"Users_{app_slug}"
    ws.append(SSO_EXPORT_HEADERS)

    hdr_fill = PatternFill("solid", fgColor="1A666C")
    hdr_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(SSO_EXPORT_HEADERS) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center")

    used_unames: set[str] = set()
    for row_idx, u in enumerate(users, start=2):
        uname = _to_sso_username(u.username, used_unames, app_slug)
        ws.append([
            (getattr(u, "employee_code", "") or "").strip().upper(),
            uname,
            (getattr(u, "full_name", "") or "").strip() or u.username,
            (getattr(u, "phone", "") or "").strip(),
            (getattr(u, "email", "") or "").strip().lower(),
            (getattr(u, "department", "") or "").strip(),
            getattr(u, "title", "") or f"{app_slug.upper()} ({getattr(u, 'role', 'user')})",
            "",  # TUYỆT ĐỐI để trống mật khẩu / không xuất password_hash
            app_slug,  # Phạm vi của ứng dụng đang xuất
            "user",  # Quyền quản trị cổng do KDCPC1 ID quản lý
            "1" if getattr(u, "is_active", True) else "0",
        ])
        ws.cell(row=row_idx, column=4).number_format = "@"  # Giữ số 0 đầu cho SĐT

    for col, w in zip("ABCDEFGHIJK", (14, 20, 26, 15, 28, 18, 20, 18, 16, 12, 16)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    fname = f"sso_users_{app_slug}_{datetime.now():%Y%m%d_%H%M}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
```

### 8.3. Mẫu Xuất Excel Trên Web App Node.js (`exceljs`)

```javascript
import ExcelJS from "exceljs";

export async function buildSsoUsersWorkbook(users, appSlug) {
  const wb = new ExcelJS.Workbook();
  const ws = wb.addWorksheet(`Users_${appSlug}`);
  ws.addRow([
    "Mã NV", "Username *", "Họ và Tên *", "Số điện thoại", "Email",
    "Phòng ban", "Chức vụ", "Mật khẩu khởi tạo", "Quyền App", "Vai trò", "Đang hoạt động",
  ]);
  ws.getColumn(4).numFmt = "@";

  const used = new Set();
  for (const u of users) {
    let base = String(u.username || "").trim().toLowerCase().split("@")[0].replace(/[^a-z0-9._-]/g, "_");
    if (!base) base = `user_${appSlug}`;
    if (!/^[a-z]/.test(base)) base = `u_${base}`;
    if (base.length < 2) base += "0";
    base = base.slice(0, 58);
    let uname = base, i = 2;
    while (used.has(uname)) uname = `${base}_${i++}`;
    used.add(uname);

    ws.addRow([
      String(u.employee_code || "").trim().toUpperCase(),
      uname,
      String(u.full_name || u.username || "").trim(),
      String(u.phone || "").trim(),
      String(u.email || "").trim().toLowerCase(),
      String(u.department || "").trim(),
      String(u.title || `${appSlug.toUpperCase()} (${u.role || "user"})`),
      "", // Không xuất mật khẩu / password_hash
      appSlug,
      "user",
      u.is_active === false ? "0" : "1",
    ]);
  }
  return wb.xlsx.writeBuffer();
}
```

### 8.4. Quy Trình Nhập Vào Cổng SSO (`/admin`) Khi Gom Nhiều Web App

Sau khi tải file `.xlsx` từ Web App con, Quản trị viên mở trang `/admin` của **Cổng KDCPC1 ID** → chọn **Nhập Excel**:

1. **Chọn chế độ `Hợp nhất từ Web App con (consolidate)` (Khuyến nghị mặc định khi gom user từ các app đang có):**
   - **Tự động nhận diện cùng một người qua 4 định danh:** Khớp theo `Username` trước; nếu khác `Username` giữa các app cũ, Cổng SSO tự tìm tiếp theo `Email` → `Mã NV` → `Số điện thoại`.
   - **Cộng dồn quyền ứng dụng (`Quyền App`):** Nếu nhân sự đã có quyền `"sm2057p"` và file mới có `"kho-gsp"`, quyền tự động gộp thành `"sm2057p,kho-gsp"` (không làm mất quyền app cũ).
   - **An toàn mật khẩu & hồ sơ:**
     - Tài khoản **đã tồn tại** trên Cổng SSO: giữ nguyên mật khẩu hiện tại, giữ nguyên `Username` gốc trên SSO, chỉ điền bổ sung các trường hồ sơ còn trống (`Mã NV`, `SĐT`, `Email`, `Phòng ban`).
     - Tài khoản mới thiếu mật khẩu khởi tạo được gán mật khẩu ngẫu nhiên riêng và phải đổi mật khẩu khi đăng nhập lần đầu. Quản trị viên cần hướng dẫn người dùng thiết lập mật khẩu cá nhân.
2. **Xem trước (Preview) trước khi Lưu (Commit):**
   - Bấm **Xem trước** để kiểm tra số dòng tạo mới / cập nhật và xử lý dứt điểm các dòng báo lỗi trùng chéo định danh (nếu 2 tài khoản khác nhau trong app cũ dùng chung 1 Email hoặc SĐT).
   - Khi bấm **Xác nhận nhập**, Cổng SSO tự động tạo bản sao lưu DB (`truoc_import_excel`) trước khi ghi.
3. **Khác biệt với 2 chế độ còn lại trên Cổng SSO:**
   - `Cập nhật & Thêm mới (upsert)`: Ghi đè trực tiếp `Quyền App`, `Vai trò`, `Đang hoạt động` theo file Excel (dùng khi Phòng Nhân sự quản lý danh sách tổng từ Cổng SSO).
   - `Chỉ thêm mới (insert_only)`: Bỏ qua hoàn toàn các `Username` đã có trên Cổng SSO.

---

## 9. Đồng Bộ & Import Danh Sách User Từ Cổng SSO Vào Web App Con (Chiều SSO → App Con)

Nếu **Mục 8** dùng để đẩy danh sách nhân sự cũ từ App con lên Cổng SSO lúc mới sát nhập, thì **Mục 9** giải quyết chiều ngược lại (**Cổng SSO → Web App con**):
- Khi triển khai một **Web App mới** (hoặc khi Phòng Nhân sự vừa thêm nhân viên mới trên **KDCPC1 ID**), Quản trị viên Web App con cần một nút **"Đồng bộ User từ KDCPC1 ID"** ngay trong trang Quản trị User để kéo toàn bộ nhân sự được cấp quyền `<app_slug>` về bảng `users` cục bộ.
- Nhờ đó Admin App con có thể **phân quyền trước** (gán Tỉnh, Chi nhánh, Nhóm khách hàng, Vai trò...) cho hàng chục nhân sự ngay lập tức mà **không phải đợi từng người bấm đăng nhập lần đầu**, hoạt động kể cả khi đặt `SSO_PROVISION_MODE=off`.

### 9.1. Kênh 1 (Khuyến nghị) — Đồng Bộ Một Chạm Qua API `GET /api/directory/users` (Python / FastAPI)

**Cơ chế bảo mật Server-to-Server:**
- `KDCPC1SSOClient.fetch_directory_users()` tự động ký vé dịch vụ ngắn hạn (`TTL = 60s`) bằng `SSO_SHARED_SECRET` với tiền tố tách miền chữ ký `kdcpc1_dir_v1:` và `typ = "directory_sync"`.
- Cookie đăng nhập `kdcpc1_sso` của người dùng thông thường **bị từ chối tuyệt đối (`401`)** nếu cố gọi `/api/directory/users`; đồng thời Cổng SSO chỉ trả về các nhân sự có `allowed_apps` là `"*"` hoặc chứa đúng `<app_slug>` (tuyệt đối không trả `password_hash`).

```python
from typing import Any
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .kdcpc1_sso import _allows_app

router = APIRouter()

def upsert_users_from_sso_records(
    db: Session,
    records: list[dict[str, Any]],
    settings,
    default_role: str | None = None,
    sync_lock: bool = True,
) -> dict[str, int]:
    """Hợp nhất danh bạ từ SSO vào bảng users cục bộ; bảo toàn 100% role/permissions/scope của user đã có."""
    created = 0
    updated = 0
    skipped = 0
    fallback_role = (default_role or settings.SSO_DEFAULT_ROLE or "viewer").strip()

    for item in records:
        uname = str(item.get("username") or "").strip().lower()
        if not uname:
            skipped += 1
            continue
        raw_uid = item.get("uid")
        sso_uid = int(raw_uid) if isinstance(raw_uid, int) or (str(raw_uid or "").isdigit() and int(raw_uid) > 0) else None
        emp = str(item.get("employee_code") or "").strip().upper() or None
        email = str(item.get("email") or "").strip().lower() or None
        phone = str(item.get("phone") or "").strip() or None
        fname = str(item.get("full_name") or "").strip() or uname
        is_sso_admin = bool(item.get("is_admin", False))
        sso_active = bool(item.get("is_active", True))

        u: User | None = None
        matched_by_uid = False
        if sso_uid is not None:
            u = db.scalar(select(User).where(User.sso_uid == sso_uid))
            matched_by_uid = u is not None
        if u is None and emp:
            cand = db.scalar(select(User).where(func.upper(User.employee_code) == emp))
            if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
                u = cand
        if u is None and email:
            cand = db.scalar(select(User).where(func.lower(User.email) == email))
            if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
                u = cand
        if u is None:
            for u_cand in ([uname, uname[2:]] if uname.startswith("u_") else [uname]):
                cand = db.scalar(select(User).where(func.lower(User.username) == u_cand))
                if cand and (cand.sso_uid is None or cand.sso_uid == sso_uid):
                    u = cand
                    break

        if u is not None:
            if sso_uid and u.sso_uid != sso_uid and not db.scalar(select(User.id).where(User.sso_uid == sso_uid, User.id != u.id)):
                u.sso_uid = sso_uid
            is_temp_prefix = uname.startswith("u_") and uname[2:] == u.username.lower()
            if (matched_by_uid or u.password_hash == SSO_ONLY_HASH) and not is_temp_prefix and u.username.lower() != uname:
                if not db.scalar(select(User.id).where(func.lower(User.username) == uname, User.id != u.id)):
                    u.username = uname
            if fname and u.full_name != fname:
                u.full_name = fname
            if email and u.email != email and not db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != u.id)):
                u.email = email
            if emp and u.employee_code != emp and not db.scalar(select(User.id).where(func.upper(User.employee_code) == emp, User.id != u.id)):
                u.employee_code = emp
            if phone and hasattr(u, "phone") and u.phone != phone:
                u.phone = phone
            # Đồng bộ thông tin nhân sự, giữ nguyên quyền của tài khoản hiện có.
            if sync_lock and not sso_active:
                u.is_active = False
            updated += 1
        else:
            if not sso_active:
                skipped += 1
                continue
            role = "admin" if (settings.SSO_SYNC_ADMIN and is_sso_admin) else fallback_role
            db.add(User(
                sso_uid=sso_uid,
                username=uname,
                employee_code=emp,
                full_name=fname,
                email=email,
                phone=phone,
                password_hash=SSO_ONLY_HASH,
                role=role,
                is_active=True if role == "admin" else (settings.SSO_PROVISION_MODE != "pending"),
                must_change_password=False,
            ))
            created += 1

    db.commit()
    return {"created": created, "updated": updated, "skipped": skipped, "total_fetched": len(records)}

@router.post("/api/users/sync-from-sso")
def sync_users_from_sso(
    request: Request,
    include_inactive: int = Form(1),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    """Nút 'Đồng bộ User từ KDCPC1 ID' dành riêng cho Admin trên Web App con."""
    verify_csrf(request, csrf_token or request.headers.get("X-CSRF-Token") or "")
    client = get_sso_client(settings)
    if client is None:
        raise HTTPException(400, "Chưa bật cấu hình SSO_ENABLED hoặc thiếu khóa SSO_SHARED_SECRET.")
    try:
        records = client.fetch_directory_users(include_inactive=bool(include_inactive))
    except Exception as exc:
        raise HTTPException(502, f"Không thể kéo danh bạ từ Cổng SSO: {exc}")
    stats = upsert_users_from_sso_records(db, records, settings, sync_lock=True)
    return {"ok": True, **stats}
```

### 9.2. Mẫu Gọi API Đồng Bộ Danh Bạ Trên Web App Node.js / Next.js

```javascript
import crypto from "node:crypto";

export async function fetchSsoDirectoryUsers(portalUrl, sharedSecret, appSlug, includeInactive = false) {
  const now = Math.floor(Date.now() / 1000);
  const slug = String(appSlug || "").trim().toLowerCase();
  const payload = { typ: "directory_sync", app: slug, iat: now, exp: now + 60 };
  const rawB64 = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const sigB64 = crypto
    .createHmac("sha256", Buffer.from(sharedSecret, "utf8"))
    .update(`kdcpc1_dir_v1:${rawB64}`, "ascii")
    .digest("base64url");

  const base = String(portalUrl || "").replace(/\/+$/, "");
  const url = `${base}/api/directory/users?app=${encodeURIComponent(slug)}&include_inactive=${includeInactive ? 1 : 0}`;
  const res = await fetch(url, {
    headers: {
      Authorization: `Bearer ${rawB64}.${sigB64}`,
      Accept: "application/json",
      "User-Agent": "KDCPC1-SSO-SDK/1.2.0",
    },
    signal: AbortSignal.timeout(5000),
  });
  const body = await res.json();
  if (!res.ok || !body.ok) {
    throw new Error(body.reason || `sso_directory_http_${res.status}`);
  }
  return body.users; // [{ uid, username, employee_code, full_name, email, phone, department, title, is_admin, is_active, ... }]
}
```

### 9.3. Kênh 2 (Dự phòng Offline) — Nhập Từ File Excel Xuất Của Cổng SSO (`export.xlsx`)

Trong trường hợp máy chủ App con chạy ở môi trường mạng cách ly chưa thông kết nối HTTP trực tiếp tới Cổng SSO, Quản trị viên tải file **Xuất Excel** từ trang `/admin` của Cổng SSO (`GET /api/admin/users/export.xlsx` — đã có sẵn cột `SSO UID` và `Quyền App`) rồi tải lên App con qua API dự phòng dưới đây:

```python
import io
import openpyxl

@router.post("/api/users/import-from-sso-excel")
async def import_users_from_sso_excel(
    request: Request,
    file: UploadFile = File(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    """Nhập dự phòng trực tiếp file danh_sach_user_sso_*.xlsx xuất từ trang /admin của Cổng KDCPC1 ID."""
    verify_csrf(request, csrf_token or request.headers.get("X-CSRF-Token") or "")
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "Chỉ hỗ trợ tệp Excel .xlsx hoặc .xlsm xuất từ Cổng SSO.")

    wb = openpyxl.load_workbook(io.BytesIO(await file.read()), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    headers = [str(c or "").strip().lower() for c in next(rows, ())]
    col = {h: idx for idx, h in enumerate(headers) if h}

    def _val(r, *names: str) -> str:
        for n in names:
            i = col.get(n)
            if i is not None and i < len(r) and r[i] is not None:
                v = r[i]
                return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()
        return ""

    if not ("username" in col or "username *" in col):
        raise HTTPException(400, "Tệp Excel thiếu cột 'Username'.")

    app_slug = (settings.SSO_APP_SLUG or "").strip().lower()
    records: list[dict[str, Any]] = []
    for r in rows:
        uname = _val(r, "username", "username *").lower()
        if not uname:
            continue
        allowed = _val(r, "quyền app", "quyen app") or "*"
        if app_slug and not _allows_app(allowed, app_slug):
            continue
        uid_str = _val(r, "sso uid", "uid")
        act_str = _val(r, "đang hoạt động", "hoạt động").lower()
        records.append({
            "uid": int(uid_str) if uid_str.isdigit() else None,
            "username": uname,
            "employee_code": _val(r, "mã nv", "ma nv").upper(),
            "full_name": _val(r, "họ và tên", "họ và tên *") or uname,
            "phone": _val(r, "số điện thoại", "sđt"),
            "email": _val(r, "email").lower(),
            "department": _val(r, "phòng ban"),
            "title": _val(r, "chức vụ"),
            "is_admin": _val(r, "vai trò").lower() == "admin",
            "is_active": act_str not in ("0", "false", "no", "khóa", "inactive"),
        })

    stats = upsert_users_from_sso_records(db, records, settings, sync_lock=True)
    return {"ok": True, **stats}
```

---

## 10. Mẫu Viết Kiểm Thử Tự Động (`pytest`) Không Cần Chạy Cổng SSO Thật

Mọi Web App tích hợp KDCPC1 ID nên có ít nhất 1 file test xác minh chữ ký HMAC, từ chối `"none"` / sai `app_slug`, thu hồi phiên qua `verify_transport` và kéo danh bạ qua `directory_transport`:

```python
import base64, hashlib, hmac, json, time
from app.kdcpc1_sso import KDCPC1SSOClient

SECRET = "0123456789abcdef0123456789abcdef_secret_key"

def make_test_sso_token(secret: str = SECRET, **overrides) -> str:
    payload = {
        "uid": 10,
        "sub": "nvtest",
        "emp": "CPC1-999",
        "name": "Nhân Viên Test",
        "email": "nvtest@kdcpc1.com",
        "admin": False,
        "apps": "sm2057p",
        "tv": 1,
        "iat": int(time.time()),
        "exp": int(time.time()) + 3600,
        **overrides,
    }
    raw_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).rstrip(b"=").decode("ascii")
    sig_raw = hmac.new(secret.encode("utf-8"), raw_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig_raw).rstrip(b"=").decode("ascii")
    return f"{raw_b64}.{sig_b64}"

def test_sso_sdk_allows_revokes_and_fetches_directory():
    revoked = {"flag": False}
    def fake_verify(token: str, app_slug: str | None):
        if revoked["flag"]:
            return 401, {"valid": False, "reason": "token_revoked"}
        return 200, {"valid": True, "user": {"uid": 10, "username": "nvtest", "allowed_apps": ["sm2057p"], "token_version": 1}}

    def fake_directory(app_slug: str, include_inactive: bool):
        assert app_slug == "sm2057p"
        return 200, {
            "ok": True,
            "app": app_slug,
            "count": 1,
            "users": [{"uid": 10, "username": "nvtest", "employee_code": "CPC1-999", "full_name": "Nhân Viên Test", "is_active": True}],
        }

    client = KDCPC1SSOClient(
        "http://sso.local",
        SECRET,
        app_slug="sm2057p",
        verify_ttl=15,
        raise_unavailable=True,
        verify_transport=fake_verify,
        directory_transport=fake_directory,
    )
    tok = make_test_sso_token(sid="a" * 32)
    info = client.verify_token(tok)
    assert info["username"] == "nvtest" and info["sid"] == "a" * 32
    assert info["expires_at"] > time.time()

    # Vé dịch vụ đồng bộ danh bạ không bao giờ được chấp nhận làm token đăng nhập người dùng
    dir_tok = client.issue_directory_token()
    assert client.verify_token(dir_tok) is None
    assert client.fetch_directory_users()[0]["uid"] == 10

    # Token có apps="none" phải bị chặn ngay từ bước kiểm tra cục bộ
    tok_none = make_test_sso_token(apps="none")
    assert client.verify_token(tok_none) is None

    # Khi hết cache hoặc xóa cache, phiên bị thu hồi trên cổng SSO phải trả về None
    revoked["flag"] = True
    client.clear_cache()
    assert client.verify_token(tok) is None
```

---

## 11. Checklist Nghiệm Thu Bảo Mật Trước Khi Lên Production

- [ ] **Không import chéo repo:** Repo ứng dụng con chứa bản sao độc lập của `kdcpc1_sso.py`, chạy độc lập 100% kể cả khi tắt SSO (`SSO_ENABLED=0`).
- [ ] **Chuẩn Schema `users` & Khóa ngoại:** Bảng `users` có cột `sso_uid` (`unique nullable`), mọi bảng nghiệp vụ chỉ nối khóa ngoại vào `users.id` (tuyệt đối không nối vào `username` / `employee_code`).
- [ ] **Giao diện đăng nhập đồng bộ KDCPC1 ID:** Trang `login.html` dùng đúng viền `#3db6b8`, nút chính `#1f7f85`, nền `#f4f8f9`, có link đổi tài khoản `?switch=1` và khối `<details>` đăng nhập dự phòng nội bộ.
- [ ] **Khóa bí mật đủ mạnh:** `SSO_SHARED_SECRET` dài tối thiểu 32 byte, không lộ qua bất kỳ API `/api/meta` hay giao diện cấu hình nào (chỉ trả cờ boolean `has_shared_secret: true`).
- [ ] **Đăng ký `base_url` trên `/admin` cổng SSO:** Đã khai báo đúng `slug` và `base_url` để `/sso/authorize` và `/logout` cho phép redirect.
- [ ] **Xuất User sang SSO an toàn (chiều App con → SSO):** API `/api/users/export-sso-excel` bắt buộc kiểm tra quyền `admin`, chuẩn hóa `Username *` hợp lệ, cột `Mật khẩu khởi tạo` luôn rỗng `""` (không lộ `password_hash`), và nhập vào Cổng SSO bằng chế độ `consolidate`.
- [ ] **Kéo Danh bạ từ SSO về App con an toàn (chiều SSO → App con):** API `POST /api/users/sync-from-sso` (và nhập Excel dự phòng) bắt buộc kiểm tra quyền `admin` + `CSRF`, ánh xạ qua `sso_uid` trước tiên, và bảo toàn 100% `role` / `permissions` / `scope` cục bộ của tài khoản đã tồn tại.
- [ ] **Chặn `allowed_apps = "none"` / `""`:** Tuyệt đối không coi chuỗi rỗng hoặc `"none"` là `"*"` (đã xử lý sẵn trong `kdcpc1_sso.py`).
- [ ] **CSRF & Cookie Proxy:** Nút Đăng xuất trên giao diện dùng `<form method="post" action="/logout">` kèm `csrf_token`; đứng sau Cloudflare Tunnel / Nginx truyền đúng `X-Forwarded-Proto: https` để cookie bật cờ `Secure`.
- [ ] **Đồng bộ R2 / Backup (nếu có):** Các thao tác ghi `last_login` khi user đăng nhập SSO không được đánh dấu bẩn (`suppress_dirty`) làm kích hoạt đồng bộ DB đám mây không cần thiết.
