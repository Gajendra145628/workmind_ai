"""Split parsed sections into overlapping chunks small enough to embed and cite.

Chunks never cross a section/page boundary, so every chunk has one precise source reference.
Within a section, paragraphs are packed together up to CHUNK_SIZE characters; a paragraph that
is itself too long is cut into windows. Consecutive chunks share CHUNK_OVERLAP characters so a
sentence split at a boundary is still retrievable from either side.
"""

import re
from dataclasses import dataclass

from app.kb.parsers import ParsedSection

CHUNK_SIZE = 800
CHUNK_OVERLAP = 150
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    page: int | None
    section: str | None


def chunk_sections(
    sections: list[ParsedSection], size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("overlap must be >= 0 and smaller than size")
    chunks: list[Chunk] = []
    for section in sections:
        for text in _split_text(section.text, size, overlap):
            chunks.append(Chunk(len(chunks), text, section.page, section.section))
    return chunks


def _split_text(text: str, size: int, overlap: int) -> list[str]:
    pieces: list[str] = []
    for paragraph in PARAGRAPH_BREAK.split(text):
        paragraph = " ".join(paragraph.split())
        if paragraph:
            pieces.extend(_windows(paragraph, size, overlap))
    return _pack(pieces, size, overlap)


def _windows(paragraph: str, size: int, overlap: int) -> list[str]:
    """Cut an over-long paragraph into windows, preferring to break at a space."""
    windows: list[str] = []
    start = 0
    while len(paragraph) - start > size:
        end = paragraph.rfind(" ", start + size // 2, start + size)
        end = end if end != -1 else start + size
        windows.append(paragraph[start:end].strip())
        start = max(end - overlap, start + 1)
    windows.append(paragraph[start:].strip())
    return [w for w in windows if w]


def _pack(pieces: list[str], size: int, overlap: int) -> list[str]:
    """Merge short pieces into chunks of up to `size`, carrying an overlap tail forward."""
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
            continue
        if current:
            chunks.append(current)
        current = _with_overlap(current, piece, size, overlap)
    if current:
        chunks.append(current)
    return chunks


def _with_overlap(previous: str, piece: str, size: int, overlap: int) -> str:
    tail = previous[-overlap:].lstrip() if previous and overlap else ""
    combined = f"{tail} {piece}" if tail else piece
    return combined if len(combined) <= size else piece
