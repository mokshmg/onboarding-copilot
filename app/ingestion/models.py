from pydantic import BaseModel, Field

# Prefix the loader puts on heading lines so the chunker can find them.
HEADING_MARK = "## "


class PageRecord(BaseModel):
    """Text and tables extracted from one page of a source document."""

    doc_id: str
    filename: str
    title: str
    page_number: int = Field(ge=1)
    text: str
    tables: list[str] = Field(default_factory=list)
