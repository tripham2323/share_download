from dataclasses import replace
from hashlib import sha256

import pytest

from checkpoint import CheckpointIdentity, CheckpointStore
from client import ClientConfig, DownloadCancelled, DownloadController, DownloadError, ServerEndpoint
from desktop import release_client
from file_store import FileStore
from file_utils import build_chunks
from server import FileServer


def _release(tmp_path, old_files, new_files):
    store = FileStore(tmp_path / 'store')
    inputs = tmp_path / 'inputs'
    inputs.mkdir()

    def publish(version, entries):
        paths = []
        for name, data in entries.items():
            path = inputs / name
            path.write_bytes(data)
            paths.append(path)
        return store.publish_release('Package', version, '', tuple(paths))

    prior = publish('v1', old_files)
    current = publish('v2', new_files)
    root = tmp_path / 'out'
    base = root / prior.package_id / prior.version_id
    base.mkdir(parents=True)
    for name, data in old_files.items():
        (base / name).write_bytes(data)
    return store, current, root, base


def _download(root, manifest, base, *, servers=(), files=None, controller=None,
              on_item=lambda *_: None, on_event=lambda _: None):
    return release_client.download_release_files(
        ClientConfig(servers, 'placeholder', root, chunk_size=4),
        manifest, manifest.files if files is None else files, root, controller or DownloadController(),
        on_item=on_item, on_event=on_event, reuse_from=base,
    )


def test_preview_counts_selected_unchanged_and_renamed_files_but_not_new_content(tmp_path):
    _, manifest, _, base = _release(
        tmp_path,
        {'same.bin': b'same', 'old-name.bin': b'rename me', 'updated.bin': b'old!'},
        {'same.bin': b'same', 'new-name.bin': b'rename me', 'updated.bin': b'new!', 'unselected.bin': b'extra'},
    )
    nested = base / 'nested'
    nested.mkdir()
    (nested / 'updated.bin').write_bytes(b'new!')
    selected = tuple(item for item in manifest.files if item.name != 'unselected.bin')

    plan = release_client.plan_release_reuse(manifest, selected, base, DownloadController())

    assert (plan.reused_count, plan.download_bytes) == (2, 4)


def test_preview_ignores_symlinks_to_matching_files(tmp_path):
    _, manifest, _, base = _release(tmp_path, {'old.bin': b'old'}, {'new.bin': b'match'})
    elsewhere = tmp_path / 'elsewhere.bin'
    elsewhere.write_bytes(b'match')
    try:
        (base / 'new.bin').symlink_to(elsewhere)
    except OSError as exc:
        pytest.skip(f'symlinks unavailable: {exc}')

    plan = release_client.plan_release_reuse(manifest, manifest.files, base, DownloadController())

    assert (plan.reused_count, plan.download_bytes) == (0, 5)


def test_renamed_file_is_reused_offline_without_linking_prior_version(tmp_path):
    _, manifest, root, base = _release(tmp_path, {'old-name.bin': b'reuse offline'}, {'new-name.bin': b'reuse offline'})

    folder = _download(root, manifest, base)

    assert folder == root / manifest.package_id / manifest.version_id
    copied = folder / 'new-name.bin'
    assert copied.read_bytes() == b'reuse offline'
    copied.write_bytes(b'changed after download')
    assert {path.name: path.read_bytes() for path in base.iterdir()} == {'old-name.bin': b'reuse offline'}
 
 
def test_reuse_replaces_incomplete_staging_without_publishing_stray_files(tmp_path):
    _, manifest, root, base = _release(tmp_path, {'old.txt': b'unchanged'}, {'new.txt': b'unchanged'})
    staging = root / '.sharedownload-partial' / manifest.version_id
    staging.mkdir(parents=True)
    interrupted = staging / (manifest.files[0].transfer_name + '.reuse')
    interrupted.write_bytes(b'un')
    folder = _download(root, manifest, base)
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == {'new.txt': b'unchanged'}
    assert not interrupted.exists()


