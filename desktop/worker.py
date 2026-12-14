"""Run TCP operations outside the Qt GUI thread."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import threading
from checkpoint import CheckpointIdentity, ResumeConflict, load_checkpoint, state_path_for
from PySide6.QtCore import QObject, Signal, Slot

from client import (
    ClientConfig, DownloadController, DownloadError, DownloadEvent, DownloadResult, FileMetadata, download,
    query_metadata, select_consistent_servers,
)
from desktop.chunk_map import ChunkTrace
from file_utils import build_chunks


def source_status(code: str, fallback: str) -> str:
    return {
        "FILE_NOT_FOUND": "Máy đang chạy, chưa có tệp",
        "SOURCE_UNREACHABLE": "Không kết nối được",
        "INVALID_METADATA": "Phản hồi không hợp lệ",
    }.get(code, fallback)


@dataclass(frozen=True, slots=True)
class ResumePreview:
    status: str
    verified: int = 0
    total: int = 0
    reason: str = ""



class MetadataWorker(QObject):
    status = Signal(str, str)
    finished = Signal(str, object)
    resume_state = Signal(object)

    def __init__(self, config: ClientConfig):
        super().__init__()
        self.config = config

    @Slot()
    def run(self):
        responses = []
        for endpoint in self.config.servers:
            try:
                responses.append(query_metadata(endpoint, self.config))
                self.status.emit(endpoint.name, "Đã kết nối")
            except DownloadError as exc:
                self.status.emit(endpoint.name, f"{source_status(exc.code, 'Lỗi kiểm tra nguồn')}: {exc}")
        try:
            metadata, selected = select_consistent_servers(responses)
            for endpoint, _ in responses:
                if endpoint not in selected:
                    self.status.emit(endpoint.name, "Khác phiên bản tệp")
            part = self.config.output.with_name(self.config.output.name + ".part")
            state = state_path_for(part)
            if state.exists():
                chunks = build_chunks(metadata.file_size, self.config.chunk_size)
                identity = CheckpointIdentity(metadata.filename, metadata.file_size,
                                              metadata.file_sha256, self.config.chunk_size)
                try:
                    verified = load_checkpoint(part, identity, chunks)
                except ResumeConflict as exc:
                    reason = {
                        "MISSING_FILES": "Thiếu tệp .part hoặc checkpoint",
                        "SIZE_MISMATCH": "Kích thước tệp .part không khớp metadata",
                        "INVALID_JSON": "Checkpoint bị hỏng hoặc không đọc được",
                        "UNSUPPORTED_VERSION": "Phiên bản checkpoint không được hỗ trợ",
                        "IDENTITY_MISMATCH": "Tệp nguồn hoặc kích thước chunk đã thay đổi",
                        "INVALID_CHUNKS": "Danh sách chunk trong checkpoint không hợp lệ",
                        "INVALID_ENTRY": "Một chunk trong checkpoint không hợp lệ",
                    }.get(exc.code, "Checkpoint không hợp lệ")
                    self.resume_state.emit(ResumePreview("conflict", reason=reason))
                else:
                    self.resume_state.emit(ResumePreview("valid", len(verified), len(chunks)))
            else:
                self.resume_state.emit(ResumePreview("none"))
            self.finished.emit(
                f"{len(selected)}/{len(self.config.servers)} máy chủ phù hợp · "
                f"{metadata.file_size:,} byte · SHA-256 {metadata.file_sha256}", None
            )
        except Exception as exc:
            part = self.config.output.with_name(self.config.output.name + ".part")
            if state_path_for(part).exists():
                self.resume_state.emit(ResumePreview("unavailable", reason=str(exc)))
            self.finished.emit(f"Không thể chọn nguồn tải: {exc}", exc)


class TransferProgress:
    def __init__(self, status):
        self.status = status
        self._lock = threading.Lock()
        self._latest: DownloadEvent | None = None
        self._bytes: dict[str, int] = defaultdict(int)
        self._chunks: dict[str, int] = defaultdict(int)
        self.trace = ChunkTrace()

    def event(self, event: DownloadEvent) -> None:
        self.trace.event(event)
        if event.kind == "chunk_start":
            return
        if event.kind == "chunk":
            with self._lock:
                self._latest = event
                self._bytes[event.server or ""] += event.bytes_delta
                self._chunks[event.server or ""] += 1
        else:
            self.status(event)

    def snapshot(self) -> tuple[DownloadEvent | None, dict[str, int], dict[str, int]]:
        with self._lock:
            latest = self._latest
            self._latest = None
            return latest, dict(self._bytes), dict(self._chunks)

    def reset(self) -> None:
        self.trace.reset()
        with self._lock:
            self._latest = None
            self._bytes.clear()
            self._chunks.clear()


class DownloadWorker(QObject):
    status = Signal(object)
    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, config: ClientConfig, controller: DownloadController,
                 resume: bool = False, *, overwrite: bool = False, expected: FileMetadata | None = None,
                 partial_dir: Path | None = None):
        super().__init__()
        self.config = config
        self.controller = controller
        self.resume = resume
        self.overwrite = overwrite
        self.expected = expected
        self.partial_dir = partial_dir
        self.progress = TransferProgress(self.status.emit)

    def snapshot(self):
        return self.progress.snapshot()

    def _recover_published(self) -> DownloadResult | None:
        expected, path = self.expected, self.config.output
        if expected is None or path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            digest = sha256()
            remaining = expected.file_size
            while block := stream.read(min(1_048_576, remaining + 1)):
                self.controller.check()
                remaining -= len(block)
                if remaining < 0:
                    return None
                digest.update(block)
        self.controller.check()
        if remaining or digest.hexdigest() != expected.file_sha256:
            return None
        return DownloadResult(path, expected.file_sha256, expected.file_size, {}, {}, {},
                              tuple(source.name for source in self.config.servers))
 
    @Slot()
    def run(self) -> None:
        try:
            result = self._recover_published()
            if result is None:
                result = download(self.config, event_callback=self.progress.event,
                                  controller=self.controller, resume=self.resume,
                                  save_checkpoint=True, overwrite=self.overwrite, expected=self.expected,
                                  partial_dir=self.partial_dir)
            self.finished.emit(result)
        except Exception as exc:
            self.failed.emit(exc)
