# Thiết kế Cải tổ Toàn diện UI/UX ShareDownload (Phong cách PrismDL)

**Ngày:** 2026-12-15  
**Nhánh Git:** `feat/prism-ui-redesign` (tách từ `main`)  
**Phạm vi:** Đại tu toàn diện **ShareDownload Client** (`desktop/*.py`, `desktop_app.py`) và nâng cấp đồng bộ **ShareDownload Server / Demo** (`server_app.py`).

---

## 1. Bối cảnh, Mục đích & Định vị Thẩm mỹ

### Vấn đề hiện tại
Giao diện PySide6 hiện tại ([desktop/theme.py](../../../desktop/theme.py), [desktop/window.py](../../../desktop/window.py), [server_app.py](../../../server_app.py)) sử dụng QSS phẳng đơn sắc (`Achromatic Ledger`), bố cục thanh ngang cổ điển, `QGroupBox` có khung tiêu đề kiểu cũ, `QTableWidget` thuần chữ, không có icon vector, không có Dark Mode và không có chuyển động. Hệ quả là ứng dụng tạo cảm giác thô cứng ("nhựa / thập niên 80") dù lõi mạng TCP đa nguồn, cân bằng tải chunk, checkpoint SHA-256 và cụm đồng bộ hoạt động chắc chắn.

### Mục tiêu & Tầm nhìn
Biến ShareDownload thành một bộ ứng dụng desktop hiện đại, sắc nét và mượt mà lấy cảm hứng từ các pattern FE xuất sắc nhất của **PrismDL** (đã nghiên cứu trực tiếp từ bản demo ứng dụng `https://prismdl.site/demo/`), đồng thời **chắt lọc để tôn vinh đúng bản chất kỹ thuật của ShareDownload**:
- **Không gian có chiều sâu (Layered Depth):** Bố cục 2 vùng **Floating Sidebar** + **Inset Rounded Sheet** nổi trên nền canvas có ambient glow nhẹ, thay thế hoàn toàn giao diện phẳng và `QGroupBox`.
- **Chuyển động có mục đích (Purposeful Motion):** Thu gọn sidebar mượt, mở/đóng bottom inspector mượt, thanh tiến độ nội suy mượt kèm hiệu ứng shimmer khi đang truyền, chấm trạng thái live nhịp thở, biểu đồ tốc độ area sparkline trực tiếp và thông báo Toast.
- **Trực quan hóa dữ liệu mạng chuyên nghiệp:** Số liệu dạng tabular không giật khung hình; bản đồ chunk đa nguồn S1/S2/S3 theo bảng màu spectrum rõ ràng; lane đóng góp từng server; phản hồi SHA-256 và failover tức thì.
- **Hai chế độ sáng/tối (Light & Dark Mode):** Chuyển đổi trực tiếp không cần khởi động lại ứng dụng, đồng bộ cả thanh tiêu đề Windows DWM.
- **Đồng nhất toàn bộ sản phẩm:** Client, Server đơn và Demo 3 node cùng chia sẻ một Design System duy nhất để khi mở song song trong demo/bảo vệ trông liền mạch như một bộ phần mềm chuyên nghiệp.

### Mục tiêu không nằm trong phạm vi (Non-Goals) & Điều tránh (Anti-Goals)
- **Không thay đổi lõi mạng & dữ liệu:** Không sửa giao thức `protocol.py`, cơ chế tải/lập lịch `client.py` / `scheduler.py`, `checkpoint.py`, `file_store.py`, `cluster_sync.py`, `transfer_queue.py`, hay CLI.
- **Không bổ sung tính năng giả hoặc ngoài domain:** Không thêm tải URL web/YouTube/Torrent, AI Models, Site Grabber, Convert/Compress media, hay giới hạn tốc độ giả lập trên Client (vì lõi `client.py` chưa có rate limiter phía client; khu vực Speed Card sẽ hiển thị số nguồn đang truyền và tốc độ đỉnh thật).
- **Không vẽ số liệu hay hiệu ứng giả:** Biểu đồ tốc độ chỉ vẽ từ mẫu TCP thực; không vẽ tiến độ giả khi đang chờ metadata hoặc đang xác minh SHA-256.
- **Không phá vỡ đóng gói portable nhẹ và CI headless:** Không thêm dependency ngoài `requirements-desktop.txt`, không nhúng Chromium/WebEngine hay Node.js build pipeline.

---

## 2. Ràng buộc Kỹ thuật & Tính tương thích