@pytest.mark.parametrize('change', ['corrupt', 'missing'])
def test_candidate_changed_after_preview_resumes_pinned_download(tmp_path, change):
    store, manifest, root, base = _release(
        tmp_path,
        {'a-old.bin': b'available locally', 'b-old.bin': b'current'},
        {'a-new.bin': b'available locally', 'b-new.bin': b'current'},
    )
    plan = release_client.plan_release_reuse(manifest, manifest.files, base, DownloadController())
    assert (plan.reused_count, plan.download_bytes) == (2, 0)

    item = manifest.files[1]
    part = root / '.sharedownload-partial' / manifest.version_id / (item.transfer_name + '.part')
    part.parent.mkdir(parents=True)
    part.write_bytes(b'curr\0\0\0')
    checkpoint = CheckpointStore(part, CheckpointIdentity(item.transfer_name, item.size, item.sha256, 4))
    checkpoint.record(build_chunks(item.size, 4)[0], sha256(b'curr').hexdigest())
    with part.open('r+b') as stream:
        checkpoint.flush(stream)

    # Change the second candidate after the batch has reused the first.
    candidate = base / 'b-old.bin'

    def change_prior(index, *_):
        if index == 2:
            if change == 'corrupt':
                candidate.write_bytes(b'invalid')
            else:
                candidate.unlink()

    events = []
    service = FileServer(store, '127.0.0.1', 0)
    service.start()
    try:
        folder = _download(root, manifest, base, servers=(ServerEndpoint('source', *service.address),),
                           on_item=change_prior, on_event=events.append)
    finally:
        service.shutdown()

    assert [event.verified_bytes for event in events if event.kind == 'metadata'] == [4]
    assert (folder / 'b-new.bin').read_bytes() == b'current'
    assert (base / 'a-old.bin').read_bytes() == b'available locally'
    if change == 'corrupt':
        assert candidate.read_bytes() == b'invalid'
    else:
        assert not candidate.exists()


def test_selection_must_match_manifest_even_if_local_bytes_match_mismatched_input(tmp_path):
    _, manifest, root, base = _release(tmp_path, {'old.bin': b'old'}, {'new.bin': b'new'})
    mismatched = (replace(manifest.files[0], sha256=sha256(b'old').hexdigest()),)

    with pytest.raises(DownloadError):
        release_client.plan_release_reuse(manifest, mismatched, base, DownloadController())
    with pytest.raises(DownloadError):
        _download(root, manifest, base, files=mismatched)
    assert not (root / manifest.package_id / manifest.version_id / 'new.bin').exists()


def test_reuse_respects_cancellation_before_publication(tmp_path):
    _, manifest, root, base = _release(tmp_path, {'old.bin': b'same'}, {'new.bin': b'same'})
    controller = DownloadController()

    with pytest.raises(DownloadCancelled):
        _download(root, manifest, base, controller=controller, on_item=lambda *_: controller.cancel())

    assert not (root / manifest.package_id / manifest.version_id / 'new.bin').exists()
    assert (base / 'old.bin').read_bytes() == b'same'


def test_reuse_does_not_overwrite_a_destination_created_during_copy(tmp_path):
    _, manifest, root, base = _release(tmp_path, {'old.bin': b'same'}, {'new.bin': b'same'})

    class ConcurrentPublisher(DownloadController):
        def publish(self, part_path, output, *, overwrite=False):
            with output.open('xb') as other:
                other.write(b'concurrent writer')
            super().publish(part_path, output, overwrite=overwrite)

    with pytest.raises(DownloadError) as error:
        _download(root, manifest, base, controller=ConcurrentPublisher())

    assert error.value.code == 'OUTPUT_EXISTS'
    folder = root / manifest.package_id / manifest.version_id
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == {'new.bin': b'concurrent writer'}
    assert (base / 'old.bin').read_bytes() == b'same'
