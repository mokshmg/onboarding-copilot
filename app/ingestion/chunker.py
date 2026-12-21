"""Split cleaned pages into section-aware chunks that carry citation metadata."""

import hashlib
import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import groupby

from app.ingestion.models import HEADING_MARK, Chunk, ChunkType, PageRecord, SourceInfo
from app.ingestion.tables import split_section

# Places to cut a long section, best first. Sentences come before lines because a line
# break in a PDF usually falls in the middle of a sentence.
_BOUNDARIES = [
    re.compile(r"\n\n"),  # paragraph
    re.compile(r"\n(?=\(?(?:\d{1,2}|[a-z]|[ivx]+)[.)]\s)"),  # clause: "1. ", "a) ", "(ii) "
    re.compile(r"[.;?!][\"”')]*\s+(?=[A-Z“\"'(•])"),  # sentence
    re.compile(r"\n"),  # line
    re.compile(r"\s"),  # word
]
# A list marker alone on its line, e.g. "i." printed apart from the heading it numbers.
_LONE_MARKER = re.compile(r"\(?(?:\d{1,2}|[a-z]|[ivx]+)[.)]")


@dataclass
class _Section:
    """Consecutive lines under one heading, each with the page it came from."""

    heading: str
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class _Piece:
    """Chunk content before document metadata is attached."""

    chunk_type: ChunkType
    section: str
    text: str
    page_start: int
    page_end: int


def chunk_document(
    pages: Sequence[PageRecord],
    source: SourceInfo,
    *,
    target_chars: int,
    max_chars: int,
    overlap_chars: int,
) -> list[Chunk]:
    """Chunk all cleaned pages of ONE document: text chunks first, then table chunks."""
    if not pages:
        return []
    pieces = [
        *_text_pieces(pages, target_chars, max_chars, overlap_chars),
        *_table_pieces(pages, target_chars),
    ]
    return [_to_chunk(piece, index, pages[0], source) for index, piece in enumerate(pieces)]


def split_text(
    text: str, *, target_chars: int, max_chars: int, overlap_chars: int
) -> list[tuple[int, int]]:
    """Return (start, end) spans of at most `max_chars`, cut at the best boundary available."""
    spans = []
    start = 0
    while len(text) - start > max_chars:
        # Stop short of the end so the last chunk is never just a few characters.
        latest = min(start + max_chars, len(text) - overlap_chars)
        end = _best_cut(text, start + target_chars // 2, start + target_chars, latest)
        spans.append((start, end))
        start = _overlap_start(text, end, overlap_chars)
    spans.append((start, len(text)))
    return spans


def _best_cut(text: str, earliest: int, target: int, latest: int) -> int:
    """Return the cut nearest the target, using the best kind of boundary in the window."""
    for boundary in _BOUNDARIES:
        cuts = [m.end() for m in boundary.finditer(text, earliest, latest)]
        if cuts:
            return min(cuts, key=lambda cut: abs(cut - target))
    return latest


def _overlap_start(text: str, end: int, overlap_chars: int) -> int:
    """Return where the next chunk starts: up to `overlap_chars` back, at a clean boundary."""
    for boundary in _BOUNDARIES:
        match = boundary.search(text, end - overlap_chars, end)
        if match and match.end() < end:
            return match.end()
    return end


def _text_pieces(
    pages: Sequence[PageRecord], target_chars: int, max_chars: int, overlap_chars: int
) -> Iterator[_Piece]:
    for section in _split_sections(pages):
        text = "\n".join(section.lines)
        line_starts = [0]
        for line in section.lines[:-1]:
            line_starts.append(line_starts[-1] + len(line) + 1)
        for start, end in split_text(
            text, target_chars=target_chars, max_chars=max_chars, overlap_chars=overlap_chars
        ):
            content = text[start:end].strip()
            if not content:
                continue
            first = text.index(content, start)
            last = first + len(content) - 1
            yield _Piece(
                chunk_type="text",
                section=section.heading,
                text=content,
                page_start=section.pages[bisect_right(line_starts, first) - 1],
                page_end=section.pages[bisect_right(line_starts, last) - 1],
            )


def _split_sections(pages: Sequence[PageRecord]) -> list[_Section]:
    """Group lines by heading across pages; headings with no body join the next heading."""
    sections = [_Section("")]
    heading_page = 0
    for page in pages:
        for line in page.text.split("\n") if page.text else []:
            current = sections[-1]
            if not line.startswith(HEADING_MARK):
                current.lines.append(line)
                current.pages.append(page.page_number)
                continue
            heading = line.removeprefix(HEADING_MARK)
            heading_page = page.page_number
            body = "\n".join(current.lines).strip()
            if _LONE_MARKER.fullmatch(body):
                heading, body = f"{body} {heading}", ""
            if body:
                sections.append(_Section(heading))
            else:
                parts = [part for part in (current.heading, heading) if part]
                sections[-1] = _Section(" > ".join(parts))
    last = sections[-1]
    if not any(text.strip() for text in last.lines):
        # Nothing follows the final heading, so keep the heading itself as the text.
        if not last.heading:
            return sections[:-1]
        sections[-1] = _Section(last.heading, [last.heading], [heading_page])
    return sections


def _table_pieces(pages: Sequence[PageRecord], target_chars: int) -> Iterator[_Piece]:
    """Group neighbouring rows with the same label, never splitting a row."""
    for page in pages:
        rows = [split_section(row) for row in page.tables]
        for section, group in groupby(rows, key=lambda row: row[0]):
            for text in _pack_rows([content for _, content in group], target_chars):
                yield _Piece("table", section, text, page.page_number, page.page_number)


def _pack_rows(rows: list[str], target_chars: int) -> Iterator[str]:
    """Join whole rows up to the target size; a longer single row stays on its own."""
    packed: list[str] = []
    for row in rows:
        if packed and len("\n".join([*packed, row])) > target_chars:
            yield "\n".join(packed)
            packed = []
        packed.append(row)
    if packed:
        yield "\n".join(packed)


def _to_chunk(piece: _Piece, index: int, page: PageRecord, source: SourceInfo) -> Chunk:
    embedding_text = "\n".join(part for part in (page.title, piece.section, piece.text) if part)
    digest = hashlib.sha256(embedding_text.encode("utf-8")).hexdigest()[:8]
    return Chunk(
        chunk_id=f"{page.doc_id}-{index:04d}-{digest}",
        doc_id=page.doc_id,
        filename=page.filename,
        title=page.title,
        doc_code=source.doc_code,
        publisher=source.publisher,
        doc_type=source.doc_type,
        department=source.department,
        access_level=source.access_level,
        version=source.version,
        effective_date=source.effective_date,
        section=piece.section,
        page_start=piece.page_start,
        page_end=piece.page_end,
        chunk_type=piece.chunk_type,
        text=piece.text,
        embedding_text=embedding_text,
    )
