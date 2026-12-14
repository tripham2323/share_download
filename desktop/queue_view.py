"""Queue controls and durable transfer history."""

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)


_STATES = {'waiting': 'Đang chờ', 'running': 'Đang tải', 'paused': 'Đã dừng',
           'failed': 'Thất bại', 'done': 'Hoàn tất'}


class QueueView(QWidget):
    start = Signal()
    stop = Signal()
    retry = Signal(int)
    remove = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = ([], [])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        heading = QHBoxLayout()
        title = QLabel('Phiên tải')
        title.setObjectName('pageTitle')
        heading.addWidget(title, 1)
        self.start_button = QPushButton('Chạy hàng đợi')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start)
        heading.addWidget(self.start_button)
        self.stop_button = QPushButton('Dừng tác vụ đang tải')
        self.stop_button.clicked.connect(self.stop)
        heading.addWidget(self.stop_button)
        layout.addLayout(heading)
        self.tabs = QTabWidget()
        self.tables = []
        for title in ('Hàng đợi', 'Lịch sử'):
            table = QTableWidget(0, 3)
            table.setAccessibleName(title)
            table.setHorizontalHeaderLabels(('Tệp hoặc phiên bản', 'Trạng thái', 'Cập nhật'))
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            table.verticalHeader().hide()
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setShowGrid(False)
            self.tables.append(table)
            self.tabs.addTab(table, title)
        layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._selection)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.details)
        actions = QHBoxLayout()
        self.retry_button = QPushButton('Tiếp tục / thử lại')
        self.retry_button.clicked.connect(lambda: self.retry.emit(self._selected().id))
        self.remove_button = QPushButton('Bỏ khỏi danh sách')
        self.remove_button.clicked.connect(lambda: self.remove.emit(self._selected().id))
        self.open_button = QPushButton('Mở tệp')
        self.open_button.clicked.connect(lambda: self._open(False))
        self.folder_button = QPushButton('Mở thư mục')
        self.folder_button.clicked.connect(lambda: self._open(True))
        for button in (self.retry_button, self.remove_button, self.open_button, self.folder_button):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        for table in self.tables:
            table.currentCellChanged.connect(self._selection)
        self.show_jobs([], auto=False, active=False)

    def show_jobs(self, jobs, *, auto: bool, active: bool):
        previous = self._selected()
        self._rows = ([job for job in jobs if job.state != 'done'],
                      [job for job in reversed(jobs) if job.state in ('done', 'failed')])
        for table, rows in zip(self.tables, self._rows):
            table.blockSignals(True)
            table.setRowCount(len(rows))
            for row, job in enumerate(rows):
                for col, value in enumerate((job.name, _STATES[job.state], job.updated[:16].replace('T', ' '))):
                    table.setItem(row, col, QTableWidgetItem(value))
                if previous is not None and job.id == previous.id:
                    table.selectRow(row)
            table.blockSignals(False)
        self.start_button.setEnabled(not auto and any(job.state == 'waiting' for job in jobs))
        self.stop_button.setEnabled(active)
        self._selection()

    def _selected(self):
        index = self.tabs.currentIndex()
        row = self.tables[index].currentRow()
        rows = self._rows[index]
        return rows[row] if 0 <= row < len(rows) else None

    def _selection(self):
        job = self._selected()
        self.retry_button.setEnabled(job is not None and job.state in ('paused', 'failed'))
        self.remove_button.setEnabled(job is not None and job.state != 'running')
        if job is None:
            self.details.setText('Chọn một tác vụ để xem đích, lý do lỗi hoặc SHA-256.' if self._rows[self.tabs.currentIndex()]
                                 else 'Danh sách trống. Thêm tệp hoặc gói từ Kho tệp.')
            self.open_button.setEnabled(False)
            self.folder_button.setEnabled(False)
            return
        text = str(job.destination)
        if job.digest:
            kind = 'SHA-256 manifest' if job.manifest else 'SHA-256 tệp'
            text += f'\n{kind}: {job.digest}'
        if job.error:
            text += f'\n{job.error}'
        self.details.setText(text)
        self.open_button.setEnabled(job.state == 'done' and job.manifest is None and job.destination.is_file())
        folder = job.destination if job.manifest else job.destination.parent
        self.folder_button.setEnabled(folder.is_dir())

    def _open(self, folder: bool):
        job = self._selected()
        target = job.destination.parent if folder and not job.manifest else job.destination
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
            self.details.setText(f'Không mở được: {target}')
