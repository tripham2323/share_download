"""Local desktop jobs; one application owns the on-disk queue at a time."""

from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Literal

from client import ClientConfig, FileMetadata, parse_config
from release_manifest import ReleaseManifest
 
 
PARTIAL_DIR = '.sharedownload-queue'


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    config: ClientConfig
    state: str
    manifest: ReleaseManifest | None
    selected: tuple[str, ...]
    reuse_from: Path | None
    overwrite: bool
    legacy_partial: bool
    reset_partial: bool
    expected: FileMetadata | None
    digest: str
    error: str
    updated: str

    @property
    def name(self) -> str:
        if self.manifest:
            return f'{self.manifest.package_name} · {self.manifest.version}'
        saved_as = self.config.output.name
        return saved_as if saved_as == self.config.filename else f'{saved_as} · nguồn: {self.config.filename}'

    @property
    def destination(self) -> Path:
        if self.manifest is None:
            return self.config.output
        return self.config.output / self.manifest.package_id / self.manifest.version_id


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


class TransferQueue:
    def __init__(self, path: Path | None = None):
        self._db = sqlite3.connect(path if path is not None else ':memory:')
        with self._db:
            self._db.execute('''CREATE TABLE IF NOT EXISTS job (
                id INTEGER PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL,
                digest TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL
            )''')
            self._db.execute("UPDATE job SET state='paused', error=?, updated=? WHERE state='running'",
                             ('Ứng dụng đóng khi đang tải.', _now()))

    def close(self):
        self._db.close()

    @staticmethod
    def _decode(row) -> Job:
        ident, payload, state, digest, error, updated = row
        data = json.loads(payload)
        return Job(ident, parse_config(data['config'], Path.cwd()), state,
                   ReleaseManifest.from_dict(data['manifest']) if data['manifest'] else None,
                   tuple(data['selected']), Path(data['reuse_from']) if data['reuse_from'] else None,
                   data['overwrite'], data['legacy_partial'], data['reset_partial'],
                   FileMetadata(**data['expected']) if data['expected'] else None, digest, error, updated)

    def items(self) -> list[Job]:
        return [self._decode(row) for row in self._db.execute('SELECT * FROM job ORDER BY id')]

    def add(self, config: ClientConfig, *, manifest: ReleaseManifest | None = None,
            selected: tuple[str, ...] = (), reuse_from: Path | None = None,
            overwrite: bool = False, legacy_partial: bool = False, reset_partial: bool = False) -> Job:
        if PARTIAL_DIR in (part.casefold() for part in config.output.resolve().parts):
            raise ValueError('Không lưu vào thư mục checkpoint nội bộ.')
        options = asdict(config)
        options['output'] = str(config.output.absolute())
        payload = json.dumps({'config': options, 'manifest': manifest.to_dict() if manifest else None,
                              'selected': selected, 'reuse_from': str(reuse_from.absolute()) if reuse_from else None,
                              'overwrite': overwrite, 'legacy_partial': legacy_partial,
                              'reset_partial': reset_partial,
                              'expected': None}, ensure_ascii=False)
        draft = self._decode((0, payload, 'waiting', '', '', ''))
        if any(job.destination.resolve() == draft.destination.resolve() and job.state != 'done'
               for job in self.items()):
            raise ValueError('Đích này đã có trong hàng đợi. Chọn tác vụ cũ để tiếp tục hoặc bỏ khỏi hàng đợi.')
        stamp = _now()
        with self._db:
            cursor = self._db.execute("INSERT INTO job (payload, state, updated) VALUES (?, 'waiting', ?)",
                                      (payload, stamp))
        return self._decode((cursor.lastrowid, payload, 'waiting', '', '', stamp))

    def claim(self) -> Job | None:
        with self._db:
            if self._db.execute("SELECT 1 FROM job WHERE state='running'").fetchone():
                return None
            row = self._db.execute("SELECT * FROM job WHERE state='waiting' ORDER BY id LIMIT 1").fetchone()
            if row is None:
                return None
            self._db.execute("UPDATE job SET state='running', updated=? WHERE id=?", (_now(), row[0]))
            return self._decode(row)

    def retry(self, ident: int):
        with self._db:
            self._db.execute("UPDATE job SET state='waiting', error='', updated=? "
                             "WHERE id=? AND state IN ('paused', 'failed')", (_now(), ident))

    def pin_file(self, ident: int, metadata: FileMetadata):
        with self._db:
            row = self._db.execute("SELECT payload FROM job WHERE id=? AND state='running'", (ident,)).fetchone()
            if row is not None:
                data = json.loads(row[0])
                data['expected'] = asdict(metadata)
                data['reset_partial'] = False
                self._db.execute('UPDATE job SET payload=? WHERE id=?',
                                 (json.dumps(data, ensure_ascii=False), ident))
 
    def finish(self, ident: int, state: Literal['done', 'failed', 'paused'], *, digest: str = '', error: str = ''):
        with self._db:
            self._db.execute("UPDATE job SET state=?, digest=?, error=?, updated=? WHERE id=? AND state='running'",
                             (state, digest, error, _now(), ident))

    def remove(self, ident: int):
        with self._db:
            self._db.execute("DELETE FROM job WHERE id=? AND state != 'running'", (ident,))