1. **Ngăn xếp cố định:** Python 3.11+, `PySide6>=6.9,<7` (hiện tại `6.12.1`). Chỉ dùng các module có sẵn trong PySide6 (`QtCore`, `QtGui`, `QtWidgets`, `QtSvg`, `QtNetwork`) và thư viện chuẩn Python (`ctypes` cho Windows DWM). **0 dependency mới.**
2. **Đóng gói Windows Portable (`build_portable.py` / `ShareDownload.spec`):** Không tăng đáng kể kích thước bundle PyInstaller; toàn bộ SVG icon được nhúng dạng inline Python string (không phụ thuộc đường dẫn tài nguyên rời dễ lỗi khi frozen).
3. **Môi trường CI & Kiểm thử (`windows-portable.yml`):** Mọi màn hình, animation và custom painter phải chạy an toàn, không crash/treo dưới `QT_QPA_PLATFORM=offscreen`.
4. **Tương thích ngược với bộ test GUI hiện có:** Giữ nguyên (hoặc tương thích hoàn toàn về thuộc tính/signal/hành vi) các hợp đồng đang được kiểm thử trong 6 file test:
   - `tests/test_desktop.py`: `MainWindow` (`.pages` với page 0 là `.library` có `.currentWidget()` trả về `.catalog`; `.start_button` text `"Bắt đầu tải"`/`"Tiếp tục tải"`, `.speed_value` `"—"`, `.percent`, `.integrity_value`, `.server_table` cột 2–4, `.summary`, `.config_form`), `CatalogPage` (`.table`, `.search`, `.status`, `.refresh_button`, `.choose_button`, `.connect_button`; dữ liệu canonical trong `QTableWidgetItem.text()`), `ConfigForm` (`.advanced_toggle`, `.advanced_content` ẩn mặc định).
   - `tests/test_lan_desktop.py`: `window.nav_buttons[2].click()` mở trang Kết nối; `form.connection_summary`, `form.rows[i].status`, `form.check_status_button`; `window.catalog.connect_button.click()` mở `window._lan_dialog` (`.address`, `.check_button`, `.apply_button`, `.status`).
   - `tests/test_transfer_queue.py`: `window.nav_buttons[3].click()` mở `window.queue_view` (`.tables[0]`, `.tables[1]`, `.tabs`, `.retry_button`, `.details`, `.open_button`).
   - `tests/test_chunk_map.py`: `ChunkMap` (`.attach`, `.refresh`, `.next_page`, `.note`, `.grid.chunk_description`).
   - `tests/test_server_desktop.py`: `NodeWindow` (`.service_button`, `.node.server`, `.discovery_status`).
   - `tests/test_release_share.py`: `ReleaseShareDialog` (nút text `'Sao chép liên kết'`, `'Lưu mã QR…'`, ảnh QR giữ đúng chuẩn quiet zone 4 module trắng + finder 7 module đen).
5. **Khả năng sử dụng & Tiếp cận (Accessibility):**
   - Hoạt động rõ ràng từ độ phân giải **1366×768** trở lên, tỷ lệ DPI **100–150%**, không cắt chữ/nút.
   - Độ tương phản chữ đạt tối thiểu **WCAG AA (4.5:1)** trên cả Light và Dark mode; trạng thái luôn có cả **icon + nhãn chữ + màu** (không phụ thuộc duy nhất vào màu sắc).
   - Hỗ trợ đầy đủ phím tắt bàn phím (`Alt+1..4`, `Ctrl+K`, `Ctrl+Enter`, `Ctrl+B` thu gọn sidebar, `Ctrl+J` bật/tắt inspector).

---

## 3. Các Hướng Kiến trúc Đã Cân nhắc & Quyết định

| Hướng kiến trúc | Mô tả ngắn | Đánh đổi chính | Kết luận |
| :--- | :--- | :--- | :--- |
| **Hướng 1: Native PySide6 Custom-Painted + Animation Kit** | Dùng `QtWidgets` + `QPainter` + `QStyledItemDelegate` + `QPropertyAnimation`/`QVariantAnimation` + `QtSvg` inline + Windows DWM titlebar sync. | Không có CSS `backdrop-filter: blur()` thật (mô phỏng bằng lớp nền bán trong suốt + ambient glow + viền specular + đổ bóng mềm). | **ĐÃ CHỌN** — 0 dependency mới, bundle nhẹ, khởi động <0.5s, pass 100% CI `offscreen` và giữ trọn tương thích test/core. |
| **Hướng 2: PySide6 Qt Quick / QML** | Viết lại toàn bộ UI sang QML + ViewModel bridge. | Viết lại 100% UI, phá vỡ toàn bộ 6 file test GUI, rủi ro software rendering trên Windows CI headless và cấu hình PyInstaller QML. | Loại |
| **Hướng 3: `QWebEngineView` + `QWebChannel`** | Nhúng Chromium render HTML/CSS/JS giống PrismDL. | Phình bundle +200–300 MB, ngốn 200–350 MB RAM mỗi cửa sổ, lỗi dưới `offscreen` CI, phá vỡ test GUI và tăng độ phức tạp kênh sự kiện chunk. | Loại |

---

## 4. Hệ thống Thiết kế (Prism-Adapted Design System)

Tất cả token nằm tập trung tại gói mới `desktop/ui/` (giữ lại các hằng số tương thích ngược `MUTED`, `NEGATIVE`, `POSITIVE`, `WARNING`, `STYLESHEET`, `BORDER`, `DATA`, `INK`, `RAISED` trong `desktop/theme.py` trỏ về hệ thống mới để không vỡ import cũ).

### 4.1 Bảng màu Light Mode (Mặc định) & Dark Mode

