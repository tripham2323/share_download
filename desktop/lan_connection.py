"""Discover or import a public LAN profile, then verify it before use."""
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
)

from client import ServerEndpoint
from lan_discovery import ConnectionProfile, browse, load_profile, parse_endpoint
from protocol import PROTOCOL_VERSION, ProtocolError, recv_frame, send_frame


def _reachable(server: ServerEndpoint) -> bool:
    try:
        with socket.create_connection((server.host, server.port), timeout=1.5) as sock:
            sock.settimeout(1.5)
            send_frame(sock, {'version': PROTOCOL_VERSION, 'type': 'LIST_FILES'})
            header, _ = recv_frame(sock, max_payload=0)
        return (header['type'] == 'FILE_LIST' and header.get('status') == 'OK'
                and isinstance(header.get('files'), list))
    except (OSError, ProtocolError, UnicodeError):
        return False


def probe_servers(servers: Sequence[ServerEndpoint]) -> tuple[bool, ...]:
    if not servers:
        return ()
    with ThreadPoolExecutor(max_workers=min(8, len(servers))) as executor:
        return tuple(executor.map(_reachable, servers))


class LanConnectionDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Kết nối kho LAN')
        self.resize(590, 330)
        self.profile = None
        self._confirmed = None
        self._future = None
        self._after = None
        self._executor = ThreadPoolExecutor(max_workers=1)
        self.finished.connect(self._dispose)
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self._finish)
        form = QFormLayout(self)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(12)
        self.search_button = QPushButton('Tìm kho trong LAN')
        self.search_button.clicked.connect(lambda: self._run(browse, self._show_found, 'Đang tìm kho…'))
        self.found = QComboBox()
        self.found.setAccessibleName('Các kho tìm thấy')
        self.found.currentIndexChanged.connect(self._choose_found)
        found_row = QHBoxLayout()
        found_row.addWidget(self.found, 1)
        found_row.addWidget(self.search_button)
        form.addRow('Kho trong LAN', found_row)
        self.address = QLineEdit()
        self.address.setPlaceholderText('192.168.1.20:5001')
        self.address.textChanged.connect(self._choose_address)
        self.address.returnPressed.connect(self._check)
        form.addRow('Địa chỉ trực tiếp', self.address)
        self.import_button = QPushButton('Mở hồ sơ kết nối…')
        self.import_button.clicked.connect(self._import)
        form.addRow(self.import_button)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        form.addRow(self.preview)
        self.status = QLabel('Chọn kho, mở hồ sơ hoặc nhập địa chỉ máy chủ.')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        form.addRow(self.status)
        actions = QHBoxLayout()
        self.check_button = QPushButton('Kiểm tra kết nối')
        self.check_button.clicked.connect(self._check)
        self.apply_button = QPushButton('Dùng kho này')
        self.apply_button.setObjectName('primary')
        self.apply_button.clicked.connect(self.accept)
        cancel = QPushButton('Đóng')
        cancel.clicked.connect(self.reject)
        for button in (self.search_button, self.import_button, self.check_button, self.apply_button, cancel):
            button.setAutoDefault(False)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(self.check_button)
        actions.addWidget(self.apply_button)
        form.addRow(actions)
        self._buttons()

    def _buttons(self):
        free = self._future is None
        for control in (self.search_button, self.import_button, self.address, self.found):
            control.setEnabled(free)
        self.check_button.setEnabled(free and self.profile is not None)
        self.apply_button.setEnabled(free and self._confirmed is not None)

    def _select(self, profile, message='Kiểm tra các nguồn trước khi lưu.'):
        self.profile, self._confirmed = profile, None
        self.preview.setText(self._describe(profile) if profile else '')
        self.status.setText(message)
        self._buttons()

    @staticmethod
    def _describe(profile):
        return profile.name + '\n' + '\n'.join(f'{s.name} · {s.host}:{s.port}' for s in profile.servers)

    def _choose_address(self, text):
        try:
            endpoint = parse_endpoint(text)
        except ValueError as error:
            self._select(None, str(error) if text else 'Nhập IP:cổng hoặc chọn kho.')
        else:
            self.found.setCurrentIndex(-1)
            self._select(ConnectionProfile(f'{endpoint.host}:{endpoint.port}', (endpoint,)))

    def _choose_found(self, index):
        if index >= 0:
            self.address.blockSignals(True)
            self.address.clear()
            self.address.blockSignals(False)
            self._select(self.found.itemData(index))

    def _show_found(self, profiles):
        self.found.blockSignals(True)
        self.found.clear()
        for profile in profiles:
            endpoint = profile.servers[0]
            self.found.addItem(f'{profile.name} · {endpoint.host}:{endpoint.port}', profile)
        self.found.setCurrentIndex(-1)
        self.found.blockSignals(False)
        self.status.setText(f'Tìm thấy {len(profiles)} kho. Chọn kho để kiểm tra.' if profiles else
                            'Không tìm thấy kho. Thử nhập địa chỉ trực tiếp hoặc mở hồ sơ.')

    def _import(self):
        name, _ = QFileDialog.getOpenFileName(self, 'Mở hồ sơ tải tệp', filter='JSON (*.json)')
        if not name:
            return
        try:
            profile = load_profile(Path(name).read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as error:
            self._select(None, f'Không mở được hồ sơ: {error}')
        else:
            self.found.setCurrentIndex(-1)
            self.address.blockSignals(True)
            self.address.clear()
            self.address.blockSignals(False)
            self._select(profile)

    def _check(self):
        profile = self.profile
        if profile is None or self._future is not None:
            return
        self._confirmed = None
        self._run(lambda: probe_servers(profile.servers), self._show_probe, 'Đang kiểm tra giao thức tải…')

    def _show_probe(self, states):
        profile = self.profile
        self.preview.setText(profile.name + '\n' + '\n'.join(
            f'{s.name} · {s.host}:{s.port} — ' + ('Kết nối được' if ready else 'Không xác nhận được')
            for s, ready in zip(profile.servers, states)))
        count = sum(states)
        if count:
            self._confirmed = profile
            self.status.setText(f'{count}/{len(states)} máy trả lời. Chọn Dùng kho này để lưu.')
        else:
            self.status.setText('Không máy nào trả lời SDP. Kiểm tra server đã bật và địa chỉ/cổng đúng.')

    def _run(self, work, after, message):
        if self._future is not None:
            return
        self._confirmed = None
        self._after = after
        self._future = self._executor.submit(work)
        self.status.setText(message)
        self._buttons()
        self.timer.start()

    def _finish(self):
        if self._future is None or not self._future.done():
            return
        self.timer.stop()
        future, self._future = self._future, None
        try:
            self._after(future.result())
        except (OSError, ValueError) as error:
            self.status.setText(f'Không thể hoàn tất: {error}. Thử nhập địa chỉ hoặc mở hồ sơ.')
        self._buttons()

    def _dispose(self, _result):
        self.timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def accept(self):
        if self._confirmed is not None and self.parent().apply_connection_profile(self._confirmed):
            super().accept()
