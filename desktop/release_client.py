"""Read and download immutable versioned packages over the existing SDP link."""
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import islice
import os
from pathlib import Path
import re
import socket
import stat
from typing import BinaryIO

from checkpoint import state_path_for
from client import (ClientConfig, DownloadController, DownloadError, FileMetadata,
                    ServerEndpoint, download)
from file_utils import lock_download_output, sha256_file
from protocol import PROTOCOL_VERSION, ProtocolError, recv_frame, send_frame
from release_manifest import MAX_RELEASE_FILES, ReleaseFile, ReleaseManifest

_HEX = re.compile(r'[0-9a-f]{64}')


class ReleasesUnsupported(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ReleaseOffer:
    summary: dict
    sources: tuple[ServerEndpoint, ...]
    conflict: bool = False


@contextmanager
def _connect(server, connect_timeout, read_timeout, controller):
    controller.check()
    with socket.create_connection((server.host, server.port), timeout=connect_timeout) as sock:
        sock.settimeout(read_timeout)
        controller.register(sock)
        try:
            yield sock
        finally:
            controller.unregister(sock)


def _request(sock, kind, **values):
    send_frame(sock, {'version': PROTOCOL_VERSION, 'type': kind, **values})
    header, _ = recv_frame(sock, max_payload=0)
    if header['type'] == 'ERROR' and header.get('code') in {'INVALID_REQUEST', 'UNKNOWN_REQUEST'}:
        raise ReleasesUnsupported()
    return header


def _validate_summary(item):
    if not isinstance(item, dict):
        raise ProtocolError('Mục gói phát hành không hợp lệ.')
    for key in ('repository_id', 'package_id', 'version_id', 'manifest_sha256'):
        if not isinstance(item.get(key), str) or not _HEX.fullmatch(item[key]):
            raise ProtocolError('Mã gói phát hành không hợp lệ.')
    for key, limit in (('package_name', 120), ('version', 80), ('published_at', 32), ('notes', 2000)):
        if not isinstance(item.get(key), str) or len(item[key]) > limit:
            raise ProtocolError('Chi tiết gói phát hành không hợp lệ.')
    count, total = item.get('file_count'), item.get('total_size')
    if (type(count) is not int or not 1 <= count <= MAX_RELEASE_FILES
            or type(total) is not int or not 0 <= total <= count * 4 * 1024**3):
        raise ProtocolError('Số lượng hoặc dung lượng gói phát hành không hợp lệ.')
    return item


def _get_catalogue(server, connect_timeout, read_timeout, controller):
    releases = []
    after = ''
    with _connect(server, connect_timeout, read_timeout, controller) as sock:
        while True:
            page = _request(sock, 'LIST_RELEASES', **({'after': after} if after else {}))
            entries = page.get('releases')
            if page['type'] != 'RELEASE_LIST' or page.get('status') != 'OK' or not isinstance(entries, list):
                raise ProtocolError('Danh mục gói phát hành không hợp lệ.')
            for raw in entries:
                item = _validate_summary(raw)
                if item['version_id'] <= after:
                    raise ProtocolError('Thứ tự danh mục gói không hợp lệ.')
                after = item['version_id']
                releases.append(item)
            following = page.get('next_after')
            if following is None:
                return releases
            if not entries or following != after:
                raise ProtocolError('Con trỏ danh mục gói không hợp lệ.')


def list_releases(servers, connect_timeout, read_timeout, controller):
    def read(server):
        try:
            return server, _get_catalogue(server, connect_timeout, read_timeout, controller), ''
        except ReleasesUnsupported:
            return server, (), 'Chưa hỗ trợ gói phát hành'
        except (OSError, ProtocolError) as error:
            return server, (), str(error)

    offers = defaultdict(list)
    problems = []
    with ThreadPoolExecutor(max_workers=min(8, len(servers))) as executor:
        for server, entries, issue in executor.map(read, servers):
            if issue:
                problems.append(f'{server.name}: {issue}')
            for item in entries:
                offers[item['version_id']].append((server, item))
    result = []
    for entries in offers.values():
        summary = entries[0][1]
        result.append(ReleaseOffer(summary, tuple(server for server, _ in entries),
                                   any(other != summary for _, other in entries)))
    return result, problems


def fetch_manifest(offer, connect_timeout, read_timeout, controller):
    if offer.conflict:
        raise ValueError('Các máy báo thông tin khác nhau cho cùng một phiên bản.')
    for source in offer.sources:
        files = []
        try:
            with _connect(source, connect_timeout, read_timeout, controller) as sock:
                while True:
                    page = _request(sock, 'GET_RELEASE_MANIFEST',
                                    version_id=offer.summary['version_id'], after=len(files))
                    entries = page.get('files')
                    if (page['type'] != 'RELEASE_MANIFEST' or page.get('status') != 'OK'
                            or page.get('release') != offer.summary or not isinstance(entries, list)
                            or len(files) + len(entries) > offer.summary['file_count']):
                        raise ProtocolError('Thông tin phiên bản đã thay đổi hoặc không hợp lệ.')
                    files.extend(entries)
                    after = page.get('next_after')
                    if after is None:
                        break
                    if not entries or type(after) is not int or after != len(files):
                        raise ProtocolError('Con trỏ danh sách tệp không hợp lệ.')
            raw = {key: value for key, value in offer.summary.items()
                   if key not in {'file_count', 'total_size', 'manifest_sha256'}}
            manifest = ReleaseManifest.from_dict({**raw, 'files': files})
            if manifest.summary() == offer.summary:
                return manifest, (source, *(item for item in offer.sources if item != source))
        except (OSError, ValueError, ProtocolError, ReleasesUnsupported):
            continue
    raise ValueError('Không đọc được danh sách tệp khớp phiên bản. Hãy làm mới kho.')


def _disk_path(path: Path) -> Path:
    if os.name != 'nt':
        return path
    # The chosen root can be deep; keep full identities and 180-character
    # Windows filenames usable without depending on the system registry.
    if path.drive.startswith('\\\\?\\'):
        return path
    if path.drive.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + str(path)[2:])
    return Path('\\\\?\\' + str(path))