| Token | Vai trò | Light Mode | Dark Mode |
| :--- | :--- | :--- | :--- |
| `bg_canvas` | Nền cửa sổ bao ngoài Sidebar & Sheet | `#e6e8ee` | `#07080b` |
| `ambient_1` | Điểm sáng góc trái-trên (Indigo) | `rgba(86, 83, 234, 0.14)` | `rgba(124, 120, 255, 0.22)` |
| `ambient_2` | Điểm sáng góc phải-dưới (Cyan) | `rgba(47, 203, 230, 0.12)` | `rgba(47, 203, 230, 0.14)` |
| `surface_sidebar` | Nền Floating Sidebar | `#f3f5fa` | `#12131b` |
| `surface_base` | Nền Inset Main Sheet | `#fbfbfd` | `#0d0e13` |
| `surface_raised` | Thẻ nổi, Inspector, Menu, Dialog | `#ffffff` | `#14151c` |
| `surface_overlay` | Nút Segmented đang chọn, Popover | `#ffffff` | `#1c1e28` |
| `surface_sunken` | Thẻ Speed Card, rãnh thanh tiến độ | `#eef0f6` | `#090a0e` |
| `text_primary` | Tiêu đề, tên tệp, số liệu chính | `#111318` | `#eceef4` |
| `text_secondary` | Nhãn phụ, mô tả | `#4a4f5c` | `#a3a7b5` |
| `text_tertiary` | Overline, metadata, header cột | `#5e6373` | `#888da1` |
| `text_disabled` | Trạng thái vô hiệu | `#a4a8b4` | `#555a68` |
| `border_subtle` | Viền card / sheet siêu mảnh | `#dfe2ec` | `#1d1f2b` |
| `border_default` | Viền nút, input mặc định | `#cfd4e2` | `#2a2d3d` |
| `border_strong` | Viền hover / phân tách rõ | `#b6bdcf` | `#3b3f54` |
| `divider` | Đường ngăn dòng bảng & toolbar | `#e8ebf2` | `#191b25` |
| `state_hover` | Nền hover dòng & nút ghost | `#edeff7` | `#1a1c26` |
| `state_pressed` | Nền khi nhấn giữ | `#e2e5f0` | `#232634` |
| `state_selected` | Nền dòng/mục sidebar đang chọn | `#ececff` | `#1d1e36` |
| `state_selected_border` | Viền mảnh mục đang chọn | `#c5c3f8` | `#3e3c80` |
| `accent` | Màu nhấn chữ/icon | `#4f4be0` | `#8e8cff` |
| `accent_solid` | Nền nút Primary CTA / progress | `#5653ea` | `#6461f2` |
| `accent_solid_hover` | Hover nút Primary | `#4a47dc` | `#7471ff` |
| `accent_contrast` | Chữ trên nền Accent Solid | `#ffffff` | `#ffffff` |
| `accent_secondary` | Gradient đuôi thanh tiến độ | `#2f8ff0` | `#5fb4ff` |
| `info` | Đang xác minh SHA-256 / kiểm tra | `#0a70a0` | `#5cc8f0` |
| `success` | Hoàn tất / Đã xác minh / Online | `#0a7d50` | `#3dd68c` |
| `warning` | Tạm dừng / Nguồn khác phiên bản | `#9a5800` | `#f5b544` |
| `danger` | Lỗi / Mất kết nối / Xung đột | `#c42f35` | `#ff6b6b` |
| `neutral` | Đang chờ / Đã dừng | `#646979` | `#8a8fa0` |

**Bảng màu Spectrum cho nguồn S1..S6 (Chunk Map & Server Lanes):**
- Light: `('#5277f5', '#10b48d', '#e0a21c', '#f05d72', '#12acd0', '#7a68f5')`
- Dark: `('#8b7bff', '#2ed3a9', '#f2c14e', '#ff7f8f', '#2fcbe6', '#5d93ff')`

**Bảng màu File-Type Badge (`28×28`, nền tint 14% + viền 20% + icon màu gốc):**
- Archive (`.zip`, `.7z`, `.tar`, `.gz`, `.zst`, `.rar`, `.iso`): Amber (`#b77700` / `#f2c14e`)
- Video (`.mp4`, `.mkv`, `.mov`, `.webm`, `.avi`): Violet (`#6b5bf0` / `#8b7bff`)
- Audio (`.mp3`, `.flac`, `.wav`, `.ogg`): Rose (`#e04866` / `#ff7f8f`)
- Image (`.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`): Emerald (`#0d9a78` / `#2ed3a9`)
- Document (`.pdf`, `.doc`, `.docx`, `.txt`, `.md`, `.csv`, `.json`): Sky (`#1f7fe0` / `#46a8ff`)
- Program / Binary (`.exe`, `.msi`, `.dll`, `.bin`, `.dat`): Indigo/Slate (`#5653ea` / `#8e8cff`)
- Release Package (Gói phát hành): Prism Indigo (`#5653ea` / `#8e8cff`) với icon hộp gói (`package`).

### 4.2 Typography & Hình học
- **Font UI:** Ưu tiên `"Segoe UI Variable Text"`, fallback `"Inter"`, `"Segoe UI"`, system sans-serif.
- **Font Monospace:** `"Cascadia Mono"`, `"JetBrains Mono"`, `"Consolas"` cho SHA-256, địa chỉ `IP:port`, mã liên kết chia sẻ.
- **Tabular Numbers:** Mọi widget số liệu (tốc độ, %, dung lượng, ETA, bộ đếm badge, bảng số liệu) thiết lập `QFont` với tabular metrics (hoặc vẽ căn phải bằng `QFontMetrics` cố định / `Cascadia Mono` nhẹ khi cần) để không bị rung ngang khi cập nhật chu kỳ 200ms.
- **Thang chữ:**
  - `overline`: `10px`, weight `600`, chữ in hoa, letter-spacing `1.1px`, màu `text_tertiary`.
  - `caption` / table header: `11px`, weight `600`, màu `text_tertiary`.
  - `subtitle` / metadata: `12px`, weight `400`, màu `text_secondary` / `text_tertiary`.
  - `body` / row title: `13px`, weight `500` (tiêu đề dòng) / `400` (nội dung), màu `text_primary`.
  - `sectionTitle`: `15px`, weight `600`.
  - `pageTitle`: `19px`, weight `650` (DemiBold/Bold), màu `text_primary`.
  - `heroMetric` (Speed Card / % lớn): `22–26px`, weight `600`, `text_primary`.
- **Thang bo góc & kích thước:**
  - Canvas padding ngoài: `8px`; khoảng cách Sidebar ↔ Main Sheet: `8px`.
  - Sidebar radius: `14px`; Main Sheet radius: `12px`; Card/SpeedCard radius: `10–11px`; Dialog radius: `14px`; Button/Input/Row/FileTile radius: `8px`; Pill CTA radius: `15px` (height `30–32px`); Segmented pill container radius: `9px` (item `7px`); Badge radius: `4–5px`.
  - Chiều cao cố định chuẩn: Top Toolbar `52px`, View Header `56–60px`, Table Header `32px`, Row thoáng `46px` / Row gọn `32px`, Bottom Status Bar `30px`.

