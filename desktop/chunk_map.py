"""Bounded Qt rendering of the current transfer's chunk events."""

from dataclasses import dataclass
from html import escape
from threading import Lock

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolTip, QVBoxLayout, QWidget

from client import DownloadEvent
from desktop.theme import BORDER, DATA, MUTED, NEGATIVE, POSITIVE, RAISED

_COLUMNS = 16
_ROWS = 4
_PAGE = _COLUMNS * _ROWS
_SOURCE_COLORS = (DATA, POSITIVE, '#916018')
Cell = tuple[str, str | None]
_PENDING: Cell = ('pending', None)


@dataclass(frozen=True)
class Page:
    generation: int
    total: int | None
    start: int
    cells: tuple[Cell, ...]
    sources: tuple[str, ...]
    retries: int
    handoff: tuple[int, str, str] | None


class ChunkTrace:
    def __init__(self):
        self._lock = Lock()
        self._revision = 0
        self._generation = 0
        self._clear()

    def _clear(self):
        self._generation += 1
        self._revision += 1
        self._total: int | None = None
        self._cells: dict[int, Cell] = {}
        self._sources: tuple[str, ...] = ()
        self._waiting: dict[int, str] = {}
        self._retries = 0
        self._handoff: tuple[int, str, str] | None = None

    def reset(self):
        with self._lock:
            self._clear()

    def event(self, event: DownloadEvent):
        kind, chunk, source = event.kind, event.chunk_id, event.server
        if kind == 'metadata':
            with self._lock:
                self._clear()
                self._total = event.total_chunks
                self._sources = event.source_names
                self._cells = dict.fromkeys(event.verified_chunk_ids, ('verified', None))
        elif kind in ('chunk_start', 'chunk_requeued', 'chunk') and chunk is not None and source:
            with self._lock:
                if kind == 'chunk_start':
                    self._cells[chunk] = ('active', source)
                elif kind == 'chunk_requeued':
                    self._cells[chunk] = ('retry', source)
                    self._waiting[chunk] = source
                    self._retries += 1
                else:
                    previous = self._waiting.pop(chunk, None)
                    if previous is not None and previous != source:
                        self._cells[chunk] = ('rerouted', source)
                        self._handoff = chunk, previous, source
                    else:
                        self._cells[chunk] = ('done', source)
                self._revision += 1

    def page(self, start: int, previous: tuple[int, int] | None):
        with self._lock:
            revision = self._revision, start
            if revision == previous:
                return None
            end = min(start + _PAGE, self._total or 0)
            return revision, Page(self._generation, self._total, start,
                                  tuple(self._cells.get(i, _PENDING) for i in range(start, end)),
                                  self._sources, self._retries, self._handoff)


class _Grid(QWidget):
    def __init__(self):
        super().__init__()
        self.data: Page | None = None
        self.colors: dict[str, str] = {}
        self.setAccessibleName('Bản đồ chunk theo vị trí trong tệp')
        self.setMinimumHeight(60)

    def set_page(self, page: Page | None, colors: dict[str, str]):
        self.data = page
        self.colors = colors
        self.update()

    def _cell_rect(self, index: int) -> QRect:
        width = self.width() / _COLUMNS
        row, col = divmod(index, _COLUMNS)
        x = int(col * width)
        return QRect(x, row * 15, max(1, int((col + 1) * width) - x - 3), 12)

    def paintEvent(self, event):
        if self.data is None:
            return
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        for index, (state, source) in enumerate(self.data.cells):
            rect = self._cell_rect(index)
            color = self.colors.get(source, DATA)
            if state in ('done', 'rerouted'):
                painter.fillRect(rect, QColor(color))
                if state == 'rerouted':
                    painter.fillRect(QRect(rect.right() - 5, rect.top(), 6, 5), QColor(NEGATIVE))
            elif state in ('active', 'retry', 'verified'):
                frame = {'retry': NEGATIVE, 'verified': MUTED}.get(state, color)
                painter.fillRect(rect, QColor(frame))
                painter.fillRect(rect.adjusted(2, 2, -2, -2), QColor(RAISED))
            else:
                painter.fillRect(rect, QColor(BORDER))

    def chunk_description(self, chunk: int) -> str:
        if self.data is None or not 0 <= chunk - self.data.start < len(self.data.cells):
            return ''
        state, source = self.data.cells[chunk - self.data.start]
        return f'Chunk {chunk + 1:,} · ' + {
            'pending': 'Chờ tải', 'verified': 'Đã xác minh từ checkpoint',
            'active': f'Đang nhận từ {source}', 'retry': f'{source} trả về hàng đợi',
            'done': f'Đã nhận từ {source}',
            'rerouted': f'Đã nhận từ {source} sau khi đổi nguồn',
        }[state]

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self.data is not None:
            for index in range(len(self.data.cells)):
                if self._cell_rect(index).contains(event.pos()):
                    QToolTip.showText(event.globalPos(), self.chunk_description(self.data.start + index), self)
                    return True
            QToolTip.hideText()
            return True
        return super().event(event)


