"""Native controls and measured output for the loopback network lab."""

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from client import DownloadCancelled, DownloadController, DownloadEvent
from desktop.chunk_map import ChunkMap, ChunkTrace
from tools.simulator.lab import LabScenario, run_lab


_SCENARIOS = (
    ('failover', 'Ngắt S3 giữa chừng', 'Sau chunk đầu tiên từ S3, ngắt tuyến S3 để S1 và S2 nhận phần còn lại.'),
    ('slow', 'Làm chậm S2', 'Giới hạn tuyến S2 ở 300 kbit/s và quan sát các nguồn chia việc.'),
    ('loss', 'Mô phỏng mất phản hồi trên S2', 'Ngắt một kết nối TCP của S2 khi đang tải. Tuyến vẫn mở để thử lại.'),
    ('compare', 'So sánh 1 nguồn và 3 nguồn', 'Tải cùng tệp qua S1, rồi qua S1/S2/S3. Không làm chậm hoặc ngắt thêm tuyến nào.'),
)


class _LabWorker(QObject):
    started_run = Signal(int)
    fault = Signal(str)
    finished = Signal(object, object)

    def __init__(self, scenario: LabScenario, control: DownloadController):
        super().__init__()
        self.scenario = scenario
        self.control = control
        self.trace = ChunkTrace()

    def _start_run(self, count: int):
        self.trace.reset()
        self.started_run.emit(count)

    def _event(self, event: DownloadEvent):
        self.trace.event(event)
        if event.kind == 'lab_fault':
            self.fault.emit(event.server or '')

    @Slot()
    def run(self):
        try:
            results = run_lab(self.scenario, self.control, on_run=self._start_run, on_event=self._event)
            self.finished.emit(results, None)
        except Exception as error:
            self.finished.emit((), error)


def _plain(text: str, role: str = '') -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setObjectName(role)
    return label


class LabDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Phòng lab mạng — ShareDownload')
        self.setMinimumWidth(590)
        self.resize(680, 565)
        self._thread: QThread | None = None
        self._worker: _LabWorker | None = None
        self._close_pending = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(_plain('Phòng lab mạng', 'pageTitle'))
        layout.addWidget(_plain('Tệp mẫu 4 MiB · Chỉ dùng loopback và tệp tạm; không tác động kho LAN.', 'muted'))
        controls = QHBoxLayout()
        scenario_label = _plain('&Kịch bản')
        controls.addWidget(scenario_label)
        self.scenario = QComboBox()
        scenario_label.setBuddy(self.scenario)
        self.scenario.setAccessibleName('Kịch bản mạng')
        for value, name, _ in _SCENARIOS:
            self.scenario.addItem(name, value)
        controls.addWidget(self.scenario, 1)
        self.start_button = QPushButton('Chạy kịch bản')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self._start)
        controls.addWidget(self.start_button)
        self.stop_button = QPushButton('Dừng')
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop)
        controls.addWidget(self.stop_button)
        layout.addLayout(controls)
        self.description = _plain('', 'caption')
        self.scenario.currentIndexChanged.connect(self._describe)
        self._describe()
        layout.addWidget(self.description)
        self.status = _plain('Chọn kịch bản để bắt đầu.', 'state')
        layout.addWidget(self.status)
        self.map = ChunkMap()
        layout.addWidget(self.map)
        layout.addWidget(_plain('Kết quả đo', 'sectionTitle'))
        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName('Kết quả từng lượt chạy')
        self.table.setHorizontalHeaderLabels(('Số nguồn', 'Tổng thời gian', 'Chunk theo nguồn', 'Xếp lại'))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setMinimumHeight(105)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.integrity = _plain('SHA-256: —', 'caption')
        self.integrity.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.integrity)
        close = QPushButton('Đóng')
        close.clicked.connect(self.reject)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.timer = QTimer(self, interval=90)
        self.timer.timeout.connect(self.map.refresh)

    def _describe(self):
        self.description.setText(_SCENARIOS[self.scenario.currentIndex()][2])

    def _start(self):
        if self._thread is not None:
            return
        self._close_pending = False
        self.scenario.setEnabled(False)
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.status.setText('Đang chuẩn bị cụm demo…')
        self.integrity.setText('SHA-256: —')
        self.table.setRowCount(0)
        self._worker = worker = _LabWorker(self.scenario.currentData(), DownloadController())
        self.map.attach(worker.trace)
        self._thread = thread = QThread(self)
        worker.moveToThread(thread)
        worker.started_run.connect(self._run_started)
        worker.fault.connect(self._fault_applied)
        worker.finished.connect(self._show_results)
        worker.finished.connect(thread.quit)
        thread.started.connect(worker.run)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._thread_done)
        self.timer.start()
        thread.start()

    def _run_started(self, count: int):
        if self.stop_button.isEnabled():
            self.status.setText(f'Đang tải qua {count} nguồn…')
        self.map.refresh()

    def _fault_applied(self, source: str):
        if self.stop_button.isEnabled():
            self.status.setText(f'Đã ngắt tuyến {source}.' if source == 'S3'
                                else f'Đã làm mất phản hồi từ {source}.')

    def _show_results(self, results, error):
        self.map.refresh()
        if isinstance(error, DownloadCancelled):
            self.status.setText('Đã dừng phòng lab.')
            return
        if error is not None:
            self.status.setText(f'Không hoàn tất kịch bản: {error}')
            return
        self.status.setText('Đã hoàn tất. SHA-256 của mỗi lượt khớp với tệp mẫu.')
        self.table.setRowCount(len(results))
        for row, run in enumerate(results):
            chunks = '  ·  '.join(f'{name}: {count}' for name, count in sorted(run.download.per_server_chunks.items()))
            for column, value in enumerate((str(run.sources), f'{run.seconds:.2f} giây', chunks, str(run.requeues))):
                item = QTableWidgetItem(value)
                if column != 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)
        self.integrity.setText(f'SHA-256: {results[0].download.file_sha256}')

    def _stop(self):
        if self._worker is not None and self.stop_button.isEnabled():
            self._worker.control.cancel()
            self.stop_button.setEnabled(False)
            self.status.setText('Đang dừng và dọn cụm demo…')

    def reject(self):
        if self._thread is None:
            super().reject()
        else:
            self._close_pending = True
            self._stop()

    def _thread_done(self):
        self.timer.stop()
        self._thread.wait()
        self._thread.deleteLater()
        self._thread = self._worker = None
        self.stop_button.setEnabled(False)
        self.start_button.setEnabled(True)
        self.scenario.setEnabled(True)
        if self._close_pending:
            super().reject()
