# Prism-Inspired UI/UX Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Overhaul both ShareDownload Client (`desktop/*.py`, `desktop_app.py`) and Server/Demo (`server_app.py`) into a cohesive, PrismDL-inspired native PySide6 desktop suite with Light/Dark themes, custom-painted rich delegates, smooth purposeful animations, inline Lucide-style SVG icons, live sparkline telemetry, and a collapsible inspector — while keeping zero new dependencies and 100% compatibility with existing core modules and CI tests.

**Architecture:** Introduce a shared reusable UI toolkit under `desktop/ui/` (`tokens`, `theme_manager`, `dwm`, `icons`, `widgets`, `sparkline`, `delegates`, `toast`, `inspector`), keep `desktop/theme.py` as a backward-compatible facade, rebuild Client into a 2-zone Floating Sidebar + Inset Main Sheet shell with passive badges and adaptive toolbar, refresh all 5 dialogs, and upgrade Server/Demo (`NodeWindow` + `DemoWindow`) onto the exact same design system.

**Tech Stack:** Python 3.11+, PySide6 (`QtCore`, `QtGui`, `QtWidgets`, `QtSvg`, `QtNetwork`), Python stdlib (`ctypes` for Windows DWM, `shutil.disk_usage`), pytest (`QT_QPA_PLATFORM=offscreen`), PyInstaller (`build_portable.py`).

**Spec:** `docs/superpowers/specs/2026-12-15-prism-ui-redesign-design.md`

## Global Constraints

- Zero new runtime dependencies outside `requirements-desktop.txt` (`PySide6>=6.9,<7`, `cryptography`, `zeroconf`, `qrcode`); inline SVG strings only so `build_portable.py` needs no external asset paths.
- Core modules are frozen: do NOT modify `protocol.py`, `client.py`, `scheduler.py`, `checkpoint.py`, `file_store.py`, `cluster_sync.py`, `desktop/transfer_queue.py`, or CLI behavior.
- No synthetic/fake data or out-of-domain features (no fake URL downloader, no synthetic speed curves, no eager background startup probing).
- Every screen, animation, DWM call, and painter must run safely under `QT_QPA_PLATFORM=offscreen`; `REDUCED_MOTION` auto-enables and `QSettings` is bypassed under `offscreen`.
- Preserve 100% compatibility with all 6 existing GUI test files (`test_desktop.py`, `test_lan_desktop.py`, `test_transfer_queue.py`, `test_chunk_map.py`, `test_server_desktop.py`, `test_release_share.py`).
- Usable at `1366×768` and `100–150%` DPI; WCAG AA (≥4.5:1) contrast in both Light (default) and Dark modes; status always pairs icon + text + color.

## Review Focus

- **Rapid Light ↔ Dark switching during an active download or with open dialogs:** All custom-painted widgets (`CanvasFrame`, `ChunkMap`, `SpeedSparklineCard`, `AreaRateChart`, delegates, open dialogs) and Windows DWM titlebars must re-tint immediately without stale pixmaps, crashes, or leaked timers (pinned in Task 1, Task 6, Task 8, Task 9).
- **Offscreen / non-Windows execution & timer cleanup on window close:** `QVariantAnimation`/shimmer/pulse timers and `dwm.sync_window_titlebar` must never crash under `QT_QPA_PLATFORM=offscreen` or fire after widget destruction (pinned in Task 1, Task 3, Task 8).
- **Very long filenames, paths, and narrow `1366×768` / `700×480` minimum window sizes:** Rich table delegates and Hero/Inspector cards must elide text cleanly with tooltips instead of clipping action buttons or overlapping columns (pinned in Task 5, Task 7, Task 8).
- **Hover quick-action clicks on empty/disabled rows or state transitions:** Clicking a hover action on a row whose state just changed (e.g., `running` → `done`, or `waiting` row with no pause action) must never trigger an invalid `TransferQueue` operation or crash on out-of-bounds row indices (pinned in Task 5, Task 7).
- **QR code scannability in Dark Mode:** `ReleaseShareDialog` must always paint a solid `#ffffff` padded card behind the QR pixmap in Dark Mode so phone cameras scan reliably and `test_release_share.py` PNG pixel assertions remain exact (pinned in Task 9).

---

## File Structure

- **Create `desktop/ui/__init__.py`**: Package marker exporting `theme_manager`.
- **Create `desktop/ui/tokens.py`**: Immutable `ThemePalette` dataclass, `LIGHT_PALETTE`, `DARK_PALETTE`, `SPECTRUM_LIGHT`/`DARK`, `FILE_TINTS_LIGHT`/`DARK`, spacing/radius/typography constants.
- **Create `desktop/ui/dwm.py`**: Safe Windows 10/11 DWM titlebar dark-mode & caption-color sync (`ctypes`), no-op on non-Windows/offscreen.
- **Create `desktop/ui/theme_manager.py`**: Singleton `ThemeManager(QObject)` managing Light/Dark mode, `reduced_motion`, `QSettings` persistence (skipped in offscreen), QSS generation, `theme_changed` signal, and `apply_to(widget)`.
- **Create `desktop/ui/icons.py`**: ~30 inline Lucide-style SVG strings (including multicolor `logo_prism`), DPR-aware cached `icon_pixmap()` / `themed_icon()`, and `file_category_for(filename)`.
- **Create `desktop/ui/widgets.py`**: `CanvasFrame`, `FloatingSidebarFrame`, `MainSheetFrame`, `CardFrame`, `SegmentedControl`, `PillButton`, `IconButton`, `SearchInput` (`Ctrl K` keycap), `StatusBadge` (with optional live pulse), `SmoothProgressBar` (interpolated + shimmer + indeterminate verifying).
- **Create `desktop/ui/toast.py`**: `ToastManager` floating notification overlay anchored bottom-right of a host widget.
- **Create `desktop/ui/sparkline.py`**: `SpeedSparklineCard` (sidebar total speed + 60s area sparkline) and `AreaRateChart` (upgraded gradient area chart with dashed gridlines & tabular axes).
- **Create `desktop/ui/delegates.py`**: `RichFileDelegate`, `TransferQueueDelegate` (comfortable/compact density + state-aware hover quick actions), and `ServerContributionDelegate` (spectrum dot + status pill + mini contribution bar).
- **Create `desktop/ui/inspector.py`**: `BottomInspector` collapsible container (`QPropertyAnimation`) with tab header (`Thông tin & Thao tác` / `Tốc độ phiên trực tiếp`).
- **Modify `desktop/theme.py`**: Backward-compatible facade re-exporting legacy constants and `STYLESHEET` from `desktop.ui.theme_manager`.
- **Modify `desktop/chunk_map.py`**: Spectrum-colored rounded chunk pills, circular failover marker, pill legend, icon pagination.
- **Modify `desktop/summary.py`**: Modern `CardFrame` `SessionSummary` using `AreaRateChart`, 4 KPI badges, and Copy SHA-256 `copied` signal.
- **Modify `desktop/client_catalog.py`**: Modern view header, `RichFileDelegate`, embedded search sync with toolbar, hover `Tải tệp…`.
- **Modify `desktop/release_views.py`**: Modern `ReleasePanel` (searchable, `RichFileDelegate`), refreshed `ReleaseDetail` & `ReleaseComposer` dialogs.
- **Modify `desktop/queue_view.py`**: `SegmentedControl` driving hidden-tabBar `self.tabs`, status sub-filter, density toggle, `TransferQueueDelegate`, vertical `QSplitter` with `BottomInspector` open by default.
- **Modify `desktop/config_form.py`**: `CardFrame` sections replacing `QGroupBox`, pill server status indicators, ghost icon delete button, animated chevron on `advanced_toggle`.
- **Modify `desktop/window.py` & `desktop_app.py`**: 2-zone Prism shell, collapsible sidebar (`228px ↔ 60px`), passive badges, `SpeedSparklineCard`, adaptive Top Toolbar + `Ctrl K` Search, Hero Transfer Card + collapsible Evidence + top-level `SessionSummary`, `30px` Status Bar with disk usage & `Ctrl+J`, `ToastManager`, DWM sync.
- **Modify `desktop/lan_connection.py`, `desktop/lab_dialog.py`, `desktop/release_share.py`**: Refreshed Prism-styled dialogs + always-white QR frame + Toast feedback.
- **Modify `server_app.py`**: `DemoWindow` floating S1/S2/S3 node sidebar + Light/Dark toggle; `NodeWindow` modern toolbar, network/cluster card, `SegmentedControl` + replica badges, collapsible log.