### 4.3 Hệ thống Icon Vector (`desktop/ui/icons.py`)
- Bộ **~28 icon SVG inline** phong cách **Lucide** (`viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.75"`, `stroke-linecap="round"`, `stroke-linejoin="round"`).
- Render qua `QSvgRenderer` vào `QPixmap` theo đúng `devicePixelRatio` (sắc nét tuyệt đối ở HiDPI 125–200%) kèm cache `(name, color, size, dpr)`.
- Danh mục icon tối thiểu: `logo_prism` (đa sắc gradient), `sidebar_toggle`, `plus`, `play`, `pause`, `stop`, `refresh`, `search`, `folder`, `package`, `layers`, `server`, `flask` (lab), `terminal` (log), `check_circle`, `alert_circle`, `clock`, `download`, `arrow_down_circle`, `copy`, `link`, `qr_code`, `sun`, `moon`, `settings`, `chevron_down`, `chevron_up`, `density_comfortable`, `density_compact`, `trash`, `file_generic`, `file_archive`, `file_video`, `file_audio`, `file_image`, `file_doc`, `file_code`.

### 4.4 Hệ thống Chuyển động & Vi tương tác (Motion System)
Mọi animation hỗ trợ biến toàn cục `REDUCED_MOTION` (tự động tắt/rút về tức thì khi `QT_QPA_PLATFORM=offscreen` hoặc người dùng muốn tắt, đảm bảo test chạy nhanh và ổn định):
1. **Sidebar Expand/Collapse (`228px ↔ 60px`):** `QPropertyAnimation` trên `minimumWidth` & `maximumWidth`, `220ms`, `QEasingCurve.Type.OutCubic`. Khi thu gọn thành rail `60px`, ẩn nhãn/overline/đồ thị speed, chỉ giữ icon căn giữa kèm tooltip rõ ràng.
2. **Bottom Inspector Expand/Collapse (`0 ↔ ~256px`):** `QPropertyAnimation` mượt `220ms OutCubic`, cộng thêm tay kéo `QSplitter` khi đang mở.
3. **Smooth Progress Bar & Shimmer Sweep:**
   - Thanh tiến độ nội suy giá trị (`QVariantAnimation` `200ms OutQuad`) thay vì giật bậc.
   - Khi `state == 'downloading'`, dải sáng gradient mảnh lướt chéo qua thanh fill chu kỳ `1.8s` (timer 30–60fps **chỉ chạy khi có tác vụ đang tải thực tế** để tiết kiệm CPU khi rảnh!).
   - Khi `state == 'verifying'`, thanh chạy trạng thái indeterminate màu `info` (Cyan) báo hiệu đang băm SHA-256 toàn tệp.
4. **Live Status Pulse:** Chấm trạng thái màu Accent/Success dao động opacity `1.0 ↔ 0.45` chu kỳ `2.2s` khi đang truyền hoặc node đang phục vụ.
5. **Tactile Hover & Row Quick Actions:** Dòng bảng khi hover đổi nền mềm, hiện cụm nút hành động nhanh bên phải (`Tiếp tục/Tạm dừng`, `Mở thư mục`, `Sao chép SHA-256` hoặc `Tải ngay` ở Kho tệp).
6. **Toast Notification (`desktop/ui/toast.py`):** Hiện nổi góc dưới-phải của Main Sheet (trên Status Bar) với hiệu ứng trượt lên `6px` + fade-in `180ms`, tự ẩn sau `2.6s` khi sao chép SHA-256, sao chép liên kết, lưu cấu hình hoặc thêm vào hàng đợi.
7. **Windows DWM Titlebar Sync (`desktop/ui/dwm.py`):** Trên Windows 10/11, gọi `dwmapi.DwmSetWindowAttribute` (`DWMWA_USE_IMMERSIVE_DARK_MODE` và `DWMWA_CAPTION_COLOR`) mỗi khi đổi Light/Dark mode để thanh tiêu đề native đồng màu liền mạch với `bg_canvas`. An toàn tuyệt đối (no-op) trên non-Windows hoặc offscreen.

### 4.5 Lưu trữ Trạng thái Giao diện
Lưu các tuỳ chọn nhẹ (`theme`: `'light' | 'dark'`, `sidebar_collapsed`: `bool`, `density`: `'comfortable' | 'compact'`, `inspector_visible`: `bool`) qua `QSettings("ShareDownload", "DesktopUI")`. Mặc định lần đầu: `theme = 'light'`, `sidebar_collapsed = False`, `density = 'comfortable'`, `inspector_visible = True` (luôn mở mặc định cả khi nhàn rỗi để các nút thao tác chi tiết sẵn sàng ngay, người dùng chủ động thu gọn bằng nút trên Status Bar hoặc `Ctrl+J`). Khi chạy dưới `QT_QPA_PLATFORM=offscreen`, luôn khởi tạo với bộ mặc định sạch (không đọc/ghi `QSettings` hệ thống để tránh nhiễu giữa các test).

---

## 5. Kiến trúc Module UI Mới

Tạo gói reusable `desktop/ui/` dùng chung cho cả Client và Server/Demo:

