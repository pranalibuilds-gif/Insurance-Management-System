from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from werkzeug.utils import secure_filename

from app.utils.errors import NotFoundError, UnprocessableEntityError

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

_ALLOWED_FILE_TYPES = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}


class StorageProvider(ABC):
    @abstractmethod
    def save(
        self, file_stream: BinaryIO, filename: str, content_type: str
    ) -> str:
        raise NotImplementedError

    @abstractmethod
    def open(self, stored_path: str) -> BinaryIO:
        raise NotImplementedError

    @abstractmethod
    def delete(self, stored_path: str) -> None:
        raise NotImplementedError


class LocalDiskStorageProvider(StorageProvider):
    def __init__(self, upload_dir: str | Path):
        self.upload_dir = Path(upload_dir).resolve()
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def save(
        self, file_stream: BinaryIO, filename: str, content_type: str
    ) -> str:
        safe_name = secure_filename(filename)
        extension = Path(safe_name).suffix.lower()
        allowed_type = _ALLOWED_FILE_TYPES.get(extension)
        declared_type = (content_type or "").split(";", 1)[0].strip().lower()
        if not safe_name or allowed_type is None:
            raise UnprocessableEntityError(
                "Only PDF, JPEG, and PNG documents are allowed."
            )
        if declared_type != allowed_type[0]:
            raise UnprocessableEntityError(
                "The file extension and declared MIME type do not match."
            )

        payload = file_stream.read(MAX_FILE_SIZE_BYTES + 1)
        if len(payload) > MAX_FILE_SIZE_BYTES:
            raise UnprocessableEntityError(
                "Document files must not exceed 10 MiB."
            )
        if not payload.startswith(allowed_type[1]):
            raise UnprocessableEntityError(
                "The file contents do not match the permitted file type."
            )

        stored_path = f"{uuid4()}{extension}"
        destination = self._resolve_path(stored_path)
        with destination.open("xb") as destination_file:
            destination_file.write(payload)
        return stored_path

    def open(self, stored_path: str) -> BinaryIO:
        path = self._resolve_path(stored_path)
        try:
            return path.open("rb")
        except FileNotFoundError as error:
            raise NotFoundError("The stored document file was not found.") from error

    def delete(self, stored_path: str) -> None:
        path = self._resolve_path(stored_path)
        path.unlink(missing_ok=True)

    def _resolve_path(self, stored_path: str) -> Path:
        candidate_name = Path(stored_path)
        if (
            candidate_name.name != stored_path
            or "/" in stored_path
            or "\\" in stored_path
            or stored_path in ("", ".", "..")
        ):
            raise NotFoundError("The stored document path is invalid.")
        candidate = (self.upload_dir / candidate_name).resolve()
        if candidate.parent != self.upload_dir:
            raise NotFoundError("The stored document path is invalid.")
        return candidate