---

### Task 1: Design Tokens, ThemeManager, Windows DWM Sync & Legacy Theme Facade

**Files:**
- Create: `desktop/ui/__init__.py`
- Create: `desktop/ui/tokens.py`
- Create: `desktop/ui/dwm.py`
- Create: `desktop/ui/theme_manager.py`
- Modify: `desktop/theme.py`
- Test: `tests/test_ui_theme.py`

**Interfaces:**
- Consumes: `PySide6.QtCore`, `PySide6.QtGui`, `PySide6.QtWidgets`, stdlib `ctypes`, `os`, `sys`.
- Produces:
  - `desktop.ui.tokens`: `ThemePalette`, `LIGHT_PALETTE`, `DARK_PALETTE`, `SPECTRUM_LIGHT: tuple[str, ...]`, `SPECTRUM_DARK: tuple[str, ...]`, `FILE_TINTS_LIGHT: dict[str, str]`, `FILE_TINTS_DARK: dict[str, str]`, `RADII: dict[str, int]`.
  - `desktop.ui.dwm.sync_window_titlebar(widget: QWidget, dark: bool, caption_hex: str) -> bool`
  - `desktop.ui.theme_manager.ThemeManager(QObject)`: `.mode -> Literal["light", "dark"]`, `.is_dark -> bool`, `.palette -> ThemePalette`, `.spectrum_colors() -> tuple[str, ...]`, `.file_tints() -> dict[str, str]`, `.reduced_motion -> bool`, `.set_theme(mode: str) -> None`, `.toggle_theme() -> str`, `.stylesheet() -> str`, `.apply_to(widget: QWidget) -> None`, signal `theme_changed = Signal(str)`.
  - `desktop.ui.theme_manager.theme_manager: ThemeManager` (singleton) and `is_offscreen() -> bool`.
  - `desktop.theme`: preserves `GROUND`, `SURFACE`, `RAISED`, `BORDER`, `RULE`, `CONTROL`, `INK`, `MUTED`, `PRIMARY`, `DATA`, `POSITIVE`, `NEGATIVE`, `WARNING`, `STYLESHEET`.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_theme.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

from desktop.ui.dwm import sync_window_titlebar
from desktop.ui.theme_manager import ThemeManager, is_offscreen
from desktop.ui.tokens import DARK_PALETTE, LIGHT_PALETTE, SPECTRUM_DARK, SPECTRUM_LIGHT


def test_theme_manager_defaults_to_light_and_toggles_cleanly():
    app = QApplication.instance() or QApplication([])
    manager = ThemeManager(persist=False)
    seen = []
    manager.theme_changed.connect(seen.append)

    assert is_offscreen() is True
    assert manager.reduced_motion is True
    assert manager.mode == "light"
    assert manager.palette == LIGHT_PALETTE
    assert manager.spectrum_colors() == SPECTRUM_LIGHT

    assert manager.toggle_theme() == "dark"
    assert manager.mode == "dark"
    assert manager.palette == DARK_PALETTE
    assert manager.spectrum_colors() == SPECTRUM_DARK
    assert seen == ["dark"]
    assert DARK_PALETTE.surface_base in manager.stylesheet()

    widget = QWidget()
    manager.apply_to(widget)
    assert DARK_PALETTE.accent_solid in widget.styleSheet()
    assert sync_window_titlebar(widget, True, DARK_PALETTE.bg_canvas) is False
    widget.close()
    app.processEvents()


def test_legacy_theme_module_keeps_exported_constants():
    import desktop.theme as legacy

    for name in ("GROUND", "SURFACE", "RAISED", "BORDER", "RULE", "CONTROL",
                 "INK", "MUTED", "PRIMARY", "DATA", "POSITIVE", "NEGATIVE", "WARNING", "STYLESHEET"):
        assert hasattr(legacy, name)
        assert isinstance(getattr(legacy, name), str) and getattr(legacy, name)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest -q tests/test_ui_theme.py` (if pytest is not installed in `.venv`, run `python -m pip install pytest` or use system python; note in `.venv` check `python -m unittest` or install `pytest` once in `.venv` for dev).
Expected: FAIL with `ModuleNotFoundError: No module named 'desktop.ui'`.

- [ ] **Step 3: Implement `desktop/ui/tokens.py`, `desktop/ui/dwm.py`, `desktop/ui/theme_manager.py`, `desktop/ui/__init__.py`, and update `desktop/theme.py`**

- Pin every hex color from Section 4.1 of the spec verbatim in `LIGHT_PALETTE` and `DARK_PALETTE`, plus `SPECTRUM_LIGHT`/`DARK` and `FILE_TINTS_LIGHT`/`DARK`.
- In `dwm.py`, implement `sync_window_titlebar(widget, dark, caption_hex)`: return `False` immediately when `sys.platform != "win32"` or `is_offscreen()` or `not widget.winId()`; otherwise invoke `DwmSetWindowAttribute` for `DWMWA_USE_IMMERSIVE_DARK_MODE (20)` and `DWMWA_CAPTION_COLOR (35)` (converting `#rrggbb` to `COLORREF` `0x00BBGGRR`), catching `OSError`/`AttributeError`.
- In `theme_manager.py`, generate clean QSS covering `QWidget`, `QMainWindow`, `QDialog`, `QPushButton` (`#primary`, `#danger`, `#ghost`, `#nav`), `QLineEdit`/`QSpinBox`/`QDoubleSpinBox`/`QComboBox`/`QTextEdit`, `QTableView`/`QHeaderView`, `QListWidget`, `QScrollBar` (slim `6px` rounded modern scrollbar), `QMenu`, `QToolTip`, `QCheckBox`, and label objectNames (`pageTitle`, `sectionTitle`, `overline`, `caption`, `muted`, `mono`, `positive`, `warning`, `negative`, `formError`, `state`, `percent`). Bypass `QSettings` when `persist=False` or `is_offscreen()`.
- Update `desktop/theme.py` to derive all legacy constants and `STYLESHEET` from `theme_manager` (`LIGHT_PALETTE`) so existing imports continue working seamlessly.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest -q tests/test_ui_theme.py`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add desktop/ui/__init__.py desktop/ui/tokens.py desktop/ui/dwm.py desktop/ui/theme_manager.py desktop/theme.py tests/test_ui_theme.py
git commit -m "feat(ui): add Prism design tokens, ThemeManager, and Windows DWM sync"
```