```text
desktop/
├── theme.py                 # Adapter tương thích ngược, export từ desktop.ui.theme_manager
└── ui/
    ├── __init__.py
    ├── tokens.py            # Palette Light/Dark, Spectrum, File-type tints, Spacing, Radii
    ├── theme_manager.py     # Singleton ThemeManager(QObject), signal theme_changed, build QSS
    ├── dwm.py               # Windows DWM dark/light titlebar & caption color sync
    ├── icons.py             # Inline Lucide-style SVG library + DPR-aware cached QIcon/QPixmap
    ├── widgets.py           # CanvasFrame, FloatingSidebarFrame, MainSheetFrame, SegmentedControl,
    │                        # PillButton, IconButton, SearchInput (với keycap Ctrl K), StatusBadge,
    │                        # AnimatedSwitch, SmoothProgressBar (có shimmer), CardFrame
    ├── sparkline.py         # SpeedSparklineCard (sidebar) & AreaRateChart (nâng cấp RateChart)
    ├── delegates.py         # RichTableDelegate cho Kho tệp, Gói phát hành, Phiên tải/Hàng đợi, Server
    ├── toast.py             # ToastManager hiển thị thông báo nổi mượt ở góc dưới-phải
    └── inspector.py         # Collapsible Bottom Inspector cho Client (3 tab: Chunk&Nguồn / Tốc độ / Thông tin)
```

---

## 6. Thiết kế Chi tiết Từng Màn hình — Client (`ShareDownload-Client`)

### 6.1 Shell 2 Vùng & Điều hướng (`desktop/window.py`)
- **Nền ngoài (`CanvasFrame`):** Vẽ `bg_canvas` + 2 gradient tỏa tròn cực nhẹ (`ambient_1` góc trên-trái, `ambient_2` góc dưới-phải) bằng `QPainter`.
- **Floating Sidebar (`228px` mở / `60px` thu gọn):**
  - **Header:** Icon logo ShareDownload đa sắc (`26×26` rounded tile) + chữ `ShareDownload` + nút thu gọn sidebar (`Ctrl+B`).
  - **Nhóm `KHO TỆP`:**
    - `Tệp lẻ LAN` *(nút `nav_buttons[0]`, phím tắt `Alt+1`, badge đếm số tệp — cập nhật thụ động sau khi danh mục được nạp, ẩn khi chưa nạp)*
    - `Gói phát hành` *(mở trang Kho tệp ở tab Gói phát hành, badge đếm số phiên bản — cập nhật thụ động sau khi người dùng mở tab này, ẩn khi chưa nạp)*
  - **Nhóm `PHIÊN TẢI`:**
    - `Đang tải` *(nút `nav_buttons[1]`, phím tắt `Alt+2`, chấm live khi đang truyền)*
    - `Hàng đợi & Lịch sử` *(nút `nav_buttons[3]`, phím tắt `Alt+4`, badge đếm số tác vụ chưa hoàn tất đọc trực tiếp từ SQLite cục bộ)*
  - **Nhóm `HỆ THỐNG`:**
    - `Máy chủ & Kết nối` *(nút `nav_buttons[2]`, phím tắt `Alt+3`, badge hiển thị số nguồn đã cấu hình `N` khi chưa probe, và tự cập nhật thụ động thành `ready/total` ngay khi `ConfigForm` hoặc `_check_servers` có kết quả)*
    - `Phòng lab mạng` *(mở `LabDialog`)*
    - `Nhật ký phiên` *(mở trang Nhật ký đầy đủ với ô lọc nhanh)*
  - **Widget `TỐC ĐỘ TỔNG` (`SpeedSparklineCard`):** Nằm phía trên footer sidebar — hiện tốc độ tổng realtime (`21.7 MiB/s` hoặc `0.0 MiB/s` khi nhàn rỗi), biểu đồ area sparkline 60s mượt, dòng dưới trái hiện số nguồn đang truyền (`3/3 nguồn`), dòng dưới phải hiện `Đỉnh 24.3 MiB/s`.
  - **Footer Sidebar:** Nút pill trạng thái kho LAN (`● Kho LAN` — click mở `LanConnectionDialog`), nút chuyển **Light / Dark mode** (icon mặt trời / mặt trăng), nút mở nhanh **Cấu hình nguồn**.
  - **Nguyên tắc thụ động (Zero Extra Startup Traffic):** Không phát sinh thêm socket/worker nền lúc khởi động ứng dụng để điền badge sidebar hay status bar; mọi badge chỉ quan sát thụ động kết quả từ các luồng sẵn có (`CatalogPage.show_results`, `ReleasePanel.set_offers`, `TransferQueue.items`, `ConfigForm._render_statuses`, sự kiện `_download_event`). Giữ nguyên tuyệt đối vòng đời single-worker (`self._running`) của `MainWindow`.
