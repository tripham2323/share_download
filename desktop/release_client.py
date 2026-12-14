"""Read and download immutable versioned packages over the existing SDP link."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
import socket

from checkpoint import state_path_for
from client import (ClientConfig, DownloadController, DownloadError, FileMetadata,
                    ServerEndpoint, download)
from file_utils import sha256_file
from protocol import PROTOCOL_VERSION, ProtocolError, recv_frame, send_frame
from release_manifest import MAX_RELEASE_FILES, ReleaseManifest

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
                return manifest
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


def download_release_files(config: ClientConfig, manifest: ReleaseManifest, files: tuple,
                           root: Path, controller: DownloadController, *, on_item, on_event) -> Path:
    root = root.resolve()
    target = root / manifest.package_id / manifest.version_id
    staging = _disk_path(root / '.sharedownload-partial' / manifest.version_id)
    _disk_path(target).mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(files, 1):
        controller.check()
        destination = _disk_path(target / item.name)
        on_item(index, len(files), item.name)
        if destination.exists() or destination.is_symlink():
            if (destination.is_file() and not destination.is_symlink()
                    and destination.stat().st_size == item.size and sha256_file(destination) == item.sha256):
                controller.check()
                continue
            raise DownloadError(f'Tệp đích đã tồn tại và không khớp: {destination}')
        staging.mkdir(parents=True, exist_ok=True)
        temporary = staging / item.transfer_name
        part = temporary.with_name(temporary.name + '.part')
        if not (temporary.is_file() and temporary.stat().st_size == item.size and sha256_file(temporary) == item.sha256):
            download(replace(config, filename=item.transfer_name, output=temporary),
                     controller=controller, event_callback=on_event, save_checkpoint=True,
                     resume=part.exists() and state_path_for(part).exists(),
                     expected=FileMetadata(item.transfer_name, item.size, item.sha256))
        controller.check()
        if os.name == 'nt':
            temporary.rename(destination)  # Windows rename does not replace an existing destination.
        else:
            os.link(temporary, destination)
            temporary.unlink()
    return target
