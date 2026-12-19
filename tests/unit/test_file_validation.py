import hashlib
from pathlib import Path

import pytest

from app.core.errors import FileTooLargeError, UnsupportedFileError
from app.kb.file_store import LocalFileStore, validate_upload
from tests.fixtures.documents import make_docx, make_pdf

LIMIT = 1024


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("notes.md", b"# Hi"),
        ("notes.TXT", b"plain"),
        ("spec.pdf", make_pdf(["x"])),
        ("spec.docx", make_docx([("para", "x")])),
    ],
)
def test_supported_files_pass(filename: str, content: bytes) -> None:
    upload = validate_upload(filename, content, max_bytes=10 * LIMIT * LIMIT)
    assert upload.extension == filename[filename.rfind(".") :].lower()
    assert upload.checksum == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize(
    ("filename", "content", "error"),
    [
        ("virus.exe", b"MZ...", UnsupportedFileError),
        ("noextension", b"text", UnsupportedFileError),
        ("empty.txt", b"", UnsupportedFileError),
        ("fake.pdf", b"just text pretending", UnsupportedFileError),
        ("fake.docx", b"%PDF-1.4", UnsupportedFileError),
        ("latin1.txt", "café".encode("latin-1"), UnsupportedFileError),
        ("big.txt", b"x" * (LIMIT + 1), FileTooLargeError),
    ],
)
def test_invalid_files_are_rejected(filename: str, content: bytes, error: type[Exception]) -> None:
    with pytest.raises(error):
        validate_upload(filename, content, max_bytes=LIMIT)


@pytest.mark.parametrize(
    "hostile", ["../../etc/evil.txt", "..\\..\\windows\\evil.txt", "/abs/path/evil.txt"]
)
def test_path_components_are_stripped_from_filenames(hostile: str) -> None:
    assert validate_upload(hostile, b"x", max_bytes=LIMIT).filename == "evil.txt"


def test_file_store_uses_random_names_inside_root(tmp_path: Path) -> None:
    store = LocalFileStore(tmp_path)
    relative = store.save(5, ".txt", b"hello")
    assert relative.startswith("project_5/") and relative.endswith(".txt")
    assert store.path_for(relative).read_bytes() == b"hello"
    store.delete(relative)
    assert not store.path_for(relative).exists()
    store.delete(relative)  # deleting twice is harmless