- **Inset Main Sheet (`MainSheetFrame`, radius `12px`):**
  - **Top Toolbar (`52px`) — Thanh lệnh toàn cục bổ trợ (không thay thế nút riêng của trang):**
    - Trái: Nút Primary CTA Indigo dạng pill (`self.toolbar_cta`, **tách biệt hoàn toàn** với `self.start_button` trên trang Đang tải để giữ nguyên hợp đồng `test_desktop.py`) thích nghi theo trang: ở `Kho tệp` → `+ Kết nối kho LAN` (`_connect_lan`); ở `Đang tải` → `Bắt đầu tải` / `Tiếp tục tải` (`_start_primary`, disable khi không đủ điều kiện); ở `Phiên tải` → `Chạy hàng đợi` (`_run_queue`) khi có việc chờ, hoặc `Mở Kho tệp` khi hàng đợi trống; ở `Kết nối` → `+ Thêm máy chủ` (`config_form.add_server`).
    - Giữa-trái: Dải 5 nút icon toàn cục (`30×30`, có tooltip rõ):
      1. `Chạy / Tiếp tục` (trên `Phiên tải`: chạy hàng đợi hoặc retry mục đang chọn; trên các trang khác: gọi `_start_primary`).
      2. `Dừng tải` (chỉ bật khi `self._running`, gọi `_cancel_download`; khi người dùng dừng thủ công, đặt `self._queue_auto = False` để không tự nhảy sang tác vụ tiếp theo ngoài ý muốn).
      3. `Kiểm tra nguồn` (gọi `_check_servers`, đồng bộ trạng thái enable với `self.check_button`).
      4. `Làm mới` (làm mới `CatalogPage`, `ReleasePanel`, hoặc `ConfigForm._check_statuses` tùy trang hiện tại).
      5. `Phòng lab mạng` (mở `LabDialog`, tắt khi đang tải).
    - Phải: Ô **Tìm kiếm (`SearchInput`)** bo tròn có icon kính lúp và badge phím tắt `Ctrl K`. Đồng bộ 2 chiều với `self.catalog.search` khi ở `Tệp lẻ LAN` (ẩn ô search trùng trong `CatalogPage` khi nhúng trong `MainWindow` nhưng vẫn giữ `self.catalog.search` nhận `setText()` và lọc tức thì cho `test_desktop.py:128`), lọc danh sách `ReleasePanel` khi ở `Gói phát hành`, lọc bảng `QueueView` khi ở `Phiên tải`, và lọc dòng trên `full_log` khi ở `Nhật ký`.
    - Các hành động đặc thù của từng trang (`Tải tệp…`, `Kết nối kho…` trên `CatalogPage`; `Mở liên kết…`, `Mở phiên bản…` trên `ReleasePanel`; `Bắt đầu tải`, `Thêm vào hàng đợi`, `Kiểm tra nguồn`, `Dừng tải` trên `Đang tải`; `Mở JSON…`, `Lưu JSON…` trên `Kết nối`) vẫn nằm gọn trong View Header / Footer sạch của chính trang đó.
  - **Vùng Nội dung Chính (`self.pages` — `QStackedWidget`):**
    - Giữ cấu trúc index tương thích test (`0`: Library gồm `CatalogPage` + `ReleasePanel`, `1`: Active Transfer Overview, `2`: `ConfigForm`, `3`: Full Log, `4`: `QueueView`), thay thế hoàn toàn `QTabBar` thô và `QGroupBox` cổ điển.
    - Trang `0` (`self.library`): Giữ `self.library` là `QTabWidget` (để `window.pages.currentWidget().currentWidget()` trả về `self.catalog` đúng `test_desktop.py:126`), ẩn `tabBar()` gốc và điều khiển chuyển tab bằng **Segmented Control** `[Tệp lẻ LAN | Gói phát hành]` trên View Header.
    - Trang `1` (`Đang tải`): Không giấu `SessionSummary` vào tab bị khuất hay ngăn thu gọn. Bố cục dọc cuộn mượt gồm:
      1. **Hero Transfer Card** (`file_title`, icon loại tệp, `percent` lớn, `SmoothProgressBar` có shimmer, `resume_banner` kiểu callout, trạng thái + badge `integrity_value`, tốc độ & ETA, và thanh nút hành động `self.start_button` / `self.cancel_button` / `self.enqueue_button` / `self.check_button`).
      2. **Evidence Split Panel** (có thể thu gọn bằng `Ctrl+J` / nút Status Bar): **`ChunkMap`** nâng cấp + 2 cột responsive gồm **Bảng đóng góp máy chủ (`self.server_table`)** có lane bar màu spectrum và **Tab phụ `Tốc độ trực tiếp` (`AreaRateChart`) / `Hoạt động gần đây` (`activity_list`)**.
      3. **`SessionSummary` (`self.summary`)**: Nằm trực tiếp ở tầng ngoài dưới Evidence Panel (luôn `isVisible() == True` sau khi hoàn tất và kể cả khi đổi `filename_input`, đảm bảo 100% hợp đồng `test_desktop.py:265`).
    - Trang `4` (`Phiên tải` — `QueueView`): Dùng **`BottomInspector` (`desktop/ui/inspector.py`)** gắn trong `QSplitter` dọc bên dưới bảng `tables[0]` / `tables[1]` (mở sẵn mặc định `inspector_visible = True` ngay cả khi nhàn rỗi):
      - Bên trên: View Header + **Segmented Control** (`Hàng đợi` / `Lịch sử`, điều khiển `self.tabs` đã ẩn `tabBar()` gốc) + bộ lọc trạng thái phụ + nút mật độ dòng (`Thoáng 46px / Gọn 32px`) + bảng Rich Delegate.
      - Bên dưới (`BottomInspector`, kéo co giãn được và đóng/mở mượt bằng nút Status Bar / `Ctrl+J`):
        - Tab 1 **`Thông tin & Thao tác`** *(mặc định đang chọn)*: hiển thị `self.details` (đích lưu, SHA-256 + nút Copy hiện Toast, lỗi) và thanh nút `retry_button`, `remove_button`, `open_button`, `folder_button` — luôn hiện diện sẵn cho cả người dùng lẫn `test_transfer_queue.py:120`.
        - Tab 2 **`Tốc độ phiên trực tiếp`**: hiển thị `AreaRateChart` mirror thụ động dữ liệu mẫu tốc độ (`_rate_samples`) và trạng thái phiên đang chạy (không reparent `ChunkMap` của trang `Đang tải`, tránh xung đột sở hữu widget).
  - **Row Quick Actions (tuân thủ nghiêm lõi `transfer_queue.py` đóng băng):**
    - Trên **`QueueView` (`Phiên tải`)**, nút hover hiện đúng theo trạng thái hợp lệ của từng dòng:
      - `running`: **`Dừng`** (đặt `_queue_auto = False` rồi gọi `_cancel_queued_job`).
      - `paused` / `failed`: **`Tiếp tục / Thử lại`** (`retry(job.id)`), **`Xóa`** (`remove(job.id)`).
      - `waiting`: **`Xóa`** (`remove(job.id)`) — không tạo nút tạm dừng/chạy vượt thứ tự giả vì `TransferQueue` chạy FIFO.
      - `done`: **`Mở tệp`** (nếu là tệp lẻ còn tồn tại), **`Mở thư mục`**, **`Sao chép SHA-256`** (hiện Toast).
    - Trên **`CatalogPage` (`Kho tệp`)**, nút hover **`Tải tệp…`** gọi đúng luồng `_choose()` chuẩn (mở `QFileDialog.getSaveFileName` và bảo toàn cơ chế chống ghi đè, không bỏ qua hộp thoại chọn nơi lưu).
  - **Bottom Status Bar (`30px`):**
    - Trái: Chấm live + tóm tắt hàng đợi (`1 đang tải · 2 chờ`) · tên kho hiện tại (`Kho ShareDownload · 3 nguồn` hoặc `3/3 trực tuyến` sau khi kiểm tra).
    - Phải: Dung lượng ổ đĩa trống tại thư mục lưu (`shutil.disk_usage`, vd. `412 GB trống`) + nút `Ẩn / Hiện chi tiết` (`Ctrl+J`, chỉ kích hoạt trên các trang có ngăn chi tiết: `Đang tải` và `Phiên tải`).