@dataclass(frozen=True, slots=True)
class ReleaseReusePlan:
    reused_count: int
    download_bytes: int


def _check_selection(manifest: ReleaseManifest, files: tuple[ReleaseFile, ...]) -> None:
    if files is not manifest.files and not set(manifest.files).issuperset(files):
        raise DownloadError('Tệp đã chọn không khớp với phiên bản phát hành.')


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _is_regular_file(info: os.stat_result) -> bool:
    return stat.S_ISREG(info.st_mode) and not _is_reparse_point(info)


def _open_reuse_source(path: str, flags: int) -> int:
    # If a Unix directory entry changes before opening, do not follow a link
    # or block waiting for a writer on a FIFO.
    return os.open(path, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))


def _read_reuse_file(path: Path, size: int, controller: DownloadController,
                     target: BinaryIO | None = None) -> str | None:
    controller.check()
    try:
        info = path.lstat()
        if not _is_regular_file(info) or info.st_size != size:
            return None
        source = open(path, 'rb', opener=_open_reuse_source)
    except OSError:
        return None

    with source:
        try:
            opened = os.fstat(source.fileno())
            current = path.lstat()
        except OSError:
            return None
        # Windows has no O_NOFOLLOW for os.open; check the opened file against
        # the directory entry before reading anything.
        if (not _is_regular_file(opened) or opened.st_size != size
                or not _is_regular_file(current) or not os.path.samestat(opened, current)):
            return None

        digest = sha256()
        remaining = size
        while True:
            controller.check()
            try:
                block = source.read(min(1_048_576, remaining + 1))
            except OSError:
                return None
            if not block:
                return digest.hexdigest() if remaining == 0 else None
            remaining -= len(block)
            if remaining < 0:
                return None
            digest.update(block)
            if target is not None:
                target.write(block)


