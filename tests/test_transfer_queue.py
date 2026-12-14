from hashlib import sha256
import os
 
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
 
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import QEventLoop, Qt, QTimer
 
from checkpoint import CheckpointIdentity, CheckpointStore
from client import ClientConfig, FileMetadata, ServerEndpoint
from desktop.window import MainWindow
from file_store import FileStore
from file_utils import build_chunks
from server import FileServer
from desktop.transfer_queue import TransferQueue


def config(root, filename):
    return ClientConfig((ServerEndpoint('S1', '127.0.0.1', 5001),), filename, root / filename)


def test_order_and_interrupted_job_survive_restart(tmp_path):
    path = tmp_path / 'queue.sqlite3'
    first = TransferQueue(path)
    items = [first.add(config(tmp_path, name)) for name in ('a', 'b', 'c')]
    assert first.claim().id == items[0].id
    assert first.claim() is None
    first.close()

    resumed = TransferQueue(path)
    assert [(item.config.filename, item.state) for item in resumed.items()] == [
        ('a', 'paused'), ('b', 'waiting'), ('c', 'waiting'),
    ]
    resumed.retry(items[0].id)
    assert resumed.claim().config == config(tmp_path, 'a')
    resumed.close()


def test_history_retains_verified_hash_and_retryable_failure(tmp_path):
    path = tmp_path / 'queue.sqlite3'
    queue = TransferQueue(path)
    first = queue.add(config(tmp_path, 'report'))
    second = queue.add(config(tmp_path, 'bad'))
    digest = sha256(b'report').hexdigest()
    assert queue.claim().id == first.id
    queue.finish(first.id, 'done', digest=digest)
    assert queue.claim().id == second.id
    queue.finish(second.id, 'failed', error='Mất kết nối')
    queue.close()
    queue = TransferQueue(path)
    good, bad = queue.items()
    assert (good.destination, good.digest, good.state) == (tmp_path / 'report', digest, 'done')
    assert (bad.error, bad.state) == ('Mất kết nối', 'failed')
    queue.retry(bad.id)
    assert queue.claim().id == bad.id
    queue.close()
 
 
def test_desktop_recovers_mixed_queue_with_checkpoint_and_exact_release(tmp_path):
    app = QApplication.instance() or QApplication([])
    store = FileStore(tmp_path / 'store')
    payload = b'abcdefgh'
    source = tmp_path / 'config.dat'
    source.write_bytes(payload)
    with source.open('rb') as stream:
        store.put(source.name, stream)
    package_file = tmp_path / 'pack.bin'
    package_file.write_bytes(b'version one')
    pinned = store.publish_release('Sample', 'v1', '', (package_file,))
    package_file.write_bytes(b'version two')
    store.publish_release('Sample', 'v2', '', (package_file,))
    server = FileServer(store, '127.0.0.1', 0)
    server.start()
    db_path = tmp_path / 'queue.sqlite3'
    first = tmp_path / 'saved.dat'
    part = first.with_suffix('.dat.part')
    part.write_bytes(payload[:4] + bytes(4))
    digest = sha256(payload).hexdigest()
    state = CheckpointStore(part, CheckpointIdentity(source.name, len(payload), digest, 4))
    state.record(build_chunks(len(payload), 4)[0], sha256(payload[:4]).hexdigest())
    with part.open('r+b') as stream:
        state.flush(stream)
    servers = (ServerEndpoint('S1', *server.address),)
    base = tmp_path / 'packages'
    second = tmp_path / 'second.dat'
    with_store = TransferQueue(db_path)
    one = with_store.add(ClientConfig(servers, source.name, first, chunk_size=4), legacy_partial=True)
    with_store.add(ClientConfig(servers, pinned.files[0].transfer_name, base, chunk_size=4),
                   manifest=pinned, selected=(pinned.files[0].transfer_name,))
    with_store.add(ClientConfig(servers, source.name, second, chunk_size=4))
    assert with_store.claim().id == one.id
    with_store.pin_file(one.id, FileMetadata(source.name, len(payload), digest))
    with_store.close()
 
    window = MainWindow(db_path)
    inspected = []
    log = []
    original_file = window._launch_file
    original_release = window._launch_release_job
 
    def launch_file(job):
        log.append(job.destination)
        original_file(job)
        window._worker.status.connect(inspected.append)
 
    def launch_release(job):
        log.append(job.destination)
        original_release(job)
 
    window._launch_file = launch_file
    window._launch_release_job = launch_release
    window.show()
    window.nav_buttons[3].click()
    table = window.queue_view.tables[0]
    package_destination = base / pinned.package_id / pinned.version_id
    assert [table.item(row, 1).text() for row in range(3)] == ['Đã dừng', 'Đang chờ', 'Đang chờ']
    assert not first.exists()
    table.selectRow(0)
    QTest.mouseClick(window.queue_view.retry_button, Qt.MouseButton.LeftButton)
    loop = QEventLoop()
    poll = QTimer(interval=10)
    poll.timeout.connect(lambda: loop.quit() if not window._running else None)
    deadline = QTimer(singleShot=True, interval=5000)
    deadline.timeout.connect(loop.quit)
    try:
        poll.start()
        deadline.start()
        loop.exec()
        assert not window._running, window.progress_text.text()
        assert log == [first, package_destination, second]
        assert inspected[0].verified_bytes == 4
        assert first.read_bytes() == second.read_bytes() == payload
        assert (package_destination / 'pack.bin').read_bytes() == b'version one'
        window.nav_buttons[3].click()
        window.queue_view.tabs.setCurrentIndex(1)
        history = window.queue_view.tables[1]
        assert history.rowCount() == 3
        history.selectRow(2)
        assert digest in window.queue_view.details.text()
        assert window.queue_view.open_button.isEnabled()
    finally:
        poll.stop()
        deadline.stop()
        if window._running:
            window._close_after_work = True
            window.close()
            poll.start()
            deadline.start()
            loop.exec()
            poll.stop()
            deadline.stop()
        else:
            window.close()
        if not window._running:
            window._queue.close()
        server.shutdown()
 
 