### 6.2 Nâng cấp Chuyên sâu các Thành phần Cốt lõi của Client
- **`ChunkMap` (`desktop/chunk_map.py`):**
  - Nâng cấp `_Grid` paintEvent: ô chunk bo góc `3px`, khoảng hở đều, màu lấy từ `theme_manager.spectrum_colors()` theo từng server S1/S2/S3; trạng thái `active` có viền sáng + lõi tint mềm; `retry` có viền đỏ sắc nét; `rerouted` (failover) có chấm góc tròn báo hiệu đổi nguồn thay vì hình chữ nhật thô; `verified` (checkpoint) có gạch chéo/viền tinh tế.
  - Legend dạng pill dot sạch sẽ; nút phân trang `Trước / Sau` dạng icon pill gọn gàng. Giữ nguyên API `attach()`, `refresh()`, `next_page`, `previous_page`, `note`, `grid.chunk_description()`.
- **`Server Contributions` (Bảng đóng góp S1/S2/S3):**
  - Giữ `self.server_table` 6 cột tương thích test (`test_desktop.py` kiểm tra cột 2, 3, 4), nâng cấp bằng `ServerContributionDelegate`: cột 0 hiện chấm màu spectrum trùng màu trên Chunk Map + tên server + `host:port` phụ; cột 1 hiện pill trạng thái có màu ngữ nghĩa; cột 4 vẽ thêm **mini progress bar** tỷ lệ đóng góp phía sau số `%`!
- **`RateChart` & `SessionSummary` (`desktop/summary.py`):**
  - `RateChart` nâng cấp thành **Area Sparkline** vẽ mượt bằng `QPainterPath`: đường nét `2px` màu Accent + tô gradient dọc mềm từ `28%` opacity xuống `0%`, lưới ngang nét đứt mảnh, trục thời gian & tốc độ tabular, kèm **4 thẻ KPI nhỏ** (`Hiện tại`, `Trung bình`, `Đỉnh`, `Thời lượng`). Giữ nguyên nguyên tắc chỉ vẽ từ mẫu TCP thực (≥2 mẫu).
  - Nút `Sao chép SHA-256` kích hoạt Toast `"Đã sao chép SHA-256"`.
- **`CatalogPage` (`desktop/client_catalog.py`) & `ReleasePanel` (`desktop/release_views.py`):**
  - View header hiện tên kho + số lượng tệp + nút làm mới / mở liên kết; thanh lọc gọn đồng bộ với `Ctrl+K`.
  - Custom Delegate vẽ tile icon theo đuôi tệp `28×28`, tên tệp đậm, cột kích thước căn phải tabular, cột nguồn dạng tag chips gọn, cột đồng thuận dạng Status Badge (`3 nguồn khớp` xanh, `2/3 khớp · 1 khác` vàng, `Không khớp` đỏ), giữ nguyên text gốc trong `QTableWidgetItem` cho test và accessibility.
- **`ConfigForm` (`desktop/config_form.py`):**
  - Thay toàn bộ `QGroupBox` cổ điển bằng **Modern Section Cards** (`CardFrame` nền `surface_raised`, viền `border_subtle`, bo `10px`, tiêu đề overline + mô tả rõ).
  - Mỗi `ServerRow` hiện status pill chấm màu trực tuyến/offline/đang kiểm tra, input bo góc thoáng, nút xóa dạng icon ghost đỏ khi hover.
  - Khối `Tùy chọn nâng cao` giữ nguyên thuộc tính `advanced_toggle` / `advanced_content` (ẩn mặc định), thêm mũi tên chevron xoay khi mở/đóng.