---

### Task 2: Inline Lucide-Style SVG Icon Kit (`desktop/ui/icons.py`)

**Files:**
- Create: `desktop/ui/icons.py`
- Test: `tests/test_ui_icons.py`

**Interfaces:**
- Consumes: `PySide6.QtCore`, `PySide6.QtGui`, `PySide6.QtSvg.QSvgRenderer`, `desktop.ui.theme_manager.theme_manager`.
- Produces:
  - `ICON_NAMES: frozenset[str]` (all 30+ icon keys from spec Section 4.3).
  - `icon_pixmap(name: str, color: str, size: int = 16, dpr: float = 1.0) -> QPixmap`
  - `themed_icon(name: str, color: str | None = None, size: int = 16) -> QIcon`
  - `file_category_for(filename: str, *, is_release: bool = False) -> tuple[str, str]` returning `(icon_name, tint_key)` where `tint_key` is in `FILE_TINTS_LIGHT`.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_icons.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from desktop.ui.icons import ICON_NAMES, file_category_for, icon_pixmap, themed_icon
from desktop.ui.tokens import FILE_TINTS_LIGHT


def test_all_registered_icons_render_non_null_pixmaps_at_hidpi():
    app = QApplication.instance() or QApplication([])
    required = {
        "logo_prism", "sidebar_toggle", "plus", "play", "pause", "stop", "refresh",
        "search", "folder", "package", "layers", "server", "flask", "terminal",
        "check_circle", "alert_circle", "clock", "download", "copy", "link",
        "qr_code", "sun", "moon", "settings", "chevron_down", "chevron_up",
        "density_comfortable", "density_compact", "trash",
        "file_generic", "file_archive", "file_video", "file_audio", "file_image", "file_doc", "file_code",
    }
    assert required.issubset(ICON_NAMES)
    for name in required:
        pm = icon_pixmap(name, "#4f4be0", size=18, dpr=1.5)
        assert not pm.isNull()
        assert pm.width() == 27 and pm.height() == 27
        assert pm.devicePixelRatio() == 1.5
    assert not themed_icon("download").isNull()
    app.processEvents()


def test_file_category_maps_extensions_and_releases():
    assert file_category_for("ubuntu.iso") == ("file_archive", "archive")
    assert file_category_for("clip.mp4") == ("file_video", "video")
    assert file_category_for("album.flac") == ("file_audio", "audio")
    assert file_category_for("photo.png") == ("file_image", "image")
    assert file_category_for("report.pdf") == ("file_doc", "document")
    assert file_category_for("config.dat") == ("file_code", "program")
    assert file_category_for("Sample · v2", is_release=True) == ("package", "release")
    for _, tint_key in (file_category_for("a.zip"), file_category_for("b.unknown"),
                        file_category_for("c", is_release=True)):
        assert tint_key in FILE_TINTS_LIGHT
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_icons.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'desktop.ui.icons'`.

- [ ] **Step 3: Implement `desktop/ui/icons.py`**

Define all inline Lucide-style SVG strings (`viewBox="0 0 24 24"`, `stroke-width="1.75"`, `stroke-linecap="round"`, `stroke-linejoin="round"`, `stroke="currentColor"`), plus multicolor gradient `logo_prism`. Cache rendered `QPixmap` by `(name, color, size, round(dpr, 2))` using `QSvgRenderer` into transparent `QImage`/`QPixmap` with `setDevicePixelRatio(dpr)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest -q tests/test_ui_icons.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/ui/icons.py tests/test_ui_icons.py
git commit -m "feat(ui): add inline Lucide-style SVG icon kit with HiDPI caching"
```

---

### Task 3: Prism Widget Primitives & Toast Manager (`desktop/ui/widgets.py`, `desktop/ui/toast.py`)

**Files:**
- Create: `desktop/ui/widgets.py`
- Create: `desktop/ui/toast.py`
- Test: `tests/test_ui_widgets.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager.theme_manager`, `desktop.ui.icons.themed_icon`, `desktop.ui.icons.icon_pixmap`.
- Produces:
  - `desktop.ui.widgets`:
    - `CanvasFrame(QWidget)`: paints `bg_canvas` + 2 subtle radial ambient glows (`ambient_1`, `ambient_2`).
    - `FloatingSidebarFrame(QFrame)`: rounded `14px` sidebar surface with hairline border + top specular rim.
    - `MainSheetFrame(QFrame)`: rounded `12px` inset sheet with soft elevation border.
    - `CardFrame(QFrame)`: reusable `10px` rounded section card (`title: str = ""`, `subtitle: str = ""`, `.body_layout: QVBoxLayout`).
    - `SegmentedControl(QWidget)`: pill tab selector (`items: Sequence[tuple[str, str]]`, `set_count(key, count)`, `set_current_index(int)`, `current_index() -> int`, signal `currentChanged = Signal(int)`).
    - `PillButton(QPushButton)`: rounded pill primary/secondary button with optional leading SVG icon.
    - `IconButton(QToolButton)`: `30×30` ghost icon button with tooltip & theme-reactive icon tinting.
    - `SearchInput(QFrame)`: rounded search field exposing `.line_edit: QLineEdit`, `.text() -> str`, `.setText(str)`, `.focus_search()`, inline `Ctrl K` keycap badge that swaps to clear `×` button when non-empty, signal `textChanged = Signal(str)`.
    - `StatusBadge(QWidget)`: semantic pill (`set_status(text: str, tone: str = "neutral", *, icon: str = "", live: bool = False)`).
    - `SmoothProgressBar(QProgressBar)`: drop-in `QProgressBar` subclass with interpolated display value (`QVariantAnimation`, instant in `reduced_motion`), `set_state(state: Literal["idle", "downloading", "verifying", "completed", "paused", "error"])`, active shimmer timer only while `state == "downloading"` and `not theme_manager.reduced_motion`, automatic timer stop on `hideEvent`/destruction.
  - `desktop.ui.toast.ToastManager(QObject)`: `.show_toast(message: str, *, tone: str = "info", duration_ms: int = 2600) -> None`, `.active_message() -> str`.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_widgets.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

from desktop.ui.toast import ToastManager
from desktop.ui.widgets import SearchInput, SegmentedControl, SmoothProgressBar, StatusBadge


def test_segmented_control_switches_and_updates_counts():
    app = QApplication.instance() or QApplication([])
    seg = SegmentedControl([("all", "Tất cả"), ("done", "Hoàn tất")])
    changed = []
    seg.currentChanged.connect(changed.append)
    seg.set_count("all", 5)
    assert seg.current_index() == 0
    seg.set_current_index(1)
    assert seg.current_index() == 1
    assert changed == [1]
    seg.close()


def test_search_input_toggles_keycap_and_clear_button():
    app = QApplication.instance() or QApplication([])
    search = SearchInput("Tìm tệp…")
    search.show()
    app.processEvents()
    assert search.keycap.isVisible()
    assert not search.clear_button.isVisible()
    search.setText("config")
    app.processEvents()
    assert not search.keycap.isVisible()
    assert search.clear_button.isVisible()
    search.clear_button.click()
    assert search.text() == ""
    search.close()


def test_smooth_progress_bar_stops_shimmer_when_idle_or_offscreen():
    app = QApplication.instance() or QApplication([])
    bar = SmoothProgressBar()
    bar.setRange(0, 1000)
    bar.set_state("downloading")
    bar.setValue(500)
    assert bar.value() == 500
    assert not bar._shimmer_timer.isActive()  # reduced_motion in offscreen
    bar.set_state("verifying")
    bar.set_state("completed")
    bar.close()


def test_status_badge_and_toast_manager_work_safely_offscreen():
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(640, 480)
    host.show()
    badge = StatusBadge(host)
    badge.set_status("Đang tải", "accent", icon="download", live=True)
    assert "Đang tải" in badge.text()
    toasts = ToastManager(host)
    toasts.show_toast("Đã sao chép SHA-256", tone="success", duration_ms=50)
    assert toasts.active_message() == "Đã sao chép SHA-256"
    host.close()
    app.processEvents()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_widgets.py`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `desktop/ui/widgets.py` and `desktop/ui/toast.py`**

