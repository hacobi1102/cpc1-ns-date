# Hướng dẫn Chuẩn Thiết kế Giao diện Web App Con — KDCPC1 UI Kit (`sdk/ui-kit/`)

> **Mục đích tài liệu:** Đây là đặc tả thiết kế giao diện độc lập (**Self-Contained Drop-in UI Guide**) dành cho **Lập trình viên** và **AI Coding Agent** (Antigravity, Cursor, Claude Code, Copilot...).
> Bộ **Enterprise Light Swiss v1.2** trong `sdk/ui-kit/` cung cấp giao diện đồng bộ với Cổng KDCPC1 ID. Có thể dùng độc lập với SDK xác thực.
>
> - **Mã màu nhận diện thương hiệu:** `#3db6b8` (KDCPC1 Teal) — Nút hành động chính: `#1f7f85` (đạt tương phản chữ trắng WCAG 2.2 AA `4.74:1`).
> - **Vận hành 100% LAN Offline:** Không gọi bất kỳ CDN font, icon hay script bên ngoài nào.
> - **Độc lập thư viện:** Chạy trọn vẹn **thuần CSS + Vanilla JS** (và tương thích song song 100% nếu Web App con có nạp thêm `tailwind.browser.js` v4).

---

### Tích hợp với SDK 1.2.0