- **5 Dialogs của Client (`LanConnectionDialog`, `LabDialog`, `ReleaseDetail`, `ReleaseShareDialog`, `ReleaseComposer`):**
  - Đều áp dụng `ThemeManager` + Windows DWM titlebar sync, padding thoáng (`20–24px`), header có icon + mô tả ngắn, card nhóm nội dung, footer chuẩn nút phụ bên trái / nút Primary Indigo bên phải.
  - Riêng `ReleaseShareDialog`: đặt ảnh QR trong **khung trắng bo góc có padding sạch** (luôn giữ nền trắng tuyệt đối cho QR ngay cả ở Dark Mode để điện thoại quét 100% chính xác!), nút `'Sao chép liên kết'` hiện Toast xác nhận; giữ đúng nhãn nút và độ sắc nét PNG cho `test_release_share.py`.
  - Riêng `LabDialog`: kịch bản trình bày rõ kèm mô tả trong thẻ gọi ý, tích hợp `ChunkMap` đã nâng cấp và bảng kết quả đo có căn lề số tabular.

---

## 7. Thiết kế Đồng bộ — Server & Demo (`server_app.py`)

Áp dụng cùng `desktop/ui/` (ThemeManager, Icons, Widgets, Delegates, Toast, DWM Titlebar):

- **`DemoWindow` (3 kho độc lập S1 / S2 / S3):**
  - Thay `QTabWidget` cổ điển bằng **Shell 2 vùng giống Client**:
    - **Floating Sidebar trái (`210px`)**: Logo `ShareDownload Demo`, 3 mục chuyển node **`S1`**, **`S2`**, **`S3`** — mỗi mục hiển thị chấm live (xanh đang phục vụ / xám đã dừng), vai trò (`Điều phối cụm` cho S1, `Bản sao` cho S2/S3) và `127.0.0.1:5001..5003`; phía dưới là nút chuyển **Light / Dark Mode** đồng bộ tức thì cho cả 3 node.
    - **Inset Main Sheet phải**: `QStackedWidget` chứa 3 `NodeWindow` (giữ nguyên `self.nodes` list cho logic khởi động/đóng).
- **`NodeWindow` (cả chế độ đơn máy lẫn trong Demo):**
  - **Top Toolbar**: Tiêu đề node + badge trạng thái phục vụ live (`● Đang phục vụ · 127.0.0.1:5001` hoặc `○ Đã dừng`), các nút hành động chính: `+ Thêm tệp…` (Primary Indigo), `Tạo gói…`, nút `Bật phục vụ / Dừng phục vụ` (xanh khi sẵn sàng bật, đỏ nhạt khi đang chạy), `Sao chép địa chỉ` (kèm Toast).
  - **Thẻ cấu hình mạng & đồng bộ cụm**: Gọn trong 1 card bo góc 2 hàng (Lắng nghe IP, Cổng TCP, công tắc `Cho phép client tìm kho trong LAN`, trạng thái quảng bá & trạng thái cụm + nút `Tạo cụm…`, `Xuất lời mời…`, `Hồ sơ LAN…`).
  - **Kho tệp & Gói phát hành**: Dùng **Segmented Control** (`Tệp lẻ` / `Gói phát hành`, đồng bộ với `self.library` ẩn tab bar cũ), bảng Custom Delegate hiện icon loại tệp, SHA-256 monospace rút gọn (double-click copy hiện Toast), cột `S1 / S2 / S3` dạng badge xác nhận (`✓` xanh / `—` xám) và cột bản sao `3/3`.
  - **Nhật ký vận hành**: Đặt trong card đáy có thể thu gọn/mở rộng gọn gàng.
  - **Giữ nguyên các thuộc tính test:** `service_button`, `discovery_status`, `node`, `host`, `port`, `files`, `package_rows`, `sync_status`.

---

## 8. Những phần Giao quyền cho Người thực thi (Left to the Builder)

- Tinh chỉnh chính xác từng đường path SVG của 28 icon sao cho cân đối ở `16×16` và `18×18`.
- Cách bố trí chi tiết các helper nội bộ trong `desktop/ui/widgets.py` và chiến lược cache `QPixmap` / QSS.
- Xử lý debounce repaint trên bảng và sparkline (giới hạn tần suất vẽ hợp lý trong `200ms` polling hiện có, shimmer 30fps chỉ khi có tác vụ `downloading` và không chạy trong `offscreen`).
- Viết thêm unit/GUI test mới cho `ThemeManager`, `SpeedSparklineCard`, `SegmentedControl`, `SmoothProgressBar`, `ToastManager`, và kiểm tra chuyển đổi Light/Dark mode không lỗi.

---

## 9. Tiêu chí Nghiệm thu & Xác minh

1. **Tự động (Pytest + Offscreen):**
   - Toàn bộ test cũ trong `windows-portable.yml` pass 100% dưới `QT_QPA_PLATFORM=offscreen`.
   - Bộ test mới cho `desktop/ui/` (theme switching Light↔Dark, DWM no-op safety, SVG rendering, segmented control, smooth progress & shimmer lifecycle, toast, collapsible sidebar/inspector) pass 100%.
2. **Đóng gói Portable:** `python build_portable.py` chạy thành công không thiếu module/resource.
3. **Kiểm tra Trực quan (Chạy thực tế trên Windows):**
   - Mở song song `Run Demo.cmd` (S1/S2/S3) và `Run Client.cmd` ở cả **Light Mode** và **Dark Mode**.
   - Kiểm tra tải thực tế 1 tệp lớn từ 3 server: quan sát shimmer progress bar, Speed Sparkline Card ở sidebar, Chunk Map đa màu S1/S2/S3, Server Lanes đóng góp %, tắt S3 giữa chừng để thấy chỉ báo failover, hủy & resume từ checkpoint, và xác minh SHA-256 + Toast sao chép.
   - Kiểm tra thu gọn/mở rộng Sidebar (`228px ↔ 60px`), ẩn/hiện Bottom Inspector, đổi mật độ dòng Thoáng/Gọn, mở đủ 5 dialog Client và dialog Server ở độ phân giải `1366×768` và DPI `125–150%`.
