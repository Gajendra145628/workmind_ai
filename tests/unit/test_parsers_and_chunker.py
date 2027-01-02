from itertools import pairwise
from pathlib import Path

import pytest

from app.core.errors import DocumentParseError
from app.kb.chunker import Chunk, chunk_sections
from app.kb.parsers import ParsedSection, parse_document
from tests.fixtures.documents import make_docx, make_pdf


def _write(tmp_path: Path, name: str, content: bytes | str) -> Path:
    path = tmp_path / name
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    return path


# --- parsers ------------------------------------------------------------------------------------


def test_pdf_keeps_page_numbers(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "a.pdf", make_pdf(["Intro to Apollo", "", "Deployment uses Kubernetes"])
    )
    sections = parse_document(path, ".pdf")
    assert [(s.page, s.text) for s in sections] == [
        (1, "Intro to Apollo"),
        (3, "Deployment uses Kubernetes"),  # blank page 2 skipped, numbering preserved
    ]


def test_docx_groups_text_under_headings_and_reads_tables(tmp_path: Path) -> None:
    content = make_docx(
        [
            ("para", "Preamble text"),
            ("heading", "Architecture"),
            ("para", "We use FastAPI."),
            ("para", "And PostgreSQL."),
            ("heading", "Owners"),
            ("para", "Alice owns the API."),
        ],
        table=[["Component", "Owner"], ["API", "Alice"]],
    )
    sections = parse_document(_write(tmp_path, "a.docx", content), ".docx")
    by_section = {s.section: s.text for s in sections}
    assert by_section[None] == "Preamble text"
    assert by_section["Architecture"] == "We use FastAPI.\nAnd PostgreSQL."
    assert "Alice owns the API." in by_section["Owners"]
    assert "API | Alice" in by_section["Owners"]  # table rows land in the last section


def test_markdown_sections(tmp_path: Path) -> None:
    text = "Intro line\n\n# Setup\nInstall deps\n\n## Database ##\nUse Postgres 18\n"
    sections = parse_document(_write(tmp_path, "a.md", text), ".md")
    assert [(s.section, s.text) for s in sections] == [
        (None, "Intro line"),
        ("Setup", "Install deps"),
        ("Database", "Use Postgres 18"),
    ]


def test_text_file(tmp_path: Path) -> None:
    sections = parse_document(_write(tmp_path, "a.txt", "\ufeffHello world\n"), ".txt")
    assert sections == [ParsedSection(text="Hello world")]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("empty.txt", "   \n\n ", "no extractable text"),
        ("bad.txt", b"\xff\xfe\xfa not utf8", "UTF-8"),
        ("bad.pdf", b"%PDF-1.4 this is not really a pdf", "Could not read PDF"),
        ("bad.docx", b"PK\x03\x04 not a real zip", "Could not read DOCX"),
        ("image.pdf", make_pdf([""]), "no extractable text"),
    ],
)
def test_unparseable_documents(
    tmp_path: Path, name: str, content: bytes | str, message: str
) -> None:
    path = _write(tmp_path, name, content)
    with pytest.raises(DocumentParseError, match=message):
        parse_document(path, path.suffix)


# --- chunker ------------------------------------------------------------------------------------


def test_short_section_is_one_chunk_with_its_source() -> None:
    chunks = chunk_sections([ParsedSection("Small text", page=2, section="Intro")])
    assert chunks == [Chunk(index=0, text="Small text", page=2, section="Intro")]


def test_long_text_is_split_within_size_with_overlap() -> None:
    words = [f"word{i}" for i in range(400)]
    chunks = chunk_sections([ParsedSection(" ".join(words))], size=200, overlap=50)
    assert len(chunks) > 1
    assert all(len(c.text) <= 200 for c in chunks)
    for previous, current in pairwise(chunks):
        last_word = previous.text.split()[-1]
        assert last_word in current.text  # the boundary is covered by the next chunk
    joined = " ".join(c.text for c in chunks)
    assert all(word in joined for word in words)  # nothing is lost


def test_paragraphs_are_packed_and_never_cross_sections() -> None:
    sections = [
        ParsedSection("Para one.\n\nPara two.", section="A"),
        ParsedSection("Para three.", section="B"),
    ]
    chunks = chunk_sections(sections, size=200, overlap=20)
    assert [(c.index, c.section, c.text) for c in chunks] == [
        (0, "A", "Para one.\n\nPara two."),
        (1, "B", "Para three."),
    ]


def test_whitespace_is_normalised() -> None:
    chunks = chunk_sections([ParsedSection("spread   over\nlines\tand tabs")])
    assert chunks[0].text == "spread over lines and tabs"


@pytest.mark.parametrize(("size", "overlap"), [(100, 100), (100, -1)])
def test_invalid_chunk_settings(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="overlap"):
        chunk_sections([ParsedSection("x")], size=size, overlap=overlap)
