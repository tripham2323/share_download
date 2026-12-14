from hashlib import sha256

import pytest

from client import ClientConfig, DownloadCancelled, DownloadController, FileMetadata, ServerEndpoint, download
from desktop.release_client import download_release_files, fetch_manifest, list_releases
from file_store import FileStore
from server import FileServer


def test_pinned_download_uses_matching_mirror_not_wrong_majority(tmp_path):
    servers = []
    try:
        for number, data in enumerate((b'wrong', b'wrong', b'right')):
            directory = tmp_path / f'node{number}'
            directory.mkdir()
            path = directory / 'data.bin'
            path.write_bytes(data)
            service = FileServer(path, '127.0.0.1', 0)
            service.start()
            servers.append(service)
        endpoints = tuple(ServerEndpoint(f'S{n}', *server.address) for n, server in enumerate(servers))
        target = tmp_path / 'result.bin'
        identity = FileMetadata('data.bin', 5, sha256(b'right').hexdigest())
        download(ClientConfig(endpoints, 'data.bin', target), expected=identity)
        assert target.read_bytes() == b'right'
    finally:
        for server in servers:
            server.shutdown()


def test_catalogue_and_batch_keep_versions_and_part_named_items_separate(tmp_path):
    source = tmp_path / 'inputs'
    source.mkdir()
    main = source / 'report'
    sibling = source / 'report.part'
    main.write_bytes(b'first')
    sibling.write_bytes(b'another file')
    store = FileStore(tmp_path / 'store')
    first = store.publish_release('Bài TCP', 'v1', 'original', (main, sibling))
    main.write_bytes(b'second')
    second = store.publish_release('Bài TCP', 'v2', 'new', (main, sibling))
    server = FileServer(store, '127.0.0.1', 0)
    server.start()
    try:
        sources = (ServerEndpoint('S1', *server.address),)
        control = DownloadController()
        offers, problems = list_releases(sources, 1, 1, control)
        assert not problems
        assert {offer.summary['version'] for offer in offers} == {'v1', 'v2'}
        root = tmp_path / 'out'
        config = ClientConfig(sources, 'placeholder', root, chunk_size=4)
        for version, expected, release in (('v1', b'first', first), ('v2', b'second', second)):
            offer = next(item for item in offers if item.summary['version'] == version)
            manifest, _ = fetch_manifest(offer, 1, 1, control)
            selected = manifest.files if version == 'v1' else manifest.files[:1]
            if version == 'v1':
                # A transfer that failed before its first chunk can leave this alone.
                staging = root / '.sharedownload-partial' / manifest.version_id
                staging.mkdir(parents=True)
                (staging / (selected[0].transfer_name + '.part')).write_bytes(b'\0' * selected[0].size)
            folder = download_release_files(config, manifest, selected, root, control,
                                            on_item=lambda *_: None, on_event=lambda _: None)
            assert (folder / 'report').read_bytes() == expected
            assert folder.name == release.version_id
            if version == 'v1':
                assert (folder / 'report.part').read_bytes() == b'another file'
            else:
                assert not (folder / 'report.part').exists()
    finally:
        server.shutdown()
    # An already verified selection must succeed even when no source is available.
    assert download_release_files(config, first, first.files, root, control,
                                  on_item=lambda *_: None, on_event=lambda _: None).name == first.version_id
    with pytest.raises(DownloadCancelled):
        download_release_files(config, first, first.files[:1], root, control,
                               on_item=lambda *_: control.cancel(), on_event=lambda _: None)
