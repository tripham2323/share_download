"""Editable server configuration shared with the CLI schema."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QDoubleSpinBox, QFileDialog, QVBoxLayout, QWidget,
)

from client import ClientConfig, ServerEndpoint, parse_config
from desktop.lan_connection import probe_servers
from desktop.theme import MUTED, NEGATIVE, POSITIVE
from lan_discovery import ConnectionProfile


STATUS_WIDTH = 156
PORT_WIDTH = 88
REMOVE_WIDTH = 72
CHECK_INTERVAL_MS = 5_000
_STATUS_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="server-status")


class ServerRow(QWidget):
    changed = Signal()

    def __init__(self, name: str, host: str, port: int, remove):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel()
        self.status.setFixedWidth(STATUS_WIDTH)
        self.name = QLineEdit(name)
        self.name.setAccessibleName("Tên máy chủ")
        self.name.setPlaceholderText("Tên, ví dụ S1")
        self.host = QLineEdit(host)
        self.host.setAccessibleName("Địa chỉ máy chủ")
        self.host.setPlaceholderText("IP hoặc hostname")
        self.port = QSpinBox()
        self.port.setAccessibleName("Cổng máy chủ")
        self.port.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.port.setRange(1, 65535)
        self.port.setFixedWidth(PORT_WIDTH)
        self.port.setValue(port)
        button = QPushButton("Xóa")
        button.setAccessibleName("Xóa máy chủ")
        button.setFixedWidth(REMOVE_WIDTH)
        button.clicked.connect(lambda: remove(self))
        layout.addWidget(self.status)
        layout.addWidget(self.name, 1)
        layout.addWidget(self.host, 3)
        layout.addWidget(self.port)
        layout.addWidget(button)
        self.name.textChanged.connect(self.changed)
        self.host.textChanged.connect(self.changed)
        self.port.valueChanged.connect(self.changed)

    def address(self) -> tuple[str, int]:
        return self.host.text().strip(), self.port.value()

    def show_status(self, online: bool | None) -> None:
        if not self.address()[0]:
            label, color = "Chưa nhập địa chỉ", MUTED
        elif online is None:
            label, color = "Đang kiểm tra", MUTED
        elif online:
            label, color = "Trực tuyến", POSITIVE
        else:
            label, color = "Không phản hồi", NEGATIVE
        self.status.setText(f'<span style="color:{color}">●</span>&nbsp; {label}')
        self.status.setAccessibleName(label)

    def as_dict(self) -> dict:
        return {"name": self.name.text(), "host": self.host.text(), "port": self.port.value()}


class ConfigForm(QWidget):
    changed = Signal()
    repository_name = ""
    repository_id: str | None = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.config_path = Path.cwd() / "client_config.json"
        self.rows: list[ServerRow] = []
        self._addresses: tuple[tuple[str, int], ...] = ()
        self._results: dict[tuple[str, int], bool] = {}
        self._status_job = None
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._check_statuses)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        summary_bar = QHBoxLayout()
        self.connection_summary = QLabel(objectName="sectionTitle")
        self.check_status_button = QPushButton("Kiểm tra &ngay")
        self.check_status_button.setToolTip("Tự kiểm tra khi trang Kết nối đang mở.")
        self.check_status_button.clicked.connect(self._check_statuses)
        summary_bar.addWidget(self.connection_summary, 1)
        summary_bar.addWidget(self.check_status_button)
        root.addLayout(summary_bar)
        server_group = QGroupBox("Máy chủ nguồn")
        server_layout = QVBoxLayout(server_group)
        heading = QHBoxLayout()
        status_heading = QLabel("Trạng thái", objectName="caption")
        status_heading.setFixedWidth(STATUS_WIDTH)
        heading.addWidget(status_heading)
        for title, stretch in (("Tên", 1), ("IP hoặc hostname", 3)):
            heading.addWidget(QLabel(title, objectName="caption"), stretch)
        port_heading = QLabel("Cổng", objectName="caption")
        port_heading.setFixedWidth(PORT_WIDTH)
        heading.addWidget(port_heading)
        heading.addSpacing(REMOVE_WIDTH)
        server_layout.addLayout(heading)
        self.server_rows = QVBoxLayout()
        server_layout.addLayout(self.server_rows)
        add_button = QPushButton("+ Thêm &máy chủ")
        add_button.clicked.connect(lambda: self.add_server())
        server_layout.addWidget(add_button, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(server_group)

        file_group = QGroupBox("Tải tệp thủ công")
        form = QFormLayout(file_group)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setVerticalSpacing(6)
        self.filename_input = QLineEdit("config.dat")
        self.filename_input.setPlaceholderText("config.dat")
        self.output_input = QLineEdit("downloads/config.dat")
        self.output_input.setPlaceholderText("Chọn đường dẫn lưu")
        file_picker = QPushButton("&Chọn…")
        file_picker.setAccessibleName("Chọn nơi lưu tệp")
        file_picker.clicked.connect(self._choose_output)
        output_row = QWidget()
        output_layout = QHBoxLayout(output_row)
        output_layout.setContentsMargins(0, 0, 0, 0)
        output_layout.addWidget(self.output_input, 1)
        output_layout.addWidget(file_picker)
        form.addRow("&Tên tệp trên máy chủ", self.filename_input)
        output_label = QLabel("&Lưu vào")
        output_label.setBuddy(self.output_input)
        form.addRow(output_label, output_row)
        root.addWidget(file_group)

        self.advanced_toggle = QPushButton("Tùy chọn &nâng cao")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setAccessibleName("Mở hoặc thu gọn tùy chọn nâng cao")
        root.addWidget(self.advanced_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.advanced_content = QGroupBox()
        advanced_form = QFormLayout(self.advanced_content)
        self.chunk_size = QSpinBox()
        self.chunk_size.setRange(1, 1_048_576)
        self.chunk_size.setValue(262_144)
        self.chunk_size.setSuffix(" byte")
        self.connect_timeout = self._seconds(5)
        self.read_timeout = self._seconds(60)
        self.reconnect_attempts = QSpinBox()
        self.reconnect_attempts.setRange(0, 100)
        self.reconnect_attempts.setValue(3)
        advanced_form.addRow("Kích thước chunk", self.chunk_size)
        advanced_form.addRow("Chờ kết nối", self.connect_timeout)
        advanced_form.addRow("Chờ đọc dữ liệu", self.read_timeout)
        advanced_form.addRow("Kết nối lại", self.reconnect_attempts)
        self.advanced_content.hide()
        self.advanced_toggle.toggled.connect(self.advanced_content.setVisible)
        root.addWidget(self.advanced_content)
        self.error_label = QLabel("")
        self.error_label.setObjectName("formError")
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        root.addWidget(self.error_label)
        root.addStretch()
        for widget in (self.filename_input, self.output_input):
            widget.textChanged.connect(self.changed)
        for widget in (self.chunk_size, self.connect_timeout, self.read_timeout,
                       self.reconnect_attempts):
            widget.valueChanged.connect(self.changed)
        self.changed.connect(self._addresses_changed)
        self._render_statuses()

    def showEvent(self, event):
        super().showEvent(event)
        self._results.clear()
        self._render_statuses()
        self._status_timer.start(0)

    def hideEvent(self, event):
        self._status_timer.stop()
        super().hideEvent(event)

    def _addresses_changed(self):
        addresses = tuple(dict.fromkeys(row.address() for row in self.rows if row.host.text().strip()))
        if addresses != self._addresses:
            self._addresses = addresses
            self._results = {key: self._results[key] for key in addresses if key in self._results}
            if self.isVisible() and self._status_job is None:
                self._status_timer.start(350)
        self._render_statuses()

    def _render_statuses(self):
        ready = checked = 0
        for row in self.rows:
            online = self._results.get(row.address())
            ready += online is True
            checked += online is not None
            row.show_status(online)
        if checked:
            text = f"{ready}/{len(self.rows)} máy chủ trực tuyến"
        elif self._addresses:
            text = "Đang kiểm tra máy chủ…"
        else:
            text = "Chưa có địa chỉ máy chủ"
        self.connection_summary.setText(text)
        self.check_status_button.setEnabled(bool(self._addresses) and self._status_job is None)

    def _check_statuses(self):
        if self._status_job is not None:
            addresses, future = self._status_job
            if not future.done():
                self._status_timer.start(40)
                return
            self._status_job = None
            self._results = {key: online for key, online in zip(addresses, future.result())
                             if key in self._addresses}
            self._render_statuses()
            if addresses == self._addresses:
                self._status_timer.start(CHECK_INTERVAL_MS)
                return
        addresses = self._addresses
        if addresses:
            endpoints = tuple(ServerEndpoint("", host, port) for host, port in addresses)
            self._status_job = (addresses, _STATUS_EXECUTOR.submit(probe_servers, endpoints))
            self._status_timer.start(40)
            self._render_statuses()

    @staticmethod
    def _seconds(value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setRange(0.1, 3600.0)
        control.setDecimals(1)
        control.setSuffix(" giây")
        control.setValue(value)
        return control

    def _choose_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Chọn nơi lưu", self.output_input.text())
        if path:
            self.output_input.setText(path)

    def add_server(self, name: str = "", host: str = "", port: int = 5000) -> None:
        row = ServerRow(name, host, port, self.remove_server)
        row.changed.connect(self.changed)
        self.rows.append(row)
        self.server_rows.addWidget(row)
        self.changed.emit()

    def remove_server(self, row: ServerRow) -> None:
        self.rows.remove(row)
        self.server_rows.removeWidget(row)
        row.deleteLater()
        self.changed.emit()

    def catalog_sources(self) -> tuple[ServerEndpoint, ...]:
        """Validate endpoints independently of the transfer filename or target."""
        sources = []
        names = set()
        for row in self.rows:
            name, host = row.name.text().strip(), row.host.text().strip()
            if not name or not host or name in names:
                return ()
            names.add(name)
            sources.append(ServerEndpoint(name, host, row.port.value()))
        return tuple(sources)

    def choose_catalog_file(self, filename: str) -> None:
        target = self.output_input.text().strip()
        previous_name = self.filename_input.text().strip()
        with QSignalBlocker(self):
            if not target:
                self.output_input.setText(str(Path("downloads") / filename))
            elif Path(target).name == previous_name:
                self.output_input.setText(str(Path(target).with_name(filename)))
            self.filename_input.setText(filename)
        self.changed.emit()

    def as_json_dict(self) -> dict:
        identity = {}
        if self.repository_name:
            identity["repository_name"] = self.repository_name
        if self.repository_id:
            identity["repository_id"] = self.repository_id
        return {
            **identity,
            "servers": [row.as_dict() for row in self.rows],
            "filename": self.filename_input.text().strip(),
            "output": self.output_input.text().strip(),
            "chunk_size": self.chunk_size.value(),
            "connect_timeout": self.connect_timeout.value(),
            "read_timeout": self.read_timeout.value(),
            "reconnect_attempts": self.reconnect_attempts.value(),
        }

    def to_client_config(self) -> ClientConfig:
        try:
            config = parse_config(self.as_json_dict(), self.config_path.parent)
        except ValueError as exc:
            self.error_label.setText(str(exc))
            raise
        self.error_label.setText("")
        return config

    def load_file(self, path: Path) -> None:
        path = Path(path).resolve()
        raw = json.loads(path.read_text(encoding="utf-8"))
        parse_config(raw, path.parent)
        self.config_path = path
        self.repository_name = raw.get("repository_name", "") if isinstance(raw.get("repository_name"), str) else ""
        self.repository_id = raw.get("repository_id") if isinstance(raw.get("repository_id"), str) else None
        with QSignalBlocker(self):
            for row in self.rows[:]:
                self.remove_server(row)
            for item in raw["servers"]:
                self.add_server(item["name"], item["host"], item["port"])
            self.filename_input.setText(raw["filename"])
            self.output_input.setText(raw["output"])
            self.chunk_size.setValue(raw.get("chunk_size", 262_144))
            self.connect_timeout.setValue(raw.get("connect_timeout", 5))
            self.read_timeout.setValue(raw.get("read_timeout", 60))
            self.reconnect_attempts.setValue(raw.get("reconnect_attempts", 3))
        self.changed.emit()

    def save_file(self, path: Path) -> None:
        path = Path(path).resolve()
        raw = self.as_json_dict()
        parse_config(raw, path.parent)
        path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.config_path = path
        self.error_label.setText("")
        self.changed.emit()

    def save_connection(self, profile: ConnectionProfile, path: Path) -> None:
        raw = self.as_json_dict()
        raw.update(
            servers=[{"name": node.name, "host": node.host, "port": node.port} for node in profile.servers],
            repository_name=profile.name,
            repository_id=profile.repository_id,
        )
        if raw["output"] and self.config_path.parent != path.parent:
            raw["output"] = str(self.config_path.parent / raw["output"])
        raw["filename"] = raw["filename"] or "config.dat"
        raw["output"] = raw["output"] or str(Path("downloads") / raw["filename"])
        parse_config(raw, path.parent)
        text = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
        with NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as stream:
            pending = Path(stream.name)
            try:
                stream.write(text)
                stream.close()
                pending.replace(path)
            finally:
                pending.unlink(missing_ok=True)
        self.load_file(path)