- Connect every custom widget to `theme_manager.theme_changed` so switching Light ↔ Dark repaints and re-tints icons automatically without leaks (use Qt parent ownership / `destroyed` cleanup).
- Ensure `SmoothProgressBar` inherits `QProgressBar` so existing `setRange(0, 1000)`, `setValue()`, `value()`, and accessibility attributes remain 100% compatible with `MainWindow`.
- Ensure `ToastManager` positions its floating toast pill cleanly at bottom-right above the 30px status bar and cancels its dismiss timer safely if `host` closes.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest -q tests/test_ui_widgets.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/ui/widgets.py desktop/ui/toast.py tests/test_ui_widgets.py
git commit -m "feat(ui): add Prism widget primitives, SmoothProgressBar, and ToastManager"
```

---

### Task 4: Live Speed Sparkline Card & Upgraded `SessionSummary` (`desktop/ui/sparkline.py`, `desktop/summary.py`)

**Files:**
- Create: `desktop/ui/sparkline.py`
- Modify: `desktop/summary.py`
- Test: `tests/test_ui_sparkline.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager.theme_manager`, `desktop.ui.widgets.CardFrame`, `desktop.ui.icons.themed_icon`, `client.DownloadResult`.
- Produces:
  - `desktop.ui.sparkline.SpeedSparklineCard(QFrame)`: `.update_metrics(rate_bps: float, peak_bps: float, samples: Sequence[tuple[float, float]], active_sources: int, total_sources: int) -> None`, `.reset() -> None`, `.set_compact(collapsed: bool) -> None`.
  - `desktop.ui.sparkline.AreaRateChart(QWidget)`: drop-in replacement for `RateChart` with `.set_samples(samples: list[tuple[float, float]]) -> None`, drawing real samples only (never synthetic curves) with gradient area fill + dashed horizontal gridlines + tabular axes.
  - `desktop.summary.SessionSummary(CardFrame)`: preserves `.details`, `.sha`, `.path`, `.chart`, `.copy_button`, `.folder_button`, `.set_result(...)`; adds signal `copied = Signal(str)` emitted when SHA-256 is copied (so `MainWindow` shows Toast) and 4 KPI summary chips (`Trung bình`, `Đỉnh`, `Thời lượng`, `Tổng lưu`).

- [ ] **Step 1: Write the failing tests in `tests/test_ui_sparkline.py`**

```python
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from client import DownloadResult
from desktop.summary import SessionSummary
from desktop.ui.sparkline import AreaRateChart, SpeedSparklineCard


def test_speed_sparkline_card_formats_live_and_idle_states():
    app = QApplication.instance() or QApplication([])
    card = SpeedSparklineCard()
    card.show()
    card.update_metrics(10 * 1_048_576, 15 * 1_048_576, [(0.0, 5e6), (1.0, 10e6)], 2, 3)
    assert "10.0 MiB/s" in card.speed_label.text()
    assert "15.0 MiB/s" in card.peak_label.text()
    assert "2/3" in card.sources_label.text()
    card.reset()
    assert "0.0 MiB/s" in card.speed_label.text()
    card.close()


def test_area_rate_chart_and_session_summary_emit_copied_signal():
    app = QApplication.instance() or QApplication([])
    chart = AreaRateChart()
    chart.resize(400, 140)
    chart.set_samples([(0.0, 1_048_576.0), (1.0, 2_097_152.0)])
    chart.repaint()

    summary = SessionSummary()
    copied = []
    summary.copied.connect(copied.append)
    result = DownloadResult(Path("out.dat"), "a" * 64, 4096, {"S1": 4096}, {"S1": 1}, set(), ("S1",))
    summary.set_result(result, 2.0, [(0.0, 1e6), (2.0, 2e6)], set())
    assert summary.result_panel.isVisible() or not summary.result_panel.isHidden()
    summary.copy_button.click()
    assert copied == ["a" * 64]
    summary.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_sparkline.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'desktop.ui.sparkline'`.

- [ ] **Step 3: Implement `desktop/ui/sparkline.py` and refactor `desktop/summary.py`**

- In `AreaRateChart.paintEvent`, preserve the exact real-samples-only rule: 0 samples → `"Chưa có mẫu tốc độ."`, 1 sample → single-sample text, ≥2 samples → crisp polyline + translucent vertical gradient area fill (`28% → 0%` accent) + dashed horizontal gridlines.
- In `SessionSummary`, keep exact wording `"từ checkpoint"` and all existing attribute names (`details`, `sha`, `path`, `chart`, `copy_button`, `folder_button`, `result_panel`, `empty`) so `test_desktop.py:263-267` stays 100% green.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest -q tests/test_ui_sparkline.py tests/test_desktop.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/ui/sparkline.py desktop/summary.py tests/test_ui_sparkline.py
git commit -m "feat(ui): add SpeedSparklineCard, AreaRateChart, and modern SessionSummary"
```

---

### Task 5: Custom Rich Row Delegates & State-Aware Hover Quick Actions (`desktop/ui/delegates.py`)

**Files:**
- Create: `desktop/ui/delegates.py`
- Test: `tests/test_ui_delegates.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager.theme_manager`, `desktop.ui.icons.icon_pixmap`, `desktop.ui.icons.file_category_for`.
- Produces:
  - Custom data roles: `ROLE_SUBTITLE`, `ROLE_TONE`, `ROLE_PROGRESS`, `ROLE_JOB_STATE`, `ROLE_IS_RELEASE`, `ROLE_ACTIONS`, `ROLE_SPECTRUM_COLOR`, `ROLE_SHARE_RATIO`.
  - `RichFileDelegate(QStyledItemDelegate)`: paints `28×28` tinted file-type tile + elided primary title + muted subtitle on col 0, tabular right-aligned size, semantic status pill, and hover quick-action pill on trailing column; emits `action_triggered = Signal(int, str)` (`row`, `action_id`).
  - `TransferQueueDelegate(QStyledItemDelegate)`: supports `set_compact(bool)` (`46px` vs `32px`), paints file/package tile + 2-line metadata, semantic status pill, optional inline progress bar, and hover quick-actions strictly from `ROLE_ACTIONS` (never synthesizing disallowed actions for `waiting` rows); emits `action_triggered = Signal(int, str)`.
  - `ServerContributionDelegate(QStyledItemDelegate)`: paints spectrum color dot on col 0, semantic status pill on col 1, and subtle background contribution bar behind `%` on col 4.
  - Helper `format_human_size(size_bytes: int) -> str` (used for subtitle/display hints while canonical `QTableWidgetItem.text()` stays untouched for tests).

