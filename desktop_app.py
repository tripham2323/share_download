"""Launch ShareDownload as a PySide6 desktop application."""

from __future__ import annotations

import sys
import sqlite3

try:
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError as exc:
    raise SystemExit("Install desktop dependencies: python -m pip install -r requirements-desktop.txt") from exc

from desktop.window import MainWindow
from runtime_paths import APP_DIR


def main() -> int:
    app = QApplication(sys.argv)
    queue_path = APP_DIR / "transfer-queue.sqlite3"
    lock = QLockFile(str(queue_path) + ".lock")
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.warning(None, "Không mở được hàng đợi",
                            "Đóng cửa sổ ShareDownload khác hoặc chọn thư mục ứng dụng có quyền ghi.")
        return 1
    try:
        window = MainWindow(queue_path)
    except sqlite3.Error as error:
        QMessageBox.warning(None, "Không đọc được hàng đợi", str(error))
        return 1
    for path in (APP_DIR / "client_config.json", APP_DIR / "client_config.example.json"):
        if path.is_file():
            try:
                window.config_form.load_file(path)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(window, "Cấu hình không hợp lệ", str(exc))
            break
    window.show()
    try:
        return app.exec()
    finally:
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