Để người dùng chọn thời hạn trên cổng KDCPC1 ID khi đăng nhập. Ứng dụng con chỉ hiển thị hướng dẫn và dùng đúng hạn cổng đã cấp. Nếu cổng tạm mất kết nối, truyền `sso_unavailable=True` cho trang đăng nhập. Mẫu chỉ mở biểu mẫu dự phòng khi `allow_local_login` đã được bật. Xem [hướng dẫn xác minh phiên](SSO_INTEGRATION_GUIDE.md#sdk-120).

## 1. Cấu Trúc Bộ Gói `sdk/ui-kit/` & Quy Trình Chép 1 Chạm

Trong thư mục `sdk/` của repo `SSO-Login-CPC1` đã đóng gói sẵn trọn bộ tài sản giao diện dùng chung:

```text
sdk/
├── kdcpc1_sso.py                      # SDK xác thực Hybrid SSO & đồng bộ danh bạ
├── SSO_INTEGRATION_GUIDE.md           # Đặc tả Backend SSO, RBAC, Cookie & Đồng bộ User
├── WEBAPP_UI_GUIDE.md                 # Đặc tả Giao diện UI/UX chuẩn SSO (tài liệu này)
└── ui-kit/
    ├── css/
    │   └── kdcpc1-design-system.css   # Hệ biến màu, layout, form, bảng, tab, modal (WCAG 2.2 AA)
    ├── js/
    │   └── kdcpc1-ui.js               # Helper WAI-ARIA: User Menu, Tabs, Modal <dialog>, Mắt mật khẩu
    ├── images/
    │   ├── cpc1-logo.png              # Logo chính thức CPC1 (269x269 nền trong suốt)
    │   ├── favicon.ico                # Trọn bộ icon trình duyệt & PWA
    │   ├── favicon-16x16.png
    │   ├── favicon-32x32.png
    │   ├── apple-touch-icon.png
    │   ├── android-chrome-192x192.png
    │   ├── android-chrome-512x512.png
    │   └── site.webmanifest           # Manifest mẫu (chỉnh name / short_name theo tên App con)
    └── templates/
        ├── base.html                  # Khung HTML5 chuẩn tiếng Việt + skip-link + favicons
        ├── _header.html               # Header sáng viền #3db6b8 + liên kết Kho App SSO & User Menu
        ├── login.html                 # Trang đăng nhập Hybrid SSO + khối dự phòng nội bộ
        └── sample_app_page.html       # Trang mẫu nghiệp vụ: KPI, WAI-ARIA Tabs, Bộ lọc, Bảng, Modal
```

### Nâng cấp từng ứng dụng đang chạy

Các ứng dụng dùng bản sao UI Kit tiếp tục dùng phiên bản đã đóng gói. Trước khi nâng cấp, kiểm tra đường dẫn tệp tĩnh để phát hiện ứng dụng dùng chung CSS hoặc JS từ máy chủ khác. Thử trên môi trường riêng của từng ứng dụng.

- So sánh mẫu mới với template hiện có. Giữ nguyên URL, phương thức gửi, tên trường, CSRF, phân quyền, callback SSO và xử lý nghiệp vụ.
- Cập nhật CSS, JS và phần HTML tương ứng cùng đợt. Đổi phiên bản URL tệp tĩnh để tránh dùng lẫn bản cũ và mới. Giữ bản trước để có thể khôi phục cả bộ.
- Kiểm tra cả ô nhập ngoài các lớp `ds-*` vì quy tắc cỡ chữ di động áp dụng cả cho phần tử HTML chuẩn. Hoàn tất mục 7 và thử đăng nhập, chuyển ứng dụng, đăng xuất trước khi phát hành.

### Quy trình 3 bước đưa vào Web App con (FastAPI / Flask / Django / Express / Go...):
1. Chép `sdk/ui-kit/css/kdcpc1-design-system.css` → `static/css/`, `sdk/ui-kit/js/kdcpc1-ui.js` → `static/js/`, và `sdk/ui-kit/images/*` → `static/images/` của repo ứng dụng con (sửa trường `name` và `short_name` trong `static/images/site.webmanifest`).
2. Chép hoặc kế thừa cấu trúc từ `sdk/ui-kit/templates/` (`base.html`, `_header.html`, `login.html`, `sample_app_page.html`) vào thư mục `templates/` của ứng dụng con.
3. Chép `sdk/WEBAPP_UI_GUIDE.md` (cùng `sdk/SSO_INTEGRATION_GUIDE.md` nếu tích hợp xác thực SSO) vào thư mục `docs/` của repo con và giao việc cho AI theo Prompt mẫu ở Mục 2.

---

## 2. Prompt Mẫu Giao Việc Cho AI Coding Agent Tại Repo Đích

### Kịch bản A — Xây Mới Web App Con Từ Đầu (Chuẩn Hóa Cả SSO + Giao Diện Ngay Từ Đầu)

```text
Hãy đọc kỹ 2 tài liệu đặc tả WEBAPP_UI_GUIDE.md và SSO_INTEGRATION_GUIDE.md cùng bộ tài sản trong ui-kit/ (hoặc static/ và templates/), sau đó xây dựng ứng dụng mới với mã app_slug="<ten_slug_app>" và tên hiển thị "<Tên Ứng Dụng>".
Yêu cầu bắt buộc về Giao diện & UX:
1. Dùng trực tiếp kdcpc1-design-system.css, kdcpc1-ui.js và bộ logo/favicon CPC1 từ ui-kit/ (100% LAN Offline, tuyệt đối không gắn link CDN Google Fonts, Bootstrap, FontAwesome hay script ngoài).
2. Tuân thủ nghiêm ngặt quy tắc tương phản WCAG 2.2 AA tại Mục 3 của WEBAPP_UI_GUIDE.md: màu #3db6b8 chỉ dùng làm viền nhấn đỉnh 3px-4px (.ds-header, .ds-auth-card, .ds-kpi-card, .ds-dialog), cấm dùng #3db6b8 làm nền nút chữ trắng; mọi nút hành động chính dùng .ds-btn-primary (#1f7f85), viền ô nhập dùng .ds-input (#8291a6).
3. Dựng khung base.html và _header.html theo đúng mẫu chuẩn: có skip-link #main-content, logo cpc1-logo.png 36x36, điều hướng 1 tông sạch sẽ (.ds-nav-link), liên kết mở Kho App SSO ({{ sso_portal_url }}/), và User Dropdown gom gọn Hồ sơ KDCPC1 ID, Đổi tài khoản (/auth/sso/login?switch=1) cùng form POST /logout có csrf_token.
4. Các trang nghiệp vụ và quản trị áp dụng bố cục Enterprise Light Swiss như sample_app_page.html: tiêu đề trang (.ds-page-header), dải thẻ chỉ số (.ds-kpi-grid), phân chia khu vực bằng Tab ngang WAI-ARIA (role="tablist" data-ds-tabs) thay vì nhồi trang cuộn dài, bảng dữ liệu rộng thoáng (.ds-table-wrap + .ds-table), và form Thêm/Sửa mở bằng hộp thoại <dialog class="ds-dialog ds-dialog-lg">.
5. Mọi ô mật khẩu dùng .ds-pw-field kèm nút [data-pw-toggle] gắn sẵn SVG tĩnh (chống hiện 2 nút mắt trên Microsoft Edge); mọi biểu tượng dùng inline <svg aria-hidden="true"> (cấm cắt 2 chữ cái đầu tiếng Việt).
```

### Kịch bản B — Đồng Bộ / Tái Thiết Kế Giao Diện Cho Web App Đang Có Sẵn

```text
Hãy đọc kỹ file WEBAPP_UI_GUIDE.md và kiểm tra toàn bộ template/giao diện hiện có của repo này, sau đó nâng cấp đồng bộ giao diện sang chuẩn Enterprise Light Swiss v1.2 của KDCPC1 ID (#3db6b8 / #1f7f85).
Yêu cầu bắt buộc:
1. Tích hợp kdcpc1-design-system.css, kdcpc1-ui.js và bộ nhận diện cpc1-logo.png + favicons + site.webmanifest vào thư mục static/ của ứng dụng (giữ khả năng chạy 100% LAN Offline, gỡ bỏ các CDN font/icon bên ngoài nếu có).
2. Thay thế Header cũ rối màu bằng Header nền sáng (.ds-header viền đỉnh 3px #3db6b8) có logo CPC1, các mục điều hướng .ds-nav-link có aria-current="page", liên kết Kho App SSO và User Dropdown tinh gọn (bảo toàn 100% route, biến template và csrf_token hiện hữu).
3. Chuẩn hóa toàn bộ Card (.ds-card), Bảng dữ liệu (.ds-table-wrap + .ds-table), Thanh lọc (.ds-toolbar), Nút bấm (.ds-btn-*), Cảnh báo (.ds-alert-*) và Form nhập liệu (.ds-label, .ds-input, .ds-select, .ds-textarea) đạt tương phản WCAG 2.2 AA; chuyển các cột form hẹp gây chật bảng sang hộp thoại <dialog class="ds-dialog">.
4. Đảm bảo không làm thay đổi bất kỳ route API, tên trường input (attribute name), hay logic nghiệp vụ Backend nào; chạy lại toàn bộ bộ test tự động xác nhận không hồi quy.
```

---

## 3. Hệ Thống Màu Thương Hiệu & Quy Tắc Tương Phản WCAG 2.2 AA

> **QUY TẮC BẮT BUỘC VỀ MÀU `#3db6b8`:**
> Mã màu thương hiệu gốc `#3db6b8` (`--brand-400`) khi đặt trên nền trắng `#ffffff` chỉ đạt tỷ lệ tương phản **`2.45:1`** — **KHÔNG ĐẠT** chuẩn WCAG 2.2 AA cho văn bản (`≥ 4.5:1`) lẫn thành phần điều khiển (`≥ 3:1`).
> - **ĐƯỢC DÙNG `#3db6b8` cho:** Thanh điểm nhấn thương hiệu `3px–4px` ở đỉnh `.ds-header`, `.ds-auth-card`, `.ds-kpi-card`, `.ds-dialog`; hoặc nền huy hiệu đi kèm chữ tối đậm `#0b2a2f` (`6.19:1`).
> - **CẤM TUYỆT ĐỐI dùng `#3db6b8` cho:** Nền nút bấm có chữ trắng, hoặc màu chữ/liên kết đặt trên nền sáng. Nút chính chữ trắng **bắt buộc dùng `--brand-600` (`#1f7f85`, đạt `4.74:1`)** và liên kết văn bản dùng **`--brand-700` (`#1a666c`, đạt `6.64:1`)**.

### 3.1. Thang Màu Thương Hiệu (`--brand-*`)

| Biến CSS | Mã Hex | Tương phản vs `#ffffff` | Vai trò sử dụng chuẩn |
| :--- | :---: | :---: | :--- |
| `--brand-50` | `#f0fafa` | 1.06:1 | Nền mục menu đang chọn (`aria-current="page"`), nền hover dòng bảng |
| `--brand-100` | `#d7f3f3` | 1.17:1 | Nền tròn Avatar chữ cái đầu, huy hiệu `.ds-badge-brand`, hộp icon rỗng |
| `--brand-400` | `#3db6b8` | 2.45:1 | **Màu nhận diện gốc:** Viền đỉnh `3px–4px` trên Header, Thẻ Auth, KPI, Dialog |
| `--brand-500` | `#289ca0` | **3.31:1** | Đổ bóng quầng focus (`box-shadow` khi focus ô nhập) |
| `--brand-600` | `#1f7f85` | **4.74:1** | **Nền nút hành động chính (`.ds-btn-primary`)** chữ `#ffffff` & gạch chân Tab active |
| `--brand-700` | `#1a666c` | **6.64:1** | Trạng thái hover nút chính, màu chữ liên kết `.ds-link` & tiêu đề Tab đang chọn |
| `--brand-800` | `#185258` | **8.80:1** | Trạng thái nhấn giữ (active), màu chữ đậm trên nền `--brand-50` / `--brand-100` |
| `--brand-950` | `#0b2a2f` | **15.15:1** | Nền `.ds-skip-link` và chữ đậm đặt trên nền `#3db6b8` |

### 3.2. Bảng Màu Nền, Chữ, Viền & Trạng Thái Ngữ Nghĩa (Đạt Chuẩn AA 100%)

| Nhóm | Biến CSS | Mã Hex | Quy chuẩn hiển thị |
| :--- | :--- | :---: | :--- |
| Nền trang tổng thể | `--surface-page` | `#f4f8f9` | Nền xám xanh dịu mắt làm nổi bật các thẻ trắng `#ffffff` |
| Nền thẻ & Header | `--surface-card` | `#ffffff` | Mọi `.ds-header`, `.ds-card`, `.ds-kpi-card`, `.ds-dialog` |
| Nền phụ / Readonly | `--surface-muted` | `#f1f5f9` | Đầu bảng `thead th`, ô nhập `readonly`/`disabled`, thanh `.ds-tablist` |
| Chữ chính / Chữ phụ | `--ink-primary` / `-secondary` | `#0f172a` / `#475569` | Tương phản `17.85:1` và `7.58:1` trên nền trắng |
| Viền thẻ / Viền ô nhập | `--border-subtle` / `-control` | `#d8e3e8` / `#8291a6` | Viền input mảnh `1px solid #8291a6` (`3.21:1` — thanh thoát mà vẫn đạt WCAG 1.4.11) |
| Thành công (`Success`) | `--status-success` / `-bg` | `#047857` / `#ecfdf5` | Nút `.ds-btn-success`, cảnh báo `.ds-alert-success`, huy hiệu `.ds-badge-success` |
| Cảnh báo (`Warning`) | `--status-warning-ink` / `-bg` | `#92400e` / `#fffbeb` | Cảnh báo `.ds-alert-warning`, huy hiệu `.ds-badge-warning` |
| Nguy hiểm (`Danger`) | `--status-danger` / `-bg` | `#be123c` / `#fff1f2` | Nút xóa/thu hồi `.ds-btn-danger`, báo lỗi `.ds-alert-danger`, mục Đăng xuất |
| Thông tin (`Info`) | `--status-info-ink` / `-bg` | `#164e63` / `#ecfeff` | Hộp hướng dẫn nhẹ `.ds-alert-info` |

---

## 4. Quy Chuẩn Kiến Trúc Giao Diện Cho Web App Con

### 4.1. Header Sáng 1 Hàng & Kết Nối Hai Chiều Với Cổng SSO (`_header.html`)
- **Không dùng Header tối nặng hoặc nút nhiều màu "đèn giao thông":** Header luôn dùng `.ds-header` (nền trắng `#ffffff`, cao tối thiểu `60px`, viền đỉnh `3px solid #3db6b8`, dính đỉnh `sticky top: 0`).
- **Logo chuẩn:** Đặt `cpc1-logo.png` kích thước `36×36px` (`class="ds-brand-logo"`, `object-fit: contain`), không kéo méo hoặc đổi màu logo.
- Dưới 768 px, `.ds-nav-label` ẩn chữ. Đặt `aria-label` trên từng liên kết có biểu tượng và `aria-current="page"` trên trang hiện tại. Tên ứng dụng dài được rút gọn để giữ nút tài khoản. Dưới 360 px chỉ hiện logo ở vùng thương hiệu. Tên người dùng hiện trên thanh điều hướng từ 1024 px.
- **Liên kết hệ sinh thái SSO trong Header của App con:**
  1. Nút **Kho App SSO** trên thanh điều hướng trỏ về `{{ sso_portal_url }}/` (sử dụng hàm `resolve_portal_url_for_host` từ `kdcpc1_sso.py` để tự nhận đúng tên miền `https://id.kdcpc1.com` hoặc IP LAN `:3680`).
  2. Trong **User Dropdown** (`#user-menu-btn` + `#user-menu-panel`):
     - **Hồ sơ & Đổi mật khẩu:** Trỏ về `{{ sso_portal_url }}/account` khi đăng nhập qua SSO (hoặc `/account` cục bộ khi chạy độc lập).
     - Khi bật SSO, **Quản lý thiết bị** mở `{{ sso_portal_url }}/account?view=devices`. Việc xem và thu hồi phiên do cổng ID xử lý.
     - **Đổi tài khoản KDCPC1 ID:** Trỏ về `/auth/sso/login?switch=1`.
     - **Đăng xuất:** Bắt buộc bọc trong `<form method="post" action="/logout">` kèm `csrf_token`.

### 4.2. Tổ Chức Trang Nghiệp Vụ & Quản Trị (`sample_app_page.html`)
- **Chống quá tải trên một mặt phẳng:** Khi một trang quản trị hoặc nghiệp vụ có từ 2 nhóm chức năng trở lên (ví dụ: *Danh sách đơn hàng*, *Phân quyền nhân sự*, *Cấu hình*, *Nhật ký*), hãy tách bằng thanh **Tab ngang WAI-ARIA**:
  ```html
  <div class="ds-admin-tablist" role="tablist" aria-label="Phân mục" data-ds-tabs>
    <button type="button" role="tab" id="t1" aria-controls="p1" aria-selected="true" class="ds-admin-tab">Mục 1</button>
    <button type="button" role="tab" id="t2" aria-controls="p2" aria-selected="false" class="ds-admin-tab">Mục 2</button>
  </div>
  ```
  `kdcpc1-ui.js` sẽ tự động kích hoạt chuyển tab bằng chuột và phím mũi tên `Trái` / `Phải` / `Home` / `End` nhờ thuộc tính `data-ds-tabs`.
- **Bảng dữ liệu toàn chiều rộng + Form trong `<dialog>`:** Không chia cột hẹp đặt form Thêm/Sửa nằm cố định bên cạnh bảng nhiều cột (gây tràn ngang bảng và cụt chữ input). Hãy dành 100% chiều ngang thẻ cho `.ds-toolbar` + `.ds-table-wrap`, còn thao tác Thêm/Sửa mở bằng `<dialog class="ds-dialog ds-dialog-lg">`.

### 4.3. Quy Chuẩn Ô Mật Khẩu, Nhãn Form & Biểu Tượng Vector
1. **Mọi `<input>`, `<select>`, `<textarea>` bắt buộc có `<label for="...">`:** Với ô tìm kiếm nhanh trên thanh công cụ, dùng `<label for="..." class="sr-only">` để giữ gọn giao diện mà vẫn đạt chuẩn trình đọc màn hình.
2. **Chống lỗi 2 con mắt mật khẩu trên Windows / Microsoft Edge:**
   - `kdcpc1-design-system.css` đã chặn `input::-ms-reveal, input::-ms-clear`.
   - Mọi ô mật khẩu có nút ẩn/hiện phải đặt trong `<div class="ds-pw-field">` và chèn sẵn `<svg>` tĩnh bên trong `<button type="button" class="ds-icon-btn" data-pw-toggle="id_input">` (như trong `templates/login.html`) để không nháy trắng trước khi JS chạy.
3. **Biểu tượng Inline SVG sắc nét:** Dùng trực tiếp `<svg viewBox="0 0 24 24" ... aria-hidden="true">`. Tuyệt đối không cắt 2 ký tự đầu của từ tiếng Việt có dấu để làm icon giả (ví dụ cắt `"Báo cáo"` thành `"BÁ"`).
4. **Đồng bộ chiều rộng khung & Chống tự động zoom khi nhập trên iPhone (iOS Safari):**
   - Mọi trang có Header dùng chung `.ds-container` (`max-width: 80rem` / `1280px`, đệm ngang thích ứng `16px` → `24px` → `32px`) và `.ds-main` để trục lề trái–phải thẳng hàng tuyệt đối với Cổng SSO; mọi trang xác thực dùng `.ds-auth-card` (`max-width: 28rem` / `448px`, logo `56×56px`).
   - Dưới 640 px hoặc khi thiết bị có con trỏ cảm ứng (`pointer: coarse` hoặc `any-pointer: coarse`), ô nhập dùng `font-size: max(16px, 1rem)` để hạn chế Safari tự phóng to khi nhập. Cỡ chữ tối thiểu vẫn là 16 px nếu ứng dụng đặt `html` ở 14 px. Các lớp `.ds-input` và `.ds-select` cao tối thiểu 44 px, `.ds-textarea` tối thiểu 88 px.
   - Giữ `content="width=device-width, initial-scale=1"` trong thẻ viewport để người dùng vẫn có thể phóng to bằng hai ngón tay.

---

## 5. Bảng Tra Cứu Nhanh Class CSS & Hàm JavaScript `window.KDUI`

### 5.1. Danh Mục Class Thành Phần Chính (`kdcpc1-design-system.css`)

| Nhóm | Class CSS | Công dụng |
| :--- | :--- | :--- |
| Khung trang | `.ds-container`, `.ds-container-narrow`, `.ds-main`, `.ds-skip-link` | Căn giữa tối đa `80rem` / `64rem`, đệm dọc chuẩn, link bỏ qua điều hướng |
| Header & Menu | `.ds-header`, `.ds-header-inner`, `.ds-brand`, `.ds-nav-link`, `.ds-user-btn`, `.ds-user-dropdown`, `.ds-menu-item` | Thanh tiêu đề sáng dính đỉnh, menu 1 tông, dropdown tài khoản |
| Xác thực | `.ds-auth-bg`, `.ds-auth-shell`, `.ds-auth-card`, `.ds-auth-header`, `.ds-auth-body` | Nền quầng sáng nhẹ & thẻ đăng nhập chuẩn SSO |
| Đầu trang & KPI | `.ds-page-header`, `.ds-page-title`, `.ds-page-actions`, `.ds-kpi-grid`, `.ds-kpi-card` | Đầu trang nghiệp vụ & lưới 1→2→4 thẻ chỉ số có viền đỉnh `#3db6b8` |
| Bề mặt thẻ | `.ds-card`, `.ds-card-pad`, `.ds-subcard` | Thẻ trắng bo góc `1rem` đổ bóng tinh tế & thẻ con nền `#f8fafc` |
| Biểu mẫu | `.ds-form-grid`, `.ds-col-span-2`, `.ds-label`, `.ds-input`, `.ds-select`, `.ds-textarea`, `.ds-pw-field`, `.ds-field-error`, `.ds-field-hint` | Lưới form 2 cột responsive, ô nhập viền `#8291a6` chuẩn AA |
| Nút bấm | `.ds-btn`, `.ds-btn-sm`, `.ds-btn-block`, `.ds-btn-primary`, `.ds-btn-secondary`, `.ds-btn-soft`, `.ds-btn-dark`, `.ds-btn-success`, `.ds-btn-warning-soft`, `.ds-btn-danger`, `.ds-icon-btn` | Đầy đủ biến thể nút hành động đồng bộ Cổng SSO |
| Phản hồi & Nhãn | `.ds-alert` (`-success`, `-danger`, `-warning`, `-info`), `.ds-badge` (`-brand`, `-success`, `-warning`, `-danger`, `-neutral`) | Thông báo trạng thái nội tuyến & huy hiệu bo tròn |
| Tab & Bảng | `.ds-tablist`, `.ds-tab`, `.ds-admin-tablist`, `.ds-admin-tab`, `.ds-toolbar`, `.ds-table-wrap`, `.ds-table`, `.ds-empty-state`, `.ds-pagination` | Bộ chuyển tab, thanh tìm kiếm/lọc, bảng dính tiêu đề, trạng thái rỗng |
| Hộp thoại Modal | `.ds-dialog`, `.ds-dialog-lg`, `.ds-dialog-header`, `.ds-dialog-body`, `.ds-dialog-footer` | Hộp thoại `<dialog>` chuẩn trình duyệt có lớp mờ nền & viền đỉnh `#3db6b8` |

### 5.2. Danh Mục API Tương Tác `window.KDUI` (`kdcpc1-ui.js`)

Khi gắn `<script src="/static/js/kdcpc1-ui.js" defer></script>`, các cơ chế đánh dấu `data-*` sẽ **tự động khởi tạo** khi trang tải xong, đồng thời cung cấp `window.KDUI` cho code JS nghiệp vụ của ứng dụng con:

| Cú pháp HTML / Hàm JS | Hành vi thực hiện |
| :--- | :--- |
| `data-pw-toggle="<input_id>"` | Tự động gắn nút ẩn/hiện mật khẩu, cập nhật `aria-pressed`, `aria-label` và chống gắn trùng listener. |
| `#user-menu-btn` + `#user-menu-panel` | Tự động đóng/mở menu người dùng trên Header, tự đóng khi bấm ra ngoài hoặc nhấn phím `Escape`. |
| `role="tablist" data-ds-tabs` | Tự động điều khiển chuyển `role="tab"` + ẩn/hiện `aria-controls` bằng chuột và phím mũi tên `←` `→` `Home` `End`. |
| `data-dialog-open="<dialog_id>"` / `data-dialog-close` | Mở `<dialog>` và tự focus ô nhập đầu tiên; đóng `<dialog>` và trả lại focus về nút đã bấm mở. |
| `KDUI.openModal(dlg, focusEl)` / `KDUI.closeModal(dlg)` | Mở / đóng `<dialog>` chủ động từ JavaScript (ví dụ sau khi nạp dữ liệu Sửa bản ghi bằng `fetch`). |
| `await KDUI.confirmDialog({ title, message, confirmLabel, cancelLabel, tone })` | Hiển thị hộp thoại xác nhận bất đồng bộ chuẩn A11y (thay thế `window.confirm()` thô kệch), trả về `true` / `false`. |
| `KDUI.setStatus(el, type, message)` | Hiển thị banner `success` \| `danger` \| `warning` \| `info` kèm `role="alert"` / `aria-live` tự động. |
| `KDUI.setDialogError(dialog, message)` | Đặt `<div class="ds-alert ds-alert-danger" data-dialog-error hidden role="alert" tabindex="-1"></div>` trong hộp thoại. Khi lưu thất bại, truyền thông báo để hiện lỗi và chuyển tiêu điểm đến đó. Truyền chuỗi rỗng để xóa lỗi khi thử lại. Lỗi tự xóa khi đóng. |
| `KDUI.startCooldown(btn, seconds, idleLabel)` | Đếm ngược khóa nút tạm thời (ví dụ gửi mã xác thực hoặc tác vụ đồng bộ). |
| `KDUI.wirePasswordConfirm(pwEl, confirmEl, errEl)` | Kiểm tra khớp mật khẩu nhập lại theo thời gian thực và chặn submit nếu lệch. |

---

## 6. Ánh Xạ Cho Web App Dùng React / Next.js / Tailwind Hoặc Streamlit

Nếu Web App con không dùng HTML/Jinja truyền thống mà viết bằng SPA (React / Next.js / Vue) hoặc Python Streamlit:
1. **React / Next.js / Vue (Tailwind CSS):** Vẫn có thể import trực tiếp `kdcpc1-design-system.css` vào `app/globals.css` (vì file đã đặt trong `@layer theme, base, components, utilities`), hoặc khai báo bảng biến `--brand-50..950` ở Mục 3.1 vào cấu hình `theme.extend.colors.brand` của Tailwind.
2. **Streamlit (`app.py`):** Thiết lập `.streamlit/config.toml` theo đúng bộ màu sáng chuẩn KDCPC1 ID:
   ```toml
   [theme]
   base = "light"
   primaryColor = "#1f7f85"
   backgroundColor = "#f4f8f9"
   secondaryBackgroundColor = "#ffffff"
   textColor = "#0f172a"
   font = "sans serif"
   ```

---

## 7. Checklist Nghiệm Thu Giao Diện Trước Khi Bàn Giao

- [ ] Trên Safari iPhone, thử cả chiều dọc và ngang. Chạm từng ô đăng nhập, OTP, tìm kiếm và biểu mẫu trong hộp thoại. Kiểm tra trang không tự phóng to, bàn phím không che vùng nhập khi cuộn và vẫn phóng to được bằng hai ngón.
- [ ] Thử màn hình 320, 375, 390, 640, 768, 1024 và 1280 px với tên ứng dụng và họ tên dài. Menu tài khoản luôn mở được. Bảng rộng cuộn trong vùng riêng, trang không cuộn ngang.
- [ ] Giả lập lỗi lưu. Hộp thoại vẫn mở, giữ dữ liệu, đọc được lỗi ngay bên trong và không còn lỗi cũ khi mở lại.

- [ ] **100% LAN Offline:** Mở DevTools → Network khi ngắt Internet vẫn tải đủ font, CSS, JS, logo và SVG icon (`0` request ra CDN bên ngoài).
- [ ] **Đúng nhận diện thương hiệu:** Có đủ `cpc1-logo.png`, `favicon.ico`, `apple-touch-icon.png`, `site.webmanifest` và `<meta name="theme-color" content="#3db6b8">`.
- [ ] **Đúng chuẩn tương phản màu:** Không có bất kỳ nút chữ trắng nào dùng nền `#3db6b8` (phải dùng `.ds-btn-primary` `#1f7f85`); viền đỉnh Header/Card/Dialog dùng `#3db6b8`.
- [ ] **Header liên kết chuẩn hệ sinh thái:** Có liên kết về Kho App SSO (`{{ sso_portal_url }}/`), Hồ sơ SSO, Đổi tài khoản (`?switch=1`), và nút Đăng xuất gửi `POST /logout` kèm `csrf_token`.
- [ ] **Không lỗi 2 con mắt mật khẩu:** Kiểm tra trên trình duyệt Edge/Chrome chỉ hiển thị duy nhất 1 biểu tượng mắt và không nháy trắng lúc tải trang.
- [ ] **Chuẩn tiếp cận bàn phím & trình đọc màn hình (WCAG 2.2 AA):** Có `.ds-skip-link` trỏ tới `<main id="main-content">`, mỗi trang có đúng 1 thẻ `<h1>`, 100% ô nhập có `<label>`, nhấn `Tab` hiện viền focus rõ nét và nhấn `Escape` đóng được Dropdown / `<dialog>`.