- [ ] **Step 1: Write the failing tests in `tests/test_ui_delegates.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QTableWidget, QTableWidgetItem

from desktop.ui.delegates import (
    ROLE_ACTIONS, ROLE_JOB_STATE, ROLE_SUBTITLE, ROLE_TONE,
    RichFileDelegate, ServerContributionDelegate, TransferQueueDelegate,
)


def test_delegates_paint_safely_with_long_names_and_emit_hover_actions():
    app = QApplication.instance() or QApplication([])
    table = QTableWidget(1, 4)
    delegate = TransferQueueDelegate(table)
    table.setItemDelegate(delegate)
    item0 = QTableWidgetItem("very_long_" + "x" * 120 + ".iso")
    item0.setData(ROLE_SUBTITLE, "S1, S2, S3 · 3/3 khớp")
    item0.setData(ROLE_JOB_STATE, "paused")
    item3 = QTableWidgetItem("2026-12-15 01:00")
    item3.setData(ROLE_ACTIONS, (("retry", "Tiếp tục"), ("remove", "Xóa")))
    table.setItem(0, 0, item0)
    table.setItem(0, 1, QTableWidgetItem("Đã dừng"))
    table.setItem(0, 2, QTableWidgetItem(""))
    table.setItem(0, 3, item3)
    table.resize(700, 120)
    table.show()
    app.processEvents()

    # Paint onto offscreen image to guarantee zero QPainter errors on long elided strings
    image = QImage(700, 120, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 220, 46)
    delegate.paint(painter, opt, table.model().index(0, 0))
    painter.end()

    # Trigger quick-action click safely & ignore out-of-bounds / empty actions
    triggered = []
    delegate.action_triggered.connect(lambda r, a: triggered.append((r, a)))
    opt_last = QStyleOptionViewItem()
    opt_last.rect = QRect(480, 0, 200, 46)
    rects = delegate.action_rects(opt_last.rect, (("retry", "Tiếp tục"), ("remove", "Xóa")))
    assert len(rects) == 2
    center = rects[0][1].center()
    click = QMouseEvent(QEvent.Type.MouseButtonRelease, center, center,
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    assert delegate.editorEvent(click, table.model(), opt_last, table.model().index(0, 3)) is True
    assert triggered == [(0, "retry")]

    # Empty action list (e.g. waiting row with no pause) must not emit anything
    item3.setData(ROLE_ACTIONS, ())
    assert delegate.editorEvent(click, table.model(), opt_last, table.model().index(0, 3)) is False
    assert triggered == [(0, "retry")]

    # Verify RichFileDelegate and ServerContributionDelegate instantiate cleanly
    assert RichFileDelegate(table) is not None
    assert ServerContributionDelegate(table) is not None
    table.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_delegates.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'desktop.ui.delegates'`.

- [ ] **Step 3: Implement `desktop/ui/delegates.py`**

Implement `RichFileDelegate`, `TransferQueueDelegate`, and `ServerContributionDelegate` with antialiasing, elided text (`Qt.TextElideMode.ElideMiddle` for filenames/paths), HiDPI icon tiles, theme-reactive colors from `theme_manager`, and safe hit-testing (`action_rects()`) that guards against empty actions or invalid indices.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest -q tests/test_ui_delegates.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/ui/delegates.py tests/test_ui_delegates.py
git commit -m "feat(ui): add custom rich table delegates with state-aware hover actions"
```

---

### Task 6: Spectrum `ChunkMap` Upgrade & Collapsible `BottomInspector` (`desktop/chunk_map.py`, `desktop/ui/inspector.py`)

**Files:**
- Create: `desktop/ui/inspector.py`
- Modify: `desktop/chunk_map.py`
- Test: `tests/test_chunk_map.py` (existing, must pass unchanged) + Create `tests/test_ui_inspector.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager.theme_manager`, `desktop.ui.widgets.CardFrame`, `desktop.ui.widgets.SegmentedControl`, `desktop.ui.icons.themed_icon`.
- Produces:
  - `desktop.chunk_map.ChunkMap`: preserves exact public API (`attach`, `refresh`, `previous_page`, `next_page`, `note`, `grid.chunk_description`), now renders rounded `3px` spectrum-colored pills, circular failover indicator, and theme-reactive legend/colors.
  - `desktop.ui.inspector.BottomInspector(QFrame)`:
    - `.add_tab(key: str, label: str, widget: QWidget) -> int`
    - `.set_current_tab(index: int) -> None`
    - `.is_expanded() -> bool`
    - `.set_expanded(expanded: bool, *, animate: bool = True) -> None`
    - `.toggle() -> bool`
    - signal `expanded_changed = Signal(bool)`

- [ ] **Step 1: Write the failing tests in `tests/test_ui_inspector.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from desktop.chunk_map import ChunkMap, ChunkTrace
from desktop.ui.inspector import BottomInspector
from desktop.ui.theme_manager import theme_manager


def test_bottom_inspector_defaults_expanded_and_toggles_cleanly():
    app = QApplication.instance() or QApplication([])
    inspector = BottomInspector()
    inspector.add_tab("info", "Thông tin & Thao tác", QLabel("Chi tiết"))
    inspector.add_tab("speed", "Tốc độ trực tiếp", QLabel("Đồ thị"))
    inspector.show()
    app.processEvents()

    assert inspector.is_expanded() is True
    assert inspector.stack.currentIndex() == 0
    inspector.set_current_tab(1)
    assert inspector.stack.currentIndex() == 1
    assert inspector.toggle() is False
    assert inspector.is_expanded() is False
    assert inspector.toggle() is True
    assert inspector.is_expanded() is True
    inspector.close()


def test_chunk_map_repaints_cleanly_across_theme_toggle():
    app = QApplication.instance() or QApplication([])
    widget = ChunkMap()
    widget.attach(ChunkTrace())
    widget.show()
    prev = theme_manager.mode
    try:
        theme_manager.toggle_theme()
        widget.repaint()
        theme_manager.toggle_theme()
        widget.repaint()
    finally:
        theme_manager.set_theme(prev)
        widget.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_inspector.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'desktop.ui.inspector'`.

- [ ] **Step 3: Implement `desktop/ui/inspector.py` and upgrade `desktop/chunk_map.py`**

- In `desktop/chunk_map.py`: pull `_SOURCE_COLORS` dynamically from `theme_manager.spectrum_colors()`, connect `theme_manager.theme_changed` to re-render legend & repaint `_Grid`, draw rounded `3px` pills with antialiasing, circular danger dot (`5px`) for `rerouted` chunks, and subtle inner highlight for `active` chunks. Wrap `ChunkMap` cleanly inside a sleek surface without breaking any existing attribute names (`grid`, `note`, `legend`, `range_label`, `previous_page`, `next_page`).
- In `desktop/ui/inspector.py`: build `BottomInspector` with a `36px` header strip (`SegmentedControl` tabs on left + chevron collapse button on right) and `QStackedWidget` body; animate height via `QPropertyAnimation` (`220ms OutCubic`, instant when `theme_manager.reduced_motion`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest -q tests/test_chunk_map.py tests/test_ui_inspector.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/chunk_map.py desktop/ui/inspector.py tests/test_ui_inspector.py
git commit -m "feat(ui): upgrade ChunkMap to spectrum pills and add collapsible BottomInspector"
```

