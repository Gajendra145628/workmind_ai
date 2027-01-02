"""Upload validation and local file storage.

Stored files are named by a random UUID, never by the user's filename, so a crafted name
(e.g. "../../etc/passwd") cannot escape the uploads directory.
"""

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePath

from app.core.errors import FileTooLargeError, UnsupportedFileError

SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")
PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"  # .docx files are zip archives
FILENAME_MAX_LENGTH = 255


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    extension: str
    content: bytes
    checksum: str


def validate_upload(filename: str, content: bytes, max_bytes: int) -> ValidatedUpload:
    """Check name, size and that the bytes really are the claimed type."""
    portable_name = filename.replace("\\", "/").replace("\x00", "")
    safe_name = PurePath(portable_name).name.strip()[:FILENAME_MAX_LENGTH]
    extension = PurePath(safe_name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(SUPPORTED_EXTENSIONS)
        raise UnsupportedFileError(f"Unsupported file type {extension!r}; allowed: {allowed}")
    if not content:
        raise UnsupportedFileError("The file is empty")
    if len(content) > max_bytes:
        raise FileTooLargeError(f"File exceeds the {max_bytes // (1024 * 1024)} MB limit")
    _check_content_matches(extension, content)
    checksum = hashlib.sha256(content).hexdigest()
    return ValidatedUpload(safe_name, extension, content, checksum)


def _check_content_matches(extension: str, content: bytes) -> None:
    if extension == ".pdf" and not content.startswith(PDF_MAGIC):
        raise UnsupportedFileError("The file is not a valid PDF")
    if extension == ".docx" and not content.startswith(ZIP_MAGIC):
        raise UnsupportedFileError("The file is not a valid DOCX")
    if extension in (".txt", ".md"):
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UnsupportedFileError("Text files must be UTF-8 encoded") from exc


class LocalFileStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, project_id: int, extension: str, content: bytes) -> str:
        """Store the bytes and return the path relative to the store root."""
        relative = Path(f"project_{project_id}") / f"{uuid.uuid4().hex}{extension}"
        target = self._root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return relative.as_posix()

    def path_for(self, relative: str) -> Path:
        return self._root / relative

    def delete(self, relative: str) -> None:
        self.path_for(relative).unlink(missing_ok=True)
