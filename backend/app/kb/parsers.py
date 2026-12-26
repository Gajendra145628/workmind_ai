"""Extract text from supported document formats, keeping page / section information."""

import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.errors import DocumentParseError

MARKDOWN_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
SECTION_MAX_LENGTH = 300
NUL = "\x00"  # some PDFs and text files contain it, but PostgreSQL can't store it


@dataclass(frozen=True)
class ParsedSection:
    """A run of text that shares one location in the source (a PDF page or a heading)."""

    text: str
    page: int | None = None
    section: str | None = None


class DocumentParser(Protocol):
    def parse(self, path: Path) -> list[ParsedSection]: ...


class PdfParser:
    def parse(self, path: Path) -> list[ParsedSection]:
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                raise DocumentParseError("Encrypted PDFs are not supported")
            pages = [page.extract_text() or "" for page in reader.pages]
        except PdfReadError as exc:
            raise DocumentParseError(f"Could not read PDF: {exc}") from exc
        return [
            ParsedSection(text=text.strip(), page=number)
            for number, text in enumerate(pages, start=1)
            if text.strip()
        ]


class DocxParser:
    """Paragraphs grouped under the most recent heading; table rows become lines of text."""

    def parse(self, path: Path) -> list[ParsedSection]:
        try:
            document = docx.Document(str(path))
        except Exception as exc:  # python-docx raises several unrelated types for bad files
            raise DocumentParseError(f"Could not read DOCX: {exc}") from exc
        builder = _SectionBuilder()
        for paragraph in document.paragraphs:
            if paragraph.style is not None and paragraph.style.name.startswith("Heading"):
                builder.start_section(paragraph.text)
            else:
                builder.add_line(paragraph.text)
        for table in document.tables:
            for row in table.rows:
                builder.add_line(" | ".join(cell.text.strip() for cell in row.cells))
        return builder.sections()


class MarkdownParser:
    def parse(self, path: Path) -> list[ParsedSection]:
        builder = _SectionBuilder()
        for line in _read_utf8(path).splitlines():
            heading = MARKDOWN_HEADING.match(line)
            if heading:
                builder.start_section(heading.group(2))
            else:
                builder.add_line(line)
        return builder.sections()


class TextParser:
    def parse(self, path: Path) -> list[ParsedSection]:
        text = _read_utf8(path).strip()
        return [ParsedSection(text=text)] if text else []


PARSERS: dict[str, DocumentParser] = {
    ".pdf": PdfParser(),
    ".docx": DocxParser(),
    ".md": MarkdownParser(),
    ".txt": TextParser(),
}


def parse_document(path: Path, extension: str) -> list[ParsedSection]:
    """Parse a stored file. Raises DocumentParseError if nothing usable is extracted."""
    parser = PARSERS.get(extension)
    if parser is None:
        raise DocumentParseError(f"No parser for {extension} files")
    cleaned = [_without_nul(section) for section in parser.parse(path)]
    sections = [section for section in cleaned if section.text]
    if not sections:
        raise DocumentParseError("The document contains no extractable text")
    return sections


def _without_nul(section: ParsedSection) -> ParsedSection:
    heading = section.section.replace(NUL, "") if section.section else None
    return replace(section, text=section.text.replace(NUL, "").strip(), section=heading)


class _SectionBuilder:
    """Accumulates lines under the current heading for heading-structured formats."""

    def __init__(self) -> None:
        self._sections: list[ParsedSection] = []
        self._heading: str | None = None
        self._lines: list[str] = []

    def start_section(self, heading: str) -> None:
        self._flush()
        self._heading = heading.strip()[:SECTION_MAX_LENGTH] or None

    def add_line(self, line: str) -> None:
        self._lines.append(line)

    def sections(self) -> list[ParsedSection]:
        self._flush()
        return self._sections

    def _flush(self) -> None:
        text = "\n".join(self._lines).strip()
        if text:
            self._sections.append(ParsedSection(text=text, section=self._heading))
        self._lines = []


def _read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError("Text files must be UTF-8 encoded") from exc
