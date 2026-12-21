import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Prefix the loader puts on heading lines so the chunker can find them.
HEADING_MARK = "## "

ChunkType = Literal["text", "table"]
AccessLevel = Literal["public", "internal"]


class SourceInfo(BaseModel):
    """Document metadata from the sources CSV (one row, without the filename)."""

    # An unknown column is most likely a typo, so reject it instead of ignoring it.
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    doc_code: str = Field(min_length=1)
    publisher: str
    doc_type: str
    department: str
    access_level: AccessLevel
    version: str = Field(min_length=1)  # a label such as "2026.2", not a number
    effective_date: datetime.date
    source: str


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
    doc_code: str
    publisher: str
    doc_type: str
    department: str
    access_level: AccessLevel
    version: str
    effective_date: datetime.date
    section: str
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    chunk_type: ChunkType
    text: str
    embedding_text: str