---

### Task 7: Client Sub-Views Overhaul (`CatalogPage`, `ReleasePanel`, `QueueView`, `ConfigForm`)

**Files:**
- Modify: `desktop/client_catalog.py`
- Modify: `desktop/release_views.py` (`ReleasePanel` portion)
- Modify: `desktop/queue_view.py`
- Modify: `desktop/config_form.py`
- Test: `tests/test_desktop.py`, `tests/test_lan_desktop.py`, `tests/test_transfer_queue.py` + Create `tests/test_ui_client_views.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager`, `desktop.ui.widgets`, `desktop.ui.delegates`, `desktop.ui.inspector`, `desktop.ui.sparkline.AreaRateChart`, `desktop.ui.icons`.
- Produces:
  - `CatalogPage`: preserves `.table`, `.search`, `.status`, `.sources`, `.refresh_button`, `.choose_button`, `.connect_button`, signals `file_chosen`, `refresh_requested`, `connect_requested`; adds `.set_embedded_search(hidden: bool)` and `.item_count() -> int`, signal `count_changed = Signal(int)`.
  - `ReleasePanel`: preserves `.table`, `.status`, `.refresh`, `.link_button`, `.details`, signals `reload`, `open_release`, `open_link`; adds `.set_search_query(text: str)`, signal `count_changed = Signal(int)`.
  - `QueueView`: preserves `.tables` (`[queue_table, history_table]`), `.tabs` (hidden `tabBar()` driven by `SegmentedControl`), `.start_button`, `.stop_button`, `.retry_button`, `.remove_button`, `.open_button`, `.folder_button`, `.details`, signals `start`, `stop`, `retry`, `remove`; adds `.inspector: BottomInspector`, `.set_search_query(text: str)`, `.set_compact_density(compact: bool)`, `.update_live_speed(samples, status_text)`, signal `copied_digest = Signal(str)`.
  - `ConfigForm`: preserves `.rows`, `.connection_summary`, `.check_status_button`, `.filename_input`, `.output_input`, `.advanced_toggle`, `.advanced_content`, `.chunk_size`, `.connect_timeout`, `.read_timeout`, `.reconnect_attempts`, `.error_label`, signal `changed`; adds signal `status_updated = Signal(int, int, int)` (`ready, checked, total`) for passive Sidebar/StatusBar badge updates.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_client_views.py`**

```python
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from client import ClientConfig, ServerEndpoint
from desktop.config_form import ConfigForm
from desktop.queue_view import QueueView
from desktop.transfer_queue import TransferQueue


def test_queue_view_has_expanded_inspector_and_density_and_search(tmp_path):
    app = QApplication.instance() or QApplication([])
    q = TransferQueue(tmp_path / "q.sqlite3")
    cfg = ClientConfig((ServerEndpoint("S1", "127.0.0.1", 5001),), "alpha.iso", tmp_path / "alpha.iso")
    cfg2 = ClientConfig((ServerEndpoint("S1", "127.0.0.1", 5001),), "beta.zip", tmp_path / "beta.zip")
    q.add(cfg)
    q.add(cfg2)

    view = QueueView()
    view.show()
    view.show_jobs(q.items(), auto=False, active=False)
    app.processEvents()

    assert view.inspector.is_expanded() is True
    assert view.retry_button.isVisible()
    view.set_search_query("BETA")
    assert view.tables[0].isRowHidden(0) is True
    assert view.tables[0].isRowHidden(1) is False
    view.set_compact_density(True)
    assert view.tables[0].verticalHeader().defaultSectionSize() == 32
    view.set_compact_density(False)
    assert view.tables[0].verticalHeader().defaultSectionSize() == 46
    view.close()
    q.close()


def test_config_form_uses_cards_and_emits_passive_status_counts():
    app = QApplication.instance() or QApplication([])
    form = ConfigForm()
    counts = []
    form.status_updated.connect(lambda r, c, t: counts.append((r, c, t)))
    form.add_server("S1", "127.0.0.1", 5001)
    assert counts and counts[-1][2] == 1
    assert form.advanced_content.isHidden()
    form.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_client_views.py`
Expected: FAIL (`AttributeError: 'QueueView' object has no attribute 'inspector'`).

- [ ] **Step 3: Refactor `CatalogPage`, `ReleasePanel`, `QueueView`, and `ConfigForm`**

- Apply `RichFileDelegate` to `CatalogPage.table` and `ReleasePanel.table` (keeping exact canonical text in `QTableWidgetItem` and adding subtitle/tone/actions metadata via custom roles). Hover `Tải tệp…` on `CatalogPage` invokes `_choose()`.
- In `QueueView`: hide native `self.tabs.tabBar()` and drive it with `SegmentedControl([("queue", "Hàng đợi"), ("history", "Lịch sử")])`; add density toggle (`Thoáng / Gọn`), `TransferQueueDelegate` with strict state-based hover quick actions (`running→stop`, `paused/failed→retry,remove`, `waiting→remove`, `done→open,folder,copy_sha`), and vertical `QSplitter` containing `BottomInspector` (expanded by default, Tab 0 `Thông tin & Thao tác` with `details` + Copy SHA-256 button + action buttons; Tab 1 `Tốc độ phiên trực tiếp` with `AreaRateChart`).
- In `ConfigForm`: replace `QGroupBox` with `CardFrame`, style `ServerRow` with pill status dot and ghost delete icon button, keep `advanced_toggle`/`advanced_content` hidden by default with animated chevron text/icon.

- [ ] **Step 4: Run tests to verify all old and new tests pass**

Run: `python -m pytest -q tests/test_ui_client_views.py tests/test_desktop.py tests/test_lan_desktop.py tests/test_transfer_queue.py`
Expected: PASS (100% green).

- [ ] **Step 5: Commit**

```bash
git add desktop/client_catalog.py desktop/release_views.py desktop/queue_view.py desktop/config_form.py tests/test_ui_client_views.py
git commit -m "feat(ui): overhaul Catalog, Releases, QueueView, and ConfigForm with Prism components"
```

---

### Task 8: Client `MainWindow` Prism 2-Zone Shell & `desktop_app.py` (`desktop/window.py`, `desktop_app.py`)

**Files:**
- Modify: `desktop/window.py`
- Modify: `desktop_app.py`
- Test: `tests/test_desktop.py`, `tests/test_lan_desktop.py`, `tests/test_transfer_queue.py` + Create `tests/test_ui_mainwindow.py`

**Interfaces:**
- Consumes: All modules in `desktop.ui.*`, upgraded `CatalogPage`, `ReleasePanel`, `QueueView`, `ConfigForm`, `ChunkMap`, `SessionSummary`.
- Produces:
  - `MainWindow` preserving all tested attributes (`pages`, `library`, `catalog`, `release_panel`, `config_form`, `queue_view`, `nav_buttons[0..3]`, `start_button`, `cancel_button`, `check_button`, `enqueue_button`, `lab_button`, `speed_value`, `eta_value`, `percent`, `progress`, `progress_text`, `integrity_value`, `server_table`, `summary`, `chunk_map`, `activity_list`, `full_log`, `_lan_dialog`).
  - New shell members: `.sidebar`, `.sidebar_collapsed`, `.toggle_sidebar()`, `.toolbar_cta`, `.toolbar_search: SearchInput`, `.speed_card: SpeedSparklineCard`, `.toast: ToastManager`, `.theme_button`, `.status_bar_widget`, `.toggle_inspector()`.
  - Shortcuts: `Alt+1..4` (nav), `Ctrl+K` (focus search), `Ctrl+B` (collapse/expand sidebar), `Ctrl+J` (toggle inspector/evidence), `Ctrl+Enter` (start download).

- [ ] **Step 1: Write the failing tests in `tests/test_ui_mainwindow.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from desktop.ui.theme_manager import theme_manager
from desktop.window import MainWindow


