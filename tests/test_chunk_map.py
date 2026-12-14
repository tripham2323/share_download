import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from client import DownloadEvent
from desktop.chunk_map import ChunkMap, ChunkTrace


def test_map_shows_checkpoint_and_real_handoff():
    app = QApplication.instance() or QApplication([])
    trace = ChunkTrace()
    widget = ChunkMap()
    widget.attach(trace)
    trace.event(DownloadEvent('metadata', total_chunks=4, verified_chunk_ids=(2,),
                              source_names=('S1', 'S2', 'S3')))
    trace.event(DownloadEvent('chunk_start', server='S3', chunk_id=0))
    trace.event(DownloadEvent('chunk_requeued', server='S3', chunk_id=0))
    widget.refresh()
    assert 'S3' in widget.grid.chunk_description(0)
    assert 'hàng đợi' in widget.grid.chunk_description(0)
    assert 'checkpoint' in widget.grid.chunk_description(2)
    assert 'Chờ tải' in widget.grid.chunk_description(1)

    trace.event(DownloadEvent('chunk_start', server='S1', chunk_id=0))
    trace.event(DownloadEvent('chunk', server='S1', chunk_id=0))
    widget.refresh()
    assert 'S3 → S1' in widget.note.text()
    assert 'Đã nhận từ S1' in widget.grid.chunk_description(0)
    assert 'sau khi đổi nguồn' in widget.grid.chunk_description(0)
    assert 'checkpoint' in widget.grid.chunk_description(2)


def test_next_page_shows_high_offset_and_new_transfer_clears_it():
    app = QApplication.instance() or QApplication([])
    trace = ChunkTrace()
    widget = ChunkMap()
    widget.attach(trace)
    trace.event(DownloadEvent('metadata', total_chunks=65, source_names=('S1',)))
    trace.event(DownloadEvent('chunk', server='S1', chunk_id=64))
    widget.refresh()
    widget.next_page.click()
    assert 'Đã nhận từ S1' in widget.grid.chunk_description(64)
    trace.event(DownloadEvent('metadata', total_chunks=1, source_names=('S2',)))
    widget.refresh()
    assert not widget.next_page.isEnabled()
    assert 'Chờ tải' in widget.grid.chunk_description(0)