def test_reset_intent_survives_an_early_failure(tmp_path):
    queue = TransferQueue()
    item = queue.add(config(tmp_path, 'bad'), legacy_partial=True, reset_partial=True)
    assert queue.claim().reset_partial
    queue.finish(item.id, 'failed', error='Mất kết nối')
    queue.retry(item.id)
    assert queue.claim().reset_partial
    queue.pin_file(item.id, FileMetadata('bad', 1, sha256(b'?').hexdigest()))
    queue.finish(item.id, 'paused')
    queue.retry(item.id)
    assert not queue.claim().reset_partial
    queue.close()
 
 
def test_queued_transfer_does_not_truncate_another_download_or_redownload_published_file(tmp_path):
    from desktop.worker import DownloadWorker
    from client import DownloadController
    app = QApplication.instance() or QApplication([])
    source = tmp_path / 'config.dat'
    source.write_bytes(b'new')
    destination = tmp_path / 'report'
    other = destination.with_suffix('.part')
    other.write_bytes(b'prior verified output')
    server = FileServer(source, '127.0.0.1', 0)
    server.start()
    outputs, errors = [], []
    config = ClientConfig((ServerEndpoint('S1', *server.address),), source.name, destination)
    window = MainWindow()
    try:
        window._add_job(config, auto=False)
        job = window._queue.claim()
        window._active_job = job
        window._launch_file(job)
        worker = window._worker
        worker.finished.connect(outputs.append)
        worker.failed.connect(errors.append)
        loop = QEventLoop()
        window._thread.finished.connect(loop.quit)
        QTimer.singleShot(4000, loop.quit)
        loop.exec()
        assert not errors and outputs
        assert other.read_bytes() == b'prior verified output'
    finally:
        server.shutdown()
        window.close()
 
    recovered = []
    worker = DownloadWorker(config, DownloadController(),
                            expected=FileMetadata(source.name, 3, sha256(b'new').hexdigest()))
    worker.finished.connect(recovered.append)
    worker.run()
    assert recovered[0].file_sha256 == sha256(b'new').hexdigest()
 
 
def test_stop_confirmation_does_not_cancel_successor(monkeypatch):
    from client import DownloadController
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    original, successor = DownloadController(), DownloadController()
    window._controller = original
    window._running = True
 
    def accept_after_job_changes(*args, **kwargs):
        window._controller = successor
        return True
 
    monkeypatch.setattr(window, '_confirm_box', accept_after_job_changes)
    window._cancel_download()
    assert not successor.cancelled.is_set()
    window.close()
