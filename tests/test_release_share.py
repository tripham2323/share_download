from contextlib import ExitStack
import os
import socket

import pytest

from client import DownloadCancelled, DownloadController, ServerEndpoint
from file_store import FileStore
from server import FileServer


@pytest.mark.parametrize('suffix', (
    '', '?source=host', '?source=user:pass@host:3333', '?source=user%40host:3333',
    '?source=bad..host:3333', '?source=bad_host:3333', '?source=[bad::ipv6]:3333',
    '?source=127.1:3333', '?source=host:65536', '?source=host:0',
    '?source=host:3333&token=secret', '?source=host:3333#fragment',
    '?source=host:3333&source=another\nhost:3333',
    '?source=A:1&source=B:2&source=C:3&source=D:4', '?source=' + 'x' * 1024,
))
def test_open_rejects_malformed_or_credentialed_links_before_connecting(suffix, monkeypatch):
    from desktop.release_share import open_shared_release

    def unexpected_connection(*args, **kwargs):
        pytest.fail('A malformed link must not contact a source')

    monkeypatch.setattr(socket, 'create_connection', unexpected_connection)
    link = 'sharedownload://release/v1/' + 'a' * 64 + '/' + 'b' * 64 + suffix
    with pytest.raises(ValueError):
        open_shared_release(link, 1, 1, DownloadController())


def test_parsing_is_offline_and_supports_ipv6(monkeypatch):
    from desktop.release_share import parse_shared_release

    def unexpected_connection(*args, **kwargs):
        pytest.fail('Parsing must not contact a source')

    monkeypatch.setattr(socket, 'create_connection', unexpected_connection)
    link = 'sharedownload://release/v1/' + 'a' * 64 + '/' + 'b' * 64
    parsed = parse_shared_release(f' {link}?source=[2001:db8::1]:3333&source=Repo.test:4444\n')
    assert [(source.host, source.port) for source in parsed.sources] == [('2001:db8::1', 3333), ('repo.test', 4444)]
    for invalid in (link.replace('sharedownload:', 'https:'), link.replace('release/', 'user@release/'),
                    link.replace('a' * 64, 'g' * 64), link.replace('/v1/', '/v2/')):
        with pytest.raises(ValueError):
            parse_shared_release(f'{invalid}?source=localhost:3333')


def test_open_pins_exact_older_release_and_filters_live_sources(tmp_path):
    from desktop.release_share import build_shared_release_link, open_shared_release

    inputs = []
    for n in range(65):  # The exact manifest spans more than one page.
        path = tmp_path / f'{n:02}.txt'
        path.write_bytes(b'old')
        inputs.append(path)
    primary = FileStore(tmp_path / 'primary')
    old = primary.publish_release('Bài TCP', 'v1', 'original', inputs)
    mirror = FileStore(tmp_path / 'mirror')
    for item in old.files:
        with (tmp_path / item.name).open('rb') as stream:
            mirror.stage_release_file(stream, item.size, item.sha256)
    mirror.install_release(old)
    inputs[0].write_bytes(b'new')
    primary.publish_release('Bài TCP', 'v2', 'newer', inputs)
    wrong = FileStore(tmp_path / 'wrong')
    wrong.publish_release('Bài TCP', 'v1', 'original', inputs, repository_id=old.repository_id)

    with ExitStack() as stack:
        endpoints = []
        for store in (wrong, primary, mirror):
            server = FileServer(store, '127.0.0.1', 0)
            server.start()
            stack.callback(server.shutdown)
            endpoints.append(ServerEndpoint('Local source', *server.address))
        link = build_shared_release_link(old, endpoints)
        manifest, sources = open_shared_release(link, 1, 1, DownloadController())
        assert manifest == old
        assert [(source.host, source.port) for source in sources] == [(s.host, s.port) for s in endpoints[1:]]
        pinned_to_wrong_only = build_shared_release_link(old, endpoints[:1])
        with pytest.raises(ValueError):
            open_shared_release(pinned_to_wrong_only, 1, 1, DownloadController())
        controller = DownloadController()
        controller.cancel()
        with pytest.raises(DownloadCancelled):
            open_shared_release(link, 1, 1, controller)


def test_share_prioritizes_verified_endpoint_beyond_qr_source_limit(tmp_path):
    from desktop.release_client import ReleaseOffer, fetch_manifest
    from desktop.release_share import build_shared_release_link, open_shared_release
 
    path = tmp_path / 'item.txt'
    path.write_bytes(b'exact version')
    store = FileStore(tmp_path / 'store')
    manifest = store.publish_release('Release', 'v1', '', [path])
    with ExitStack() as stack:
        unavailable = []
        for index in range(3):
            probe = stack.enter_context(socket.socket())
            probe.bind(('127.0.0.1', 0))
            unavailable.append(ServerEndpoint(f'Offline-{index}', *probe.getsockname()))
        server = FileServer(store, '127.0.0.1', 0)
        server.start()
        stack.callback(server.shutdown)
        verified = ServerEndpoint('Matching', *server.address)
        found, ordered = fetch_manifest(ReleaseOffer(manifest.summary(), (*unavailable, verified), False),
                                        0.1, 1, DownloadController())
        link = build_shared_release_link(found, ordered)
        assert open_shared_release(link, 0.1, 1, DownloadController()) == (
            manifest, (ServerEndpoint(f'{verified.host}:{verified.port}', verified.host, verified.port),))
 
 
def test_share_dialog_copies_link_and_saves_a_crisp_qr(tmp_path, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton
    from desktop.release_share import ReleaseShareDialog, parse_shared_release

    source = tmp_path / 'readme.txt'
    source.write_text('release', encoding='utf-8')
    manifest = FileStore(tmp_path / 'store').publish_release('Bài TCP', 'v1', '', [source])
    app = QApplication.instance() or QApplication([])
    clipboard = app.clipboard()
    previous = clipboard.text()
    output = tmp_path / 'share.png'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: (str(output), 'PNG (*.png)'))
    dialog = ReleaseShareDialog(None, manifest, [ServerEndpoint('Sensitive label', 'localhost', 3000)])
    buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
    try:
        buttons['Sao chép liên kết'].click()
        link = clipboard.text()
        parsed = parse_shared_release(link)
        assert parsed.version_id == manifest.version_id
        assert parsed.manifest_sha256 == manifest.summary()['manifest_sha256']
        assert 'Sensitive label' not in link
        buttons['Lưu mã QR…'].click()
        image = QImage(str(output))
        assert image.width() == image.height() >= 200
        # A QR starts with a four-module quiet zone and a seven-module black finder.
        assert image.pixelColor(0, 0).name() == '#ffffff'
        offset = next(x for x in range(image.width()) if image.pixelColor(x, x).name() == '#000000')
        module, remainder = divmod(offset, 4)
        assert remainder == 0 and module >= 3
        assert {image.pixelColor(x, offset).name() for x in range(offset, offset + 7 * module)} == {'#000000'}
        assert image.pixelColor(offset + 7 * module, offset).name() == '#ffffff'
    finally:
        clipboard.setText(previous)
        dialog.close()
