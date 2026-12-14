"""Immutable package identities shared by the store and catalogue consumers."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

MAX_FILE_SIZE = 4 * 1024**3
MAX_RELEASE_FILES = 512
MAX_PACKAGE_NAME = 120
MAX_VERSION_LABEL = 80
MAX_RELEASE_NOTES = 2000
# Covers the maximum UTF-8 manifest, including all field names and values.
MAX_MANIFEST_BYTES = 512 * 1024
TRANSFER_PREFIX = '__release__'
_ID = re.compile(r'[0-9a-f]{64}')
_TRANSFER_NAME = re.compile(rf'{TRANSFER_PREFIX}[0-9a-f]{{64}}-[0-9a-f]{{4}}')
_TIMESTAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z')
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f]')
_NOTE_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$',
             *(f'{prefix}{n}' for prefix in ('COM', 'LPT') for n in '123456789¹²³')}


def windows_name_key(name: str) -> str:
    if (not isinstance(name, str) or not name.strip() or name != name.strip()
            or len(name) > 180 or name.endswith('.') or _FORBIDDEN.search(name)
            or name.split('.', 1)[0].rstrip().upper() in _RESERVED):
        raise ValueError('Tên tệp không hợp lệ hoặc không dùng được trên Windows.')
    if len(name) > 127 and len(name.encode('utf-16-le')) > 510:
        raise ValueError('Tên tệp quá dài cho Windows.')
    name.encode('utf-8')  # Reject surrogate code points.
    return name.casefold()


def is_release_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def is_transfer_name(value: object) -> bool:
    return isinstance(value, str) and _TRANSFER_NAME.fullmatch(value) is not None


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def release_identity(repository_id: str, package_name: str, version: str, notes: str) -> tuple[str, str]:
    if not is_release_id(repository_id):
        raise ValueError('Mã kho gói phát hành không hợp lệ.')
    for label, limit in ((package_name, MAX_PACKAGE_NAME), (version, MAX_VERSION_LABEL)):
        if (not isinstance(label, str) or not 1 <= len(label) <= limit
                or label != label.strip() or _CONTROL.search(label)):
            raise ValueError('Tên gói hoặc nhãn phiên bản không hợp lệ.')
    if not isinstance(notes, str) or len(notes) > MAX_RELEASE_NOTES or _NOTE_CONTROL.search(notes):
        raise ValueError('Ghi chú bản phát hành không hợp lệ hoặc quá dài.')
    notes.encode('utf-8')
    package_id = sha256(_json_bytes([repository_id, package_name.casefold()])).hexdigest()
    version_id = sha256(_json_bytes([package_id, version.casefold()])).hexdigest()
    return package_id, version_id


def validate_release_names(names: tuple[str, ...]) -> None:
    if not 1 <= len(names) <= MAX_RELEASE_FILES:
        raise ValueError(f'Gói phải có từ 1 đến {MAX_RELEASE_FILES} tệp.')
    if len({windows_name_key(name) for name in names}) != len(names):
        raise ValueError('Gói có các tệp trùng tên trên Windows.')


def transfer_name_for(version_id: str, index: int) -> str:
    return f'{TRANSFER_PREFIX}{version_id}-{index:04x}'


@dataclass(frozen=True, slots=True)
class ReleaseFile:
    name: str
    transfer_name: str
    size: int
    sha256: str

    def __post_init__(self) -> None:
        windows_name_key(self.name)
        if (not is_transfer_name(self.transfer_name) or not is_release_id(self.sha256)
                or type(self.size) is not int or not 0 <= self.size <= MAX_FILE_SIZE):
            raise ValueError('Tên truyền, SHA-256 hoặc dung lượng của mục trong gói không hợp lệ.')

    def to_dict(self) -> dict:
        return {'name': self.name, 'transfer_name': self.transfer_name, 'size': self.size, 'sha256': self.sha256}


@dataclass(frozen=True, slots=True)
class ReleaseManifest:
    repository_id: str
    package_id: str
    package_name: str
    version_id: str
    version: str
    published_at: str
    notes: str
    files: tuple[ReleaseFile, ...]

    def __post_init__(self) -> None:
        if (self.package_id, self.version_id) != release_identity(
                self.repository_id, self.package_name, self.version, self.notes):
            raise ValueError('Mã gói hoặc mã phiên bản không khớp với manifest.')
        if not isinstance(self.published_at, str) or not _TIMESTAMP.fullmatch(self.published_at):
            raise ValueError('Thời điểm công bố không hợp lệ.')
        datetime.fromisoformat(self.published_at[:-1] + '+00:00')
        if not isinstance(self.files, tuple) or any(not isinstance(item, ReleaseFile) for item in self.files):
            raise ValueError('Danh sách mục trong gói không hợp lệ.')
        names = tuple(item.name for item in self.files)
        validate_release_names(names)
        if names != tuple(sorted(names)) or any(
                item.transfer_name != transfer_name_for(self.version_id, index)
                for index, item in enumerate(self.files)):
            raise ValueError('Thứ tự hoặc tên truyền của các mục trong manifest không hợp lệ.')

    @property
    def total_size(self) -> int:
        return sum(item.size for item in self.files)

    def _metadata(self) -> dict:
        return {key: getattr(self, key) for key in ('repository_id', 'package_id', 'package_name',
                                                   'version_id', 'version', 'published_at', 'notes')}

    def to_dict(self) -> dict:
        return {**self._metadata(), 'files': [item.to_dict() for item in self.files]}

    def canonical_bytes(self) -> bytes:
        return _json_bytes(self.to_dict())

    def summary(self) -> dict:
        return {**self._metadata(), 'file_count': len(self.files), 'total_size': self.total_size,
                'manifest_sha256': sha256(self.canonical_bytes()).hexdigest()}

    def same_content(self, other: ReleaseManifest) -> bool:
        return (self.version_id, self.package_name, self.version, self.notes, self.files) == (
            other.version_id, other.package_name, other.version, other.notes, other.files)

    @classmethod
    def from_dict(cls, value: object) -> ReleaseManifest:
        if not isinstance(value, dict) or set(value) != set(cls.__dataclass_fields__):
            raise ValueError('Manifest gói không hợp lệ.')
        files = value['files']
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_RELEASE_FILES:
            raise ValueError('Danh sách mục trong manifest không hợp lệ.')
        try:
            return cls(**{**value, 'files': tuple(ReleaseFile(**item) for item in files)})
        except TypeError as error:
            raise ValueError('Thông tin mục trong manifest không hợp lệ.') from error
