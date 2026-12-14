"""Per-node, immutable file catalogue; incomplete transfers are never readable."""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_hex
import sqlite3
import tempfile
from stat import S_ISREG
from typing import BinaryIO, Iterable

from release_manifest import (MAX_FILE_SIZE, MAX_RELEASE_FILES, TRANSFER_PREFIX, ReleaseFile, ReleaseManifest,
                              is_release_id, is_transfer_name, release_identity, transfer_name_for, utc_timestamp,
                              validate_release_names, windows_name_key)

_BLOCK_SIZE = 1024**2


@dataclass(frozen=True, slots=True)
class StoredFile:
    name: str
    size: int
    digest: str
    path: Path


@contextmanager
def _verified_copy(directory: Path, stream: BinaryIO, size: int | None, digest: str | None):
    if size is not None and (type(size) is not int or not 0 <= size <= MAX_FILE_SIZE):
        raise ValueError('Dung lượng tệp vượt giới hạn 4 GiB hoặc không hợp lệ.')
    checksum = sha256()
    total = 0
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix='.part', delete=False) as output:
            temporary = Path(output.name)
            while size is None or total < size:
                block = stream.read(_BLOCK_SIZE if size is None else min(_BLOCK_SIZE, size - total))
                if not block:
                    break
                total += len(block)
                if total > MAX_FILE_SIZE:
                    raise ValueError('Dung lượng tệp vượt giới hạn 4 GiB.')
                checksum.update(block)
                output.write(block)
            output.flush()
            os.fsync(output.fileno())
        actual = checksum.hexdigest()
        if (size is not None and size != total) or (digest is not None and digest != actual):
            raise ValueError('Dung lượng hoặc SHA-256 của bản sao không khớp.')
        yield temporary, total, actual
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _has_object(path: Path, size: int) -> bool:
    try:
        info = path.stat()
    except FileNotFoundError:
        return False
    return S_ISREG(info.st_mode) and info.st_size == size


class FileStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.data = self.root / 'objects'
        self.data.mkdir(parents=True, exist_ok=True)
        self._release_data = self.root / 'release-objects'
        self._release_data.mkdir(exist_ok=True)
        self._db = self.root / 'files.sqlite3'
        with closing(sqlite3.connect(self._db)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS files ('
                       'name_key TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, '
                       'size INTEGER NOT NULL, digest TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS store_identity (singleton INTEGER PRIMARY KEY, id TEXT NOT NULL)')
            row = db.execute('SELECT id FROM store_identity WHERE singleton=1').fetchone()
            if row is None:
                db.execute('INSERT OR IGNORE INTO store_identity VALUES (1, ?)', (token_hex(32),))
                row = db.execute('SELECT id FROM store_identity WHERE singleton=1').fetchone()
            self.repository_id = row[0]
            db.execute('CREATE TABLE IF NOT EXISTS package_releases ('
                       'id TEXT PRIMARY KEY, repository_id TEXT NOT NULL, sha TEXT NOT NULL, '
                       'manifest BLOB NOT NULL, summary TEXT NOT NULL, acks INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS package_files ('
                       'name TEXT PRIMARY KEY, release_id TEXT NOT NULL, size INTEGER NOT NULL, digest TEXT NOT NULL)')

    def _entry(self, row: tuple[str, int, str]) -> StoredFile:
        name, size, digest = row
        return StoredFile(name, size, digest, self.data / digest)

    def get(self, name: str) -> StoredFile | None:
        with closing(sqlite3.connect(self._db)) as db:
            row = db.execute('SELECT name,size,digest FROM files WHERE name=?', (name,)).fetchone()
        return self._entry(row) if row else None

    def list(self) -> list[StoredFile]:
        with closing(sqlite3.connect(self._db)) as db:
            return [self._entry(row) for row in db.execute('SELECT name,size,digest FROM files ORDER BY name')]

    def page(self, after: str | None, count: int) -> list[StoredFile]:
        with closing(sqlite3.connect(self._db)) as db:
            rows = db.execute('SELECT name,size,digest FROM files WHERE name>? ORDER BY name LIMIT ?',
                              (after or '', count))
            return [self._entry(row) for row in rows]

    def put(self, name: str, stream: BinaryIO, *, size: int | None = None,
            digest: str | None = None) -> StoredFile:
        key = windows_name_key(name)
        if key.startswith(TRANSFER_PREFIX):
            raise ValueError('Tiền tố tên tệp này dành riêng cho gói phát hành.')
        with _verified_copy(self.data, stream, size, digest) as (temporary, total, actual):
            with closing(sqlite3.connect(self._db)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT name,size,digest FROM files WHERE name_key=?', (key,)).fetchone()
                if row and row != (name, total, actual):
                    raise ValueError(f'Tên tệp đã tồn tại: {row[0]}. Hãy chọn tên khác.')
                destination = self.data / actual
                if not destination.is_file():
                    os.replace(temporary, destination)
                if not row:
                    db.execute('INSERT INTO files VALUES (?,?,?,?)', (key, name, total, actual))
        return StoredFile(name, total, actual, destination)

    def get_transfer(self, name: str) -> StoredFile | None:
        if is_transfer_name(name):
            with closing(sqlite3.connect(self._db)) as db:
                row = db.execute('SELECT size,digest FROM package_files WHERE name=?', (name,)).fetchone()
                if row:
                    return StoredFile(name, row[0], row[1], self._release_data / row[1])
        return self.get(name)

    def get_release(self, version_id: str) -> ReleaseManifest | None:
        with closing(sqlite3.connect(self._db)) as db:
            row = db.execute('SELECT manifest FROM package_releases WHERE id=?', (version_id,)).fetchone()
        return ReleaseManifest.from_dict(json.loads(row[0])) if row else None

    def release_page(self, after: str | None, count: int) -> list[dict]:
        with closing(sqlite3.connect(self._db)) as db:
            return [json.loads(row[0]) for row in db.execute(
                'SELECT summary FROM package_releases WHERE id>? ORDER BY id LIMIT ?', (after or '', count))]

    def replicated_release_ids(self) -> set[str]:
        with closing(sqlite3.connect(self._db)) as db:
            return {row[0] for row in db.execute('SELECT id FROM package_releases WHERE acks<>0')}

    def publish_release(self, package_name: str, version: str, notes: str, paths: Iterable[str | Path],
                        *, repository_id: str | None = None) -> ReleaseManifest:
        manifest = self.prepare_release(
            self.repository_id if repository_id is None else repository_id, package_name, version, notes, paths)
        return self.install_release(manifest, publishing=True)

    def prepare_release(self, repository_id: str, package_name: str, version: str, notes: str,
                        paths: Iterable[str | Path]) -> ReleaseManifest:
        package_id, version_id = release_identity(repository_id, package_name, version, notes)
        selected = []
        for path in paths:
            selected.append(Path(path))
            if len(selected) > MAX_RELEASE_FILES:
                raise ValueError(f'Gói phải có từ 1 đến {MAX_RELEASE_FILES} tệp.')
        selected.sort(key=lambda path: path.name)
        validate_release_names(tuple(path.name for path in selected))
        files = []
        for index, path in enumerate(selected):
            if not S_ISREG(path.stat().st_mode):
                raise ValueError(f'Hãy chọn tệp bình thường: {path.name}.')
            with path.open('rb') as source:
                before = os.fstat(source.fileno())
                if not S_ISREG(before.st_mode):
                    raise ValueError(f'Hãy chọn tệp bình thường: {path.name}.')
                digest = self.stage_release_file(source, before.st_size)
                after = os.fstat(source.fileno())
                if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                    raise ValueError(f'Tệp nguồn đã thay đổi trong khi đọc: {path.name}.')
            files.append(ReleaseFile(path.name, transfer_name_for(version_id, index), before.st_size, digest))
        return ReleaseManifest(repository_id, package_id, package_name, version_id, version,
                               utc_timestamp(), notes, tuple(files))

    def stage_release_file(self, stream: BinaryIO, size: int, digest: str | None = None) -> str:
        if digest is not None and not is_release_id(digest):
            raise ValueError('SHA-256 của mục trong gói không hợp lệ.')
        # Verified objects are reusable across retries, but only the commit
        # below binds a transfer name to any object.
        with _verified_copy(self._release_data, stream, size, digest) as (temporary, total, actual):
            destination = self._release_data / actual
            if not _has_object(destination, total):
                os.replace(temporary, destination)
        return actual

    def release_object(self, item: ReleaseFile) -> Path:
        return self._release_data / item.sha256

    def missing_release_files(self, manifest: ReleaseManifest) -> tuple[ReleaseFile, ...]:
        return tuple(item for item in manifest.files if not _has_object(self.release_object(item), item.size))

    def _existing_release(self, db, manifest: ReleaseManifest, cluster: bool,
                          publishing: bool) -> ReleaseManifest | None:
        row = db.execute('SELECT manifest,acks FROM package_releases WHERE id=?',
                         (manifest.version_id,)).fetchone()
        if row is not None:
            existing = ReleaseManifest.from_dict(json.loads(row[0]))
            if bool(row[1]) != cluster or not (existing.same_content(manifest) if publishing else existing == manifest):
                raise ValueError(f'Phiên bản {manifest.version} đã tồn tại với nội dung hoặc phạm vi khác.')
            return existing
        # A legacy store may already have a loose name that uses what's now
        # the package namespace. Keep the old data reachable; never shadow it.
        names = tuple(item.transfer_name for item in manifest.files)
        collision = db.execute(f'SELECT 1 FROM files WHERE name_key IN ({",".join("?" for _ in names)}) LIMIT 1',
                               names).fetchone()
        if collision:
            raise ValueError('Tên truyền của gói trùng với một tệp lẻ đã có.')
        return None

    def check_release_candidate(self, manifest: ReleaseManifest) -> None:
        with closing(sqlite3.connect(self._db)) as db:
            self._existing_release(db, manifest, cluster=True, publishing=True)

    def install_release(self, manifest: ReleaseManifest, *, cluster: bool = False,
                        publishing: bool = False) -> ReleaseManifest:
        with closing(sqlite3.connect(self._db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            existing = self._existing_release(db, manifest, cluster, publishing)
            if self.missing_release_files(manifest):
                raise ValueError('Chưa nhận đủ các tệp đã xác minh của gói.')
            if existing is not None:
                return existing
            raw = manifest.canonical_bytes()
            summary = manifest.summary()
            db.execute('INSERT INTO package_releases VALUES (?,?,?,?,?,?)',
                       (manifest.version_id, manifest.repository_id, summary['manifest_sha256'], raw,
                        json.dumps(summary, ensure_ascii=False, separators=(',', ':')), int(cluster)))
            db.executemany('INSERT INTO package_files VALUES (?,?,?,?)',
                           ((item.transfer_name, manifest.version_id, item.size, item.sha256)
                            for item in manifest.files))
        return manifest

    def get_cluster_release(self, repository_id: str, version_id: str) -> tuple[ReleaseManifest, int] | None:
        with closing(sqlite3.connect(self._db)) as db:
            row = db.execute('SELECT manifest,acks FROM package_releases WHERE repository_id=? AND id=? AND acks<>0',
                             (repository_id, version_id)).fetchone()
        return (ReleaseManifest.from_dict(json.loads(row[0])), row[1]) if row else None

    def get_cluster_transfer(self, repository_id: str, version_id: str, index: int) -> StoredFile | None:
        name = transfer_name_for(version_id, index)
        with closing(sqlite3.connect(self._db)) as db:
            row = db.execute('SELECT f.size,f.digest FROM package_files f JOIN package_releases r ON r.id=f.release_id '
                             'WHERE f.name=? AND r.repository_id=? AND r.acks<>0', (name, repository_id)).fetchone()
        return StoredFile(name, row[0], row[1], self._release_data / row[1]) if row else None

    def cluster_release_page(self, repository_id: str, after: str, count: int) -> list[tuple[str, str, int]]:
        with closing(sqlite3.connect(self._db)) as db:
            return db.execute('SELECT id,sha,acks FROM package_releases '
                              'WHERE repository_id=? AND id>? AND acks<>0 ORDER BY id LIMIT ?',
                              (repository_id, after, count)).fetchall()

    def acknowledge_release(self, repository_id: str, version_id: str, manifest_sha: str, bit: int) -> int | None:
        with closing(sqlite3.connect(self._db)) as db, db:
            updated = db.execute('UPDATE package_releases SET acks=acks | ? '
                                 'WHERE repository_id=? AND id=? AND sha=? AND acks<>0',
                                 (bit, repository_id, version_id, manifest_sha))
            if not updated.rowcount:
                return None
            return db.execute('SELECT acks FROM package_releases WHERE id=?', (version_id,)).fetchone()[0]
