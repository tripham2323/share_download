"""Qt screens for browsing pinned releases and composing one on a server."""
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from client import DownloadError
from desktop.release_client import ReleaseOffer
from desktop.worker import TransferProgress
from file_store import MAX_FILE_SIZE
from release_manifest import MAX_PACKAGE_NAME, MAX_RELEASE_FILES, MAX_RELEASE_NOTES, MAX_VERSION_LABEL


def _label(text, parent=None):
    label = QLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setShowGrid(False)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    return table


def _fill(table, rows):
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(value))


class ReleaseTask(QObject):
    finished = Signal(object, object)
    item = Signal(int, int, str)
    progress = Signal(object)

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.tracker = TransferProgress(self.progress.emit)

    def begin_item(self, index, total, name) -> None:
        self.tracker.reset()
        self.item.emit(index, total, name)

    def snapshot(self):
        return self.tracker.snapshot()

    @Slot()
    def run(self):
        try:
            self.finished.emit(self.work(self), None)
        except (DownloadError, OSError, ValueError) as error:
            self.finished.emit(None, error)


class ReleasePanel(QWidget):
    reload = Signal()
    open_release = Signal(object)
    open_link = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.offers: list[ReleaseOffer] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        title = _label('Gói phát hành')
        title.setObjectName('sectionTitle')
        heading.addWidget(title, 1)
        self.link_button = QPushButton('Mở liên kết…')
        self.link_button.clicked.connect(self.open_link)
        heading.addWidget(self.link_button)
        self.refresh = QPushButton('Làm mới')
        self.refresh.clicked.connect(self.reload)
        heading.addWidget(self.refresh)
        layout.addLayout(heading)
        self.status = _label('Chưa đọc danh mục gói.')
        layout.addWidget(self.status)
        self.table = _table(('Gói', 'Phiên bản', 'Tệp', 'Dung lượng', 'Nguồn'))
        self.table.verticalHeader().setDefaultSectionSize(40)
        for column in (2, 3):
            self.table.horizontalHeaderItem(column).setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setAccessibleName('Danh sách gói phát hành')
        self.table.itemSelectionChanged.connect(self._update)
        self.table.itemDoubleClicked.connect(self._open)
        layout.addWidget(self.table, 1)
        self.details = QPushButton('Mở phiên bản…')
        self.details.setObjectName('primary')
        self.details.clicked.connect(self._open)
        layout.addWidget(self.details, alignment=Qt.AlignmentFlag.AlignRight)
        self._update()

    def set_offers(self, offers, issues):
        groups = sorted(offers, key=lambda offer: (offer.summary['published_at'], offer.summary['version_id']),
                        reverse=True)
        self.offers = sorted(groups, key=lambda offer: (offer.summary['package_name'].casefold(),
                                                        offer.summary['package_id']))
        latest = set()
        rows = []
        for offer in self.offers:
            item = offer.summary
            version = item['version'] + (' · Mới nhất' if item['package_id'] not in latest else '')
            latest.add(item['package_id'])
            rows.append((item['package_name'], version, str(item['file_count']),
                         f"{item['total_size']:,} B",
                         'Xung đột thông tin' if offer.conflict else f'{len(offer.sources)} nguồn báo có bản'))
        _fill(self.table, rows)
        if rows:
            self.table.selectRow(0)
        summary = f'{len(rows)} phiên bản.' if rows else 'Chưa tìm thấy gói phát hành.'
        self.status.setText(summary + (' ' + '; '.join(issues) if issues else ''))
        self._update()

    def set_available(self, available):
        self.refresh.setEnabled(available)
        self._update()

    def _update(self):
        row = self.table.currentRow()
        self.details.setEnabled(self.refresh.isEnabled() and 0 <= row < len(self.offers)
                                and not self.offers[row].conflict)

    def _open(self):
        if self.details.isEnabled():
            self.open_release.emit(self.offers[self.table.currentRow()])


