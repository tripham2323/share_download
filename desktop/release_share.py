"""Copy or scan a public link to one immutable release; opening is always explicit."""
from collections.abc import Iterable
from dataclasses import dataclass
from ipaddress import ip_address
import re

import qrcode
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from client import DownloadController, ServerEndpoint
from desktop.release_client import ReleasesUnsupported, _connect, _request, _validate_summary
from protocol import ProtocolError
from release_manifest import ReleaseManifest

MAX_SHARE_LINK_LENGTH = 1024
MAX_SHARE_SOURCES = 3
_PREFIX = 'sharedownload://release/v1/'
_PIN = re.compile(re.escape(_PREFIX) + r'([0-9a-f]{64})/([0-9a-f]{64})')
_SOURCE = re.compile(r'source=(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+):([0-9]{1,5})')
_DNS_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
_LEGACY_IP = re.compile(r'(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*')
_INVALID_LINK = 'Liên kết chia sẻ phiên bản không hợp lệ.'


@dataclass(frozen=True, slots=True)
class SharedRelease:
    version_id: str  # The version ID already commits to its repository and package.
    manifest_sha256: str
    sources: tuple[ServerEndpoint, ...]


def _canonical_host(host: str) -> str:
    if not (0 < len(host) <= 254 and host.isascii()) or '%' in host:
        raise ValueError(_INVALID_LINK)
    try:
        return str(ip_address(host))
    except ValueError:
        dns = host.lower()
        name = dns.removesuffix('.')
        if (len(name) > 253 or _LEGACY_IP.fullmatch(name)
                or not all(_DNS_LABEL.fullmatch(label) for label in name.split('.'))):
            raise ValueError(_INVALID_LINK) from None
        return dns


def build_shared_release_link(manifest: ReleaseManifest, sources: Iterable[ServerEndpoint]) -> str:
    """Publish at most three unique addresses, never local source labels or credentials."""
    addresses = {}
    for source in sources:
        if type(source.port) is not int or not 1 <= source.port <= 65535:
            continue
        try:
            host = _canonical_host(source.host)
        except ValueError:
            continue
        address = f'[{host}]' if ':' in host else host
        addresses[f'source={address}:{source.port}'] = None
        if len(addresses) == MAX_SHARE_SOURCES:
            break
    if not addresses:
        raise ValueError('Không có địa chỉ nguồn hợp lệ để chia sẻ phiên bản.')
    digest = manifest.summary()['manifest_sha256']
    return f'{_PREFIX}{manifest.version_id}/{digest}?' + '&'.join(addresses)


def parse_shared_release(text: str) -> SharedRelease:
    """Validate pasted text without DNS, sockets, or access to local configuration."""
    if not isinstance(text, str) or len(text) > MAX_SHARE_LINK_LENGTH:
        raise ValueError(_INVALID_LINK)
    path, _, query = text.strip().partition('?')
    pin = _PIN.fullmatch(path)
    fields = query.split('&', MAX_SHARE_SOURCES)
    if pin is None or len(fields) > MAX_SHARE_SOURCES:
        raise ValueError(_INVALID_LINK)
    sources = []
    seen = set()
    for field in fields:
        match = _SOURCE.fullmatch(field)
        if match is None:
            raise ValueError(_INVALID_LINK)
        raw_host, raw_port = match.groups()
        host = _canonical_host(raw_host[1:-1] if raw_host.startswith('[') else raw_host)
        port = int(raw_port)
        if (not 1 <= port <= 65535 or (host, port) in seen
                or raw_host.startswith('[') != (':' in host)):
            raise ValueError(_INVALID_LINK)
        seen.add((host, port))
        sources.append(ServerEndpoint(f'{raw_host}:{port}', host, port))
    return SharedRelease(*pin.groups(), tuple(sources))