def test_mainwindow_prism_shell_sidebar_collapse_theme_and_search():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()
    app.processEvents()
    prev_theme = theme_manager.mode
    try:
        # Sidebar expands/collapses cleanly
        assert window.sidebar_collapsed is False
        assert window.sidebar.width() >= 200
        window.toggle_sidebar()
        app.processEvents()
        assert window.sidebar_collapsed is True
        assert window.sidebar.maximumWidth() == 60
        window.toggle_sidebar()
        assert window.sidebar_collapsed is False

        # Toolbar search syncs bidirectionally with catalog.search
        window.toolbar_search.setText("report")
        assert window.catalog.search.text() == "report"
        window.catalog.search.setText("GUIDE")
        assert window.toolbar_search.text() == "GUIDE"

        # Theme toggle updates cleanly without breaking window
        window.theme_button.click()
        assert theme_manager.mode != prev_theme
        window.theme_button.click()
        assert theme_manager.mode == prev_theme

        # Toolbar CTA is separate from start_button
        assert window.toolbar_cta is not window.start_button
    finally:
        theme_manager.set_theme(prev_theme)
        window.close()
        app.processEvents()


def test_manual_stop_clears_queue_auto_flag(monkeypatch):
    from client import DownloadController

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        window._controller = DownloadController()
        window._running = True
        window._queue_auto = True
        monkeypatch.setattr(window, "_confirm_box", lambda *a, **k: True)
        window._cancel_download()
        assert window._queue_auto is False
    finally:
        window._running = False
        window.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_mainwindow.py`
Expected: FAIL (`AttributeError: 'MainWindow' object has no attribute 'sidebar_collapsed'`).

- [ ] **Step 3: Rebuild `MainWindow` shell in `desktop/window.py` and wire `ThemeManager` in `desktop_app.py`**

- Wrap central widget in `CanvasFrame` with `8px` outer padding and `8px` spacing between `FloatingSidebarFrame` (`228px` expanded ↔ `60px` rail via `QPropertyAnimation`) and `MainSheetFrame`.
- Build Sidebar: Brand header (`logo_prism` + `ShareDownload` + collapse button), grouped nav items (`KHO TỆP`, `PHIÊN TẢI`, `HỆ THỐNG`) keeping `self.nav_buttons = [btn_catalog, btn_active, btn_config, btn_queue]` so `test_lan_desktop.py` (`nav_buttons[2]`) and `test_transfer_queue.py` (`nav_buttons[3]`) work identically; passive count badges; `SpeedSparklineCard`; footer with LAN status pill, Light/Dark toggle, and Settings shortcut.
- Build Main Sheet: `52px` Top Toolbar (`toolbar_cta`, 5 global `IconButton`s, `SearchInput` `Ctrl+K` synced 2-way); `self.pages` (`0`: Library with `SegmentedControl` driving hidden-tabBar `self.library`; `1`: Hero Transfer Card with `SmoothProgressBar` + collapsible Evidence Panel (`ChunkMap` + `server_table` with `ServerContributionDelegate` + `AreaRateChart` / `activity_list`) + top-level `SessionSummary`; `2`: `ConfigForm`; `3`: Full Log; `4`: `QueueView`); `30px` Bottom Status Bar with passive queue/source counts, `shutil.disk_usage`, and `Ctrl+J` inspector toggle; `ToastManager` connected to copy/save/queue events.
- In `_cancel_download()`, set `self._queue_auto = False` when user confirms manual stop.
- Apply `theme_manager.apply_to(self)` + `sync_window_titlebar` on init and on `theme_changed`. Update `desktop_app.py` to apply global app font & theme cleanly.

- [ ] **Step 4: Run all Client GUI tests**

Run: `python -m pytest -q tests/test_ui_mainwindow.py tests/test_desktop.py tests/test_lan_desktop.py tests/test_transfer_queue.py`
Expected: PASS (100% green).

- [ ] **Step 5: Commit**

```bash
git add desktop/window.py desktop_app.py tests/test_ui_mainwindow.py
git commit -m "feat(ui): rebuild Client MainWindow with Prism 2-zone shell, sidebar, and inspector"
```

---

### Task 9: Client Dialogs Refresh (`LanConnectionDialog`, `LabDialog`, `ReleaseDetail`, `ReleaseShareDialog`, `ReleaseComposer`)

**Files:**
- Modify: `desktop/lan_connection.py`
- Modify: `desktop/lab_dialog.py`
- Modify: `desktop/release_share.py`
- Modify: `desktop/release_views.py` (`ReleaseDetail`, `ReleaseComposer`)
- Test: `tests/test_release_share.py`, `tests/test_lan_desktop.py`, `tests/test_network_lab.py` + Create `tests/test_ui_dialogs.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager.theme_manager`, `desktop.ui.widgets.CardFrame`, `desktop.ui.icons.icon_pixmap`, `desktop.ui.toast.ToastManager`.
- Produces: Refreshed Prism-styled dialogs preserving all existing attributes, button labels (`'Sao chép liên kết'`, `'Lưu mã QR…'`), and signals; `ReleaseShareDialog` wraps QR preview in a dedicated `#ffffff` rounded frame (`qrFrame`) regardless of Dark Mode.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_dialogs.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFrame

from client import ServerEndpoint
from desktop.lab_dialog import LabDialog
from desktop.lan_connection import LanConnectionDialog
from desktop.release_share import ReleaseShareDialog
from desktop.release_views import ReleaseComposer, ReleaseDetail
from desktop.ui.theme_manager import theme_manager
from file_store import FileStore