class ChunkMap(QWidget):
    def __init__(self):
        super().__init__()
        self._trace: ChunkTrace | None = None
        self._revision = None
        self._generation = None
        self._start = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        heading = QHBoxLayout()
        title = QLabel('Bản đồ tải trực tiếp')
        title.setObjectName('sectionTitle')
        heading.addWidget(title, 1)
        self.range_label = QLabel()
        self.range_label.setObjectName('caption')
        heading.addWidget(self.range_label)
        self.previous_page = QPushButton('Trước')
        self.previous_page.setAccessibleName('Trang chunk trước')
        self.previous_page.clicked.connect(lambda: self._move(-_PAGE))
        heading.addWidget(self.previous_page)
        self.next_page = QPushButton('Sau')
        self.next_page.setAccessibleName('Trang chunk sau')
        self.next_page.clicked.connect(lambda: self._move(_PAGE))
        heading.addWidget(self.next_page)
        layout.addLayout(heading)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        self.legend.setObjectName('caption')
        layout.addWidget(self.legend)
        self.grid = _Grid()
        layout.addWidget(self.grid)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setObjectName('caption')
        layout.addWidget(self.note)
        self.attach(None)

    def attach(self, trace: ChunkTrace | None):
        self._trace = trace
        self._revision = self._generation = None
        self._start = 0
        self._render(None)
        self.refresh()

    def _move(self, amount: int):
        self._start += amount
        self.refresh()

    def refresh(self):
        if self._trace is None:
            return
        snapshot = self._trace.page(self._start, self._revision)
        if snapshot is None:
            return
        self._revision, page = snapshot
        if page.generation != self._generation:
            self._generation = page.generation
            if self._start:
                self._start = 0
                self._revision, page = self._trace.page(0, None)
        self._render(page)

    def _render(self, page: Page | None):
        total = page.total if page is not None else None
        limit = min(self._start + _PAGE, total or 0)
        self.previous_page.setEnabled(bool(self._start and total))
        self.next_page.setEnabled(total is not None and limit < total)
        self.range_label.setText(f'{self._start + 1:,}–{limit:,} / {total:,} chunk' if total else '')
        colors = {name: _SOURCE_COLORS[i % len(_SOURCE_COLORS)]
                  for i, name in enumerate(page.sources if page else ())}
        self.grid.set_page(page, colors)
        self.grid.setVisible(bool(total))
        self.legend.setVisible(bool(total))
        if total:
            sources = ' &nbsp; '.join(f'<span style="color:{color}">■</span> {escape(name)}'
                                       for name, color in colors.items())
            self.legend.setText(f'{sources} &nbsp; · &nbsp; Viền nguồn: đang tải &nbsp; · &nbsp; '
                                'Viền đỏ: xếp lại &nbsp; · &nbsp; Góc đỏ: đã đổi nguồn &nbsp; · &nbsp; '
                                'Viền xám: checkpoint')
        if total is None:
            text = 'Bản đồ xuất hiện sau khi đối chiếu thông tin tệp.'
        elif total == 0:
            text = 'Tệp rỗng, không có chunk để tải.'
        elif page.handoff is not None:
            chunk, before, after = page.handoff
            text = f'{page.retries:,} lượt xếp lại · Gần nhất: chunk {chunk + 1:,}, {before} → {after}'
        else:
            text = f'{page.retries:,} lượt xếp lại'
        self.note.setText(text)