def _read_shared_manifest(sock, shared: SharedRelease) -> ReleaseManifest:
    # Look up the immutable ID directly: unrelated catalogue pages never participate.
    summary = None
    files = []
    while True:
        page = _request(sock, 'GET_RELEASE_MANIFEST', version_id=shared.version_id, after=len(files))
        entries = page.get('files')
        if page['type'] != 'RELEASE_MANIFEST' or page.get('status') != 'OK' or not isinstance(entries, list):
            raise ProtocolError('Danh sách tệp của phiên bản không hợp lệ.')
        if summary is None:
            summary = _validate_summary(page.get('release'))
            if (summary['version_id'] != shared.version_id
                    or summary['manifest_sha256'] != shared.manifest_sha256):
                raise ProtocolError('Phiên bản không khớp với liên kết chia sẻ.')
        if (page.get('release') != summary or not entries
                or len(files) + len(entries) > summary['file_count']):
            raise ProtocolError('Danh sách tệp của phiên bản không hợp lệ.')
        files.extend(entries)
        after = page.get('next_after')
        if after is None:
            break
        if type(after) is not int or after != len(files) or after >= summary['file_count']:
            raise ProtocolError('Con trỏ danh sách tệp không hợp lệ.')
    raw = {key: value for key, value in summary.items() if key not in {'file_count', 'total_size', 'manifest_sha256'}}
    manifest = ReleaseManifest.from_dict({**raw, 'files': files})
    if manifest.summary() != summary:
        raise ProtocolError('Manifest không khớp với liên kết chia sẻ.')
    return manifest


def open_shared_release(text: str, connect_timeout: float, read_timeout: float,
                        controller: DownloadController) -> tuple[ReleaseManifest, tuple[ServerEndpoint, ...]]:
    """Resolve the pinned manifest from the link and return only matching sources."""
    shared = parse_shared_release(text)
    manifest = None
    sources = []
    for source in shared.sources:
        try:
            with _connect(source, connect_timeout, read_timeout, controller) as sock:
                candidate = _read_shared_manifest(sock, shared)
        except (OSError, ValueError, ProtocolError, ReleasesUnsupported):
            continue
        if manifest is None:
            manifest = candidate
        sources.append(source)
    controller.check()
    if manifest is None:
        raise ValueError('Không tìm thấy phiên bản khớp liên kết trên các nguồn đã chia sẻ.')
    return manifest, tuple(sources)


def _qr_image(text: str) -> QImage:
    qr = qrcode.QRCode()
    qr.add_data(text)
    qr.make(fit=True)
    matrix = qr.get_matrix()  # Includes the four-module quiet zone.
    scale = max(3, 352 // len(matrix))
    side = len(matrix) * scale
    image = QImage(side, side, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    for y, row in enumerate(matrix):
        for x, black in enumerate(row):
            if black:
                painter.fillRect(x * scale, y * scale, scale, scale, Qt.GlobalColor.black)
    painter.end()
    return image


class ReleaseShareDialog(QDialog):
    def __init__(self, parent: QWidget | None, manifest: ReleaseManifest,
                 sources: Iterable[ServerEndpoint]):
        super().__init__(parent)
        self._link = build_shared_release_link(manifest, sources)
        self._image = _qr_image(self._link)
        self.setWindowTitle('Chia sẻ phiên bản')
        layout = QVBoxLayout(self)
        title = QLabel(f'{manifest.package_name} · {manifest.version}')
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setObjectName('pageTitle')
        layout.addWidget(title)
        preview = QLabel()
        preview.setAccessibleName('Mã QR của liên kết phiên bản')
        preview.setPixmap(QPixmap.fromImage(self._image))
        layout.addWidget(preview, alignment=Qt.AlignmentFlag.AlignHCenter)
        help_text = QLabel('Quét mã QR hoặc sao chép liên kết rồi dán vào ứng dụng ShareDownload.')
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        link = QLineEdit(self._link)
        link.setReadOnly(True)
        link.setCursorPosition(0)
        link.setAccessibleName('Liên kết phiên bản')
        layout.addWidget(link)
        actions = QHBoxLayout()
        close = QPushButton('Đóng')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        actions.addStretch()
        save = QPushButton('Lưu mã QR…')
        save.clicked.connect(self._save_qr)
        actions.addWidget(save)
        copy_link = QPushButton('Sao chép liên kết')
        copy_link.setObjectName('primary')
        copy_link.clicked.connect(self._copy_link)
        actions.addWidget(copy_link)
        layout.addLayout(actions)

    def _copy_link(self) -> None:
        QApplication.clipboard().setText(self._link)

    def _save_qr(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, 'Lưu mã QR', 'release-qr.png', 'PNG (*.png)')
        if path and not path.lower().endswith('.png'):
            path += '.png'
        if path and not self._image.save(path, 'PNG'):
            QMessageBox.warning(self, 'Lưu mã QR', 'Không thể lưu ảnh PNG tại vị trí đã chọn.')