class ReleaseDetail(QDialog):
    def __init__(self, parent, manifest, source_count, *, share=None):
        super().__init__(parent)
        self.manifest = manifest
        self.selected = ()
        self.queue_only = False
        self.reuse_requested = False
        self.setWindowTitle(f'{manifest.package_name} · {manifest.version}')
        self.resize(650, 470)
        body = QVBoxLayout(self)
        title = _label(f'{manifest.package_name} · {manifest.version}')
        title.setObjectName('pageTitle')
        body.addWidget(title)
        body.addWidget(_label(f'{len(manifest.files)} tệp · {manifest.total_size:,} B · '
                              f'{source_count} nguồn báo có bản khi làm mới'))
        if manifest.notes:
            notes = QTextEdit()
            notes.setReadOnly(True)
            notes.setPlainText(manifest.notes)
            notes.setMaximumHeight(96)
            body.addWidget(notes)
        self.table = _table(('Tệp', 'Dung lượng'))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAccessibleName('Chọn tệp trong phiên bản')
        _fill(self.table, [(item.name, f'{item.size:,} B') for item in manifest.files])
        body.addWidget(self.table, 1)
        self.reuse = QCheckBox('Dùng lại tệp từ thư mục của bản trước')
        self.defer = QCheckBox('Chỉ thêm vào hàng đợi')
        body.addWidget(self.reuse)
        body.addWidget(self.defer)
        buttons = QHBoxLayout()
        dismiss = QPushButton('Đóng')
        dismiss.clicked.connect(self.reject)
        buttons.addWidget(dismiss)
        if share is not None:
            share_button = QPushButton('Chia sẻ QR…')
            share_button.clicked.connect(share)
            buttons.addWidget(share_button)
        buttons.addStretch()
        selected = QPushButton('Tải tệp đã chọn…')
        selected.setEnabled(False)
        selected.clicked.connect(lambda: self._accept(False))
        self.table.itemSelectionChanged.connect(lambda: selected.setEnabled(bool(self.table.selectedItems())))
        buttons.addWidget(selected)
        all_files = QPushButton('Tải cả gói…')
        all_files.setObjectName('primary')
        all_files.clicked.connect(lambda: self._accept(True))
        buttons.addWidget(all_files)
        body.addLayout(buttons)

    def _accept(self, all_files):
        rows = {index.row() for index in self.table.selectionModel().selectedRows()}
        self.selected = self.manifest.files if all_files else tuple(self.manifest.files[n] for n in sorted(rows))
        if self.selected:
            self.reuse_requested = self.reuse.isChecked()
            self.queue_only = self.defer.isChecked()
            self.accept()


class ReleaseComposer(QDialog):
    def __init__(self, parent, can_sync):
        super().__init__(parent)
        self.setWindowTitle('Tạo gói phát hành')
        self.resize(660, 520)
        self.setAcceptDrops(True)
        self.paths: tuple[Path, ...] = ()
        layout = QVBoxLayout(self)
        fields = QFormLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_PACKAGE_NAME)
        self.version = QLineEdit()
        self.version.setMaxLength(MAX_VERSION_LABEL)
        self.version.setPlaceholderText('Ví dụ: v2')
        self.notes = QTextEdit()
        self.notes.setAcceptRichText(False)
        self.notes.setMaximumHeight(96)
        fields.addRow('Tên gói', self.name)
        fields.addRow('Phiên bản', self.version)
        fields.addRow('Ghi chú', self.notes)
        self.replicate = QCheckBox('Cả cụm (bỏ chọn: chỉ máy này)')
        self.replicate.setEnabled(can_sync)
        fields.addRow('Phạm vi', self.replicate)
        layout.addLayout(fields)
        files = QPushButton('Chọn các tệp…')
        files.clicked.connect(self._pick)
        layout.addWidget(files)
        self.table = _table(('Tệp sẽ công bố', 'Dung lượng'))
        self.table.setAcceptDrops(False)
        layout.addWidget(self.table, 1)
        self.status = _label('Chọn ít nhất một tệp, tối đa 4 GiB mỗi tệp.')
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton('Hủy')
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        publish = QPushButton('Công bố')
        publish.setObjectName('primary')
        publish.clicked.connect(self._confirm)
        actions.addWidget(publish)
        layout.addLayout(actions)

    def _pick(self):
        names, _ = QFileDialog.getOpenFileNames(self, 'Chọn tệp cho gói')
        if names:
            self.paths = tuple(Path(name) for name in names)
            self._validate()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = tuple(Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile())
        if paths:
            self.paths = tuple(dict.fromkeys((*self.paths, *paths)))
            self._validate()
            event.acceptProposedAction()

    def _validate(self):
        try:
            if any(not path.is_file() for path in self.paths):
                self.status.setText('Chỉ chọn tệp, không chọn thư mục.')
                return False
            sizes = [path.stat().st_size for path in self.paths]
        except OSError as error:
            self.status.setText(f'Không đọc được tệp: {error}')
            return False
        _fill(self.table, [(path.name, f'{size:,} B') for path, size in zip(self.paths, sizes)])
        if not 1 <= len(self.paths) <= MAX_RELEASE_FILES or any(size > MAX_FILE_SIZE for size in sizes):
            self.status.setText(f'Chọn từ 1 đến {MAX_RELEASE_FILES} tệp, tối đa 4 GiB mỗi tệp.')
            return False
        if len({path.name.casefold() for path in self.paths}) != len(self.paths):
            self.status.setText('Tên tệp trong cùng gói không được trùng, kể cả khác chữ hoa/thường.')
            return False
        self.status.setText(f'{len(sizes)} tệp · {sum(sizes):,} B')
        return True

    def _confirm(self):
        if not self._validate():
            return
        if not self.name.text().strip() or not self.version.text().strip():
            self.status.setText('Nhập tên gói và số phiên bản.')
        elif len(self.notes.toPlainText()) > MAX_RELEASE_NOTES:
            self.status.setText(f'Ghi chú không được dài quá {MAX_RELEASE_NOTES} ký tự.')
        else:
            self.accept()
