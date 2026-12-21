from datetime import date

import pytest

from app.ingestion.chunker import chunk_document, split_text
from app.ingestion.models import Chunk, PageRecord, SourceInfo

SOURCE = SourceInfo(
    title="Card Terms",
    doc_code="A-CC-TNC",
    publisher="Bank A",
    doc_type="tnc",
    department="cards",
    access_level="internal",
    version="2.1",
    effective_date=date(2026, 10, 1),
    source="test",
)


def make_page(number: int, text: str = "", tables: list[str] | None = None) -> PageRecord:
    return PageRecord(
        doc_id="terms",
        filename="terms.pdf",
        title=SOURCE.title,
        page_number=number,
        text=text,
        tables=tables or [],
    )


def chunk(*pages: PageRecord) -> list[Chunk]:
    return chunk_document(pages, SOURCE, target_chars=100, max_chars=140, overlap_chars=30)


def numbered_sentences(count: int) -> str:
    return " ".join(f"Sentence number {n} ends here." for n in range(count))


def test_sections_split_at_headings_and_heading_goes_to_metadata() -> None:
    chunks = chunk(make_page(1, "Preamble.\n## INTEREST\nRate is 2%.\n## FEES\nFee is ₹5."))
    assert [(c.section, c.text) for c in chunks] == [
        ("", "Preamble."),
        ("INTEREST", "Rate is 2%."),
        ("FEES", "Fee is ₹5."),
    ]


def test_section_crossing_pages_gives_a_page_range() -> None:
    chunks = chunk(make_page(2, "## FEES\nThe fee is"), make_page(3, "₹5 per use.\n## TAX\nGST."))
    assert [(c.section, c.page_start, c.page_end) for c in chunks] == [
        ("FEES", 2, 3),
        ("TAX", 3, 3),
    ]
    assert chunks[0].text == "The fee is\n₹5 per use."


def test_page_range_covers_only_the_pages_in_each_split_chunk() -> None:
    chunks = chunk(make_page(1, numbered_sentences(8)), make_page(2, numbered_sentences(8)))
    assert (chunks[0].page_start, chunks[0].page_end) == (1, 1)
    assert (chunks[-1].page_start, chunks[-1].page_end) == (2, 2)


def test_heading_without_body_joins_the_next_heading() -> None:
    chunks = chunk(make_page(1, "## IMPORTANT\n\n## AGREEMENT\nBody."))
    assert [(c.section, c.text) for c in chunks] == [("IMPORTANT > AGREEMENT", "Body.")]


def test_lone_list_marker_is_joined_to_the_heading_it_numbers() -> None:
    chunks = chunk(make_page(1, "## A. Charges\ni.\n## Savings\nNo change."))
    assert [(c.section, c.text) for c in chunks] == [("A. Charges > i. Savings", "No change.")]


def test_final_heading_without_body_is_not_lost() -> None:
    chunks = chunk(make_page(1, "Body."), make_page(2, "## With effect from 01.08.2024"))
    assert (chunks[-1].text, chunks[-1].page_start) == ("With effect from 01.08.2024", 2)


@pytest.mark.parametrize("text", [numbered_sentences(40), "x" * 1000, "word " * 200, "a\nb" * 300])
def test_split_text_respects_maximum_and_loses_nothing(text: str) -> None:
    spans = split_text(text, target_chars=100, max_chars=140, overlap_chars=30)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    assert all(0 < end - start <= 140 for start, end in spans)
    for (start, end), (next_start, _) in zip(spans, spans[1:], strict=False):
        assert start < next_start <= end  # moves forward, with no gap
        assert end - next_start <= 30


@pytest.mark.parametrize(
    ("better", "worse"), [("\n\n", "\n(ii) "), ("\n(ii) ", ". "), (". ", "\n"), ("\n", " ")]
)
def test_split_prefers_the_better_boundary_even_if_further_from_target(
    better: str, worse: str
) -> None:
    text = "a" * 60 + better + "B" * 35 + worse + "C" * 200
    end = split_text(text, target_chars=100, max_chars=140, overlap_chars=30)[0][1]
    assert 60 < end <= 60 + len(better)


def test_split_does_not_break_after_an_abbreviation_before_an_amount() -> None:
    text = "a " * 45 + "pay Rs. 500 now. Then " + "b " * 60
    end = split_text(text, target_chars=100, max_chars=140, overlap_chars=30)[0][1]
    assert text[:end].endswith("now. ")


def test_overlap_stays_inside_a_section() -> None:
    chunks = chunk(make_page(1, f"## ONE\n{numbered_sentences(8)}\n## TWO\nShort body."))
    first = [c for c in chunks if c.section == "ONE"]
    assert len(first) > 1
    assert first[1].text.split(". ")[0] in first[0].text
    assert chunks[-1].text == "Short body."


def test_table_rows_are_grouped_by_label_and_never_split() -> None:
    long_row = "Card: " + "benefit " * 30
    rows = ["a) Fees | ATM · ₹5", "a) Fees | POS · ₹6", "b) Other | Swift · ₹7", long_row.strip()]
    chunks = chunk(make_page(4, "Text.", rows))
    tables = [c for c in chunks if c.chunk_type == "table"]
    assert [(c.section, c.text) for c in tables] == [
        ("a) Fees", "ATM · ₹5\nPOS · ₹6"),
        ("b) Other", "Swift · ₹7"),
        ("", long_row.strip()),
    ]
    assert {c.page_start for c in tables} == {4}


def test_large_table_group_is_packed_by_whole_rows() -> None:
    rows = [f"Fees | Service number {n} · ₹{n}00" for n in range(10)]
    chunks = chunk(make_page(1, "", rows))
    assert len(chunks) > 1
    assert all(len(c.text) <= 100 and c.section == "Fees" for c in chunks)
    assert [f"Fees | {row}" for c in chunks for row in c.text.split("\n")] == rows


def test_embedding_text_has_title_and_section_but_text_does_not() -> None:
    (result,) = chunk(make_page(1, "", ["a) Fees | ATM · ₹5"]))
    assert result.embedding_text == "Card Terms\na) Fees\nATM · ₹5"
    assert result.text == "ATM · ₹5"


def test_every_chunk_carries_the_document_metadata() -> None:
    chunks = chunk(make_page(1, "## Fees\nSee the table.", ["Fees | ATM · ₹5"]))
    assert {c.chunk_type for c in chunks} == {"text", "table"}
    for c in chunks:
        assert (c.doc_code, c.publisher, c.doc_type, c.department) == (
            "A-CC-TNC",
            "Bank A",
            "tnc",
            "cards",
        )
        assert (c.access_level, c.version, c.effective_date) == (
            "internal",
            "2.1",
            date(2026, 10, 1),
        )


def test_chunk_ids_are_unique_and_repeatable_and_follow_the_content() -> None:
    page = make_page(1, "## A\nSame.\n## B\nSame.")
    ids = [c.chunk_id for c in chunk(page)]
    assert len(set(ids)) == 2
    assert ids == [c.chunk_id for c in chunk(page)]
    assert ids[0] != chunk(make_page(1, "## A\nChanged."))[0].chunk_id


def test_no_pages_gives_no_chunks() -> None:
    assert chunk() == []