def _scan_reuse_sources(files: Iterable[ReleaseFile], base: Path,
                        controller: DownloadController) -> dict[tuple[int, str], Path]:
    wanted: dict[int, set[str]] = defaultdict(set)
    for item in files:
        wanted[item.size].add(item.sha256)
    sources: dict[tuple[int, str], Path] = {}
    if not wanted:
        return sources

    base = _disk_path(base.absolute())
    try:
        info = base.lstat()
        if not stat.S_ISDIR(info.st_mode) or _is_reparse_point(info):
            return sources
        with os.scandir(base) as entries:
            for entry in entries:
                controller.check()
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                hashes = wanted.get(info.st_size)
                if hashes is None or not _is_regular_file(info):
                    continue
                path = Path(entry.path)
                digest = _read_reuse_file(path, info.st_size, controller)
                if digest is not None and digest in hashes:
                    sources[info.st_size, digest] = path
                    hashes.remove(digest)
                    if not hashes:
                        del wanted[info.st_size]
                        if not wanted:
                            break
    except OSError:
        # A missing or unreadable prior folder is not needed to download.
        pass
    return sources


def plan_release_reuse(manifest: ReleaseManifest, files: tuple[ReleaseFile, ...], base: Path,
                       controller: DownloadController) -> ReleaseReusePlan:
    """Estimate a selection's reuse from direct files in a prior version folder."""
    controller.check()
    _check_selection(manifest, files)
    sources = _scan_reuse_sources(files, base, controller)
    reused_count = download_bytes = 0
    for item in files:
        if (item.size, item.sha256) in sources:
            reused_count += 1
        else:
            download_bytes += item.size
    controller.check()
    return ReleaseReusePlan(reused_count, download_bytes)


def _copy_reused_file(source: Path, destination: Path, temporary: Path, item: ReleaseFile,
                      controller: DownloadController) -> bool:
    with lock_download_output(temporary):
        try:
            with temporary.open('wb') as stream:
                if _read_reuse_file(source, item.size, controller, stream) != item.sha256:
                    return False
            controller.publish(temporary, destination)
            return True
        finally:
            temporary.unlink(missing_ok=True)


def download_release_files(config: ClientConfig, manifest: ReleaseManifest, files: tuple[ReleaseFile, ...],
                           root: Path, controller: DownloadController, *, on_item, on_event,
                           reuse_from: Path | None = None) -> Path:
    controller.check()
    _check_selection(manifest, files)
    root = root.resolve()
    target = root / manifest.package_id / manifest.version_id
    staging = _disk_path(root / '.sharedownload-partial' / manifest.version_id)
    _disk_path(target).mkdir(parents=True, exist_ok=True)
    sources = None
    for index, item in enumerate(files, 1):
        controller.check()
        destination = _disk_path(target / item.name)
        on_item(index, len(files), item.name)
        controller.check()
        if destination.exists() or destination.is_symlink():
            if (destination.is_file() and not destination.is_symlink()
                    and destination.stat().st_size == item.size and sha256_file(destination) == item.sha256):
                controller.check()
                continue
            raise DownloadError(f'Tệp đích đã tồn tại và không khớp: {destination}')
        temporary = staging / item.transfer_name
        if temporary.is_file() and temporary.stat().st_size == item.size and sha256_file(temporary) == item.sha256:
            controller.publish(temporary, destination)
            continue
        if reuse_from is not None:
            if sources is None:
                sources = _scan_reuse_sources(islice(files, index - 1, None), reuse_from, controller)
            source = sources.get((item.size, item.sha256))
            if source is not None and _copy_reused_file(
                    source, destination, temporary.with_suffix('.reuse'), item, controller):
                continue
        staging.mkdir(parents=True, exist_ok=True)
        part = temporary.with_name(temporary.name + '.part')
        download(replace(config, filename=item.transfer_name, output=temporary),
                 controller=controller, event_callback=on_event, save_checkpoint=True,
                 resume=part.exists() and state_path_for(part).exists(),
                 expected=FileMetadata(item.transfer_name, item.size, item.sha256))
        controller.publish(temporary, destination)
    return target
