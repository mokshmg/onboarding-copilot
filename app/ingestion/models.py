import datetime
from typing import Literal

from pydantic import BaseModel, Field

# Prefix the loader puts on heading lines so the chunker can find them.
HEADING_MARK = "## "

ChunkType = Literal["text", "table"]


class SourceInfo(BaseModel):
    """Document metadata from the sources CSV."""

    title: str = Field(min_length=1)
    publisher: str
    doc_type: str
    source_url: str
    date: datetime.date | None = None


class PageRecord(BaseModel):
    """Text and tables extracted from one page of a source document."""

    doc_id: str
    filename: str
    title: str
    page_number: int = Field(ge=1)
    text: str
    tables: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    """One searchable piece of a document, with what a citation needs."""

    chunk_id: str
    doc_id: str
    filename: str
    title: str
    publisher: str
    doc_type: str
    date: datetime.date | None
    source_url: str
    section: str
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    chunk_type: ChunkType
    text: str
    embedding_text: str