def test_all_dialogs_render_cleanly_in_dark_mode_and_qr_keeps_white_frame(tmp_path):
    app = QApplication.instance() or QApplication([])
    prev = theme_manager.mode
    theme_manager.set_theme("dark")
    try:
        source = tmp_path / "readme.txt"
        source.write_text("hello", encoding="utf-8")
        manifest = FileStore(tmp_path / "store").publish_release("Pkg", "v1", "notes", [source])

        share = ReleaseShareDialog(None, manifest, [ServerEndpoint("S1", "127.0.0.1", 5001)])
        qr_frame = share.findChild(QFrame, "qrFrame")
        assert qr_frame is not None
        assert "#ffffff" in qr_frame.styleSheet().lower()
        share.close()

        for dlg in (LanConnectionDialog(None), LabDialog(None),
                    ReleaseDetail(None, manifest, 1), ReleaseComposer(None, True)):
            dlg.show()
            app.processEvents()
            dlg.close()
    finally:
        theme_manager.set_theme(prev)
        app.processEvents()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_dialogs.py`
Expected: FAIL (`AssertionError: assert qr_frame is not None`).

- [ ] **Step 3: Refresh all 5 dialogs with Prism header/card/footer styling and DWM sync**

- Apply `theme_manager.apply_to(self)` + `sync_window_titlebar` to all 5 dialogs.
- Give each dialog clean `20–24px` margins, header with icon + title + muted subtitle, `CardFrame` grouping, and clean footer alignment.
- In `ReleaseShareDialog`: place QR `QLabel` inside `QFrame(objectName="qrFrame")` with explicit `background: #ffffff; border-radius: 12px; padding: 12px;` so Dark Mode never darkens the QR quiet zone; trigger `ToastManager` when `'Sao chép liên kết'` is clicked; preserve exact button texts `'Sao chép liên kết'` and `'Lưu mã QR…'` and untouched `_qr_image()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest -q tests/test_ui_dialogs.py tests/test_release_share.py tests/test_lan_desktop.py tests/test_network_lab.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add desktop/lan_connection.py desktop/lab_dialog.py desktop/release_share.py desktop/release_views.py tests/test_ui_dialogs.py
git commit -m "feat(ui): refresh Client dialogs with Prism cards, DWM sync, and dark-safe QR frame"
```

---

### Task 10: Synchronized Server & Demo Overhaul (`server_app.py`) + Full CI & Portable Verification

**Files:**
- Modify: `server_app.py`
- Test: `tests/test_server_desktop.py` + Create `tests/test_ui_server.py`

**Interfaces:**
- Consumes: `desktop.ui.theme_manager`, `desktop.ui.widgets` (`CanvasFrame`, `FloatingSidebarFrame`, `MainSheetFrame`, `CardFrame`, `SegmentedControl`, `StatusBadge`, `PillButton`, `IconButton`), `desktop.ui.delegates.RichFileDelegate`, `desktop.ui.toast.ToastManager`, `desktop.ui.icons`.
- Produces:
  - `NodeWindow`: preserves `.node`, `.service_button`, `.discovery_status`, `.discovery`, `.host`, `.port`, `.files`, `.package_rows`, `.library`, `.sync_status`, `.notice`, `.log`; adds modern toolbar, network/cluster `CardFrame`, `SegmentedControl` driving hidden-tabBar `self.library`, collapsible operation log, Toast feedback on copy address / copy SHA-256, signal `service_state_changed = Signal(str, bool, str)` (`node_name, running, endpoint_text`).
  - `DemoWindow(QWidget)`: replaces legacy `QTabWidget` with 2-zone `CanvasFrame` → `FloatingSidebarFrame` (S1/S2/S3 node switcher with live status dot, role label, `host:port`, and Light/Dark toggle) + `MainSheetFrame` (`QStackedWidget` holding `self.nodes`). Preserves `.nodes` list and clean shutdown `closeEvent`.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_server.py`**

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from desktop.ui.theme_manager import theme_manager
from server_app import DemoWindow, NodeWindow


def test_node_window_has_segmented_library_and_collapsible_log(tmp_path):
    app = QApplication.instance() or QApplication([])
    win = NodeWindow("S1", tmp_path / "S1", port=0)
    win.show()
    app.processEvents()
    try:
        assert win.library_segmented.current_index() == 0
        win.library_segmented.set_current_index(1)
        assert win.library.currentIndex() == 1
        assert win.log_toggle.isVisible()
        win.log_toggle.click()
        assert win.log.isHidden()
        win.log_toggle.click()
        assert not win.log.isHidden()
    finally:
        win.close()
        app.processEvents()


def test_demo_window_switches_nodes_via_sidebar_and_toggles_theme(tmp_path):
    app = QApplication.instance() or QApplication([])
    prev = theme_manager.mode
    win = DemoWindow(tmp_path / "demo")
    win.show()
    app.processEvents()
    try:
        assert len(win.nodes) == 3
        assert len(win.node_buttons) == 3
        win.node_buttons[1].click()
        assert win.node_stack.currentIndex() == 1
        win.theme_button.click()
        assert theme_manager.mode != prev
    finally:
        theme_manager.set_theme(prev)
        for node in win.nodes:
            node.node.stop()
            node._job = None
        win.close()
        app.processEvents()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest -q tests/test_ui_server.py`
Expected: FAIL (`AttributeError: 'NodeWindow' object has no attribute 'library_segmented'`).

- [ ] **Step 3: Overhaul `NodeWindow`, `DemoWindow`, and `main()` in `server_app.py`**

- Apply `theme_manager.apply_to(...)` and `sync_window_titlebar` in `NodeWindow`, `DemoWindow`, and sub-dialogs (`_setup`, `_profile`).
- In `NodeWindow`: build top toolbar (`+ Thêm tệp…`, `Tạo gói…`, semantic `Bật / Dừng phục vụ`, `Sao chép địa chỉ`), compact network/cluster `CardFrame`, `SegmentedControl` synced to hidden-tabBar `self.library`, `RichFileDelegate` on `self.files` and `self.package_rows` (keeping exact text in `QTableWidgetItem`), Toast on address & SHA-256 copy, and collapsible `Nhật ký vận hành` card.
- In `DemoWindow`: build 2-zone `CanvasFrame` with `FloatingSidebarFrame` listing `S1`, `S2`, `S3` (`node_buttons`) with live green/muted status dots updated via `NodeWindow.service_state_changed`, Light/Dark toggle (`theme_button`), and `MainSheetFrame` hosting `self.node_stack` (`QStackedWidget`).

- [ ] **Step 4: Run ALL tests from `.github/workflows/windows-portable.yml` plus all new UI tests**

Run:
```powershell
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest -q tests/test_protocol.py tests/test_client.py tests/test_server.py tests/test_resume.py tests/test_download_safety.py tests/test_scheduler.py tests/test_file_utils.py tests/test_network_lab.py tests/test_file_store.py tests/test_cluster_sync.py tests/test_server_desktop.py tests/test_desktop.py tests/test_lan_discovery.py tests/test_lan_desktop.py tests/test_chunk_map.py tests/test_release_store.py tests/test_release_cluster.py tests/test_release_client.py tests/test_transfer_queue.py tests/test_release_reuse.py tests/test_release_share.py tests/test_ui_theme.py tests/test_ui_icons.py tests/test_ui_widgets.py tests/test_ui_sparkline.py tests/test_ui_delegates.py tests/test_ui_inspector.py tests/test_ui_client_views.py tests/test_ui_mainwindow.py tests/test_ui_dialogs.py tests/test_ui_server.py
```
Expected: 100% PASS, 0 failures, 0 skipped due to UI errors.

- [ ] **Step 5: Verify PyInstaller portable spec / dry-run & commit**

Verify `ShareDownload.spec` includes `desktop.ui` submodules automatically via `launcher.py` imports (run `python build_portable.py` if PyInstaller is installed locally, or verify module discovery with Python import check).

```bash
git add server_app.py tests/test_ui_server.py
git commit -m "feat(ui): synchronize Server and Demo windows with Prism design system"
```
