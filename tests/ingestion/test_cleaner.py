import pytest

from app.core.config import DEFAULT_SYMBOL_RULES, SymbolRule
from app.ingestion.cleaner import (
    apply_symbol_rules,
    clean_document,
    collapse_whitespace,
    drop_blank_pages,
    drop_repeated_lines,
    join_hyphenated_lines,
    normalise_unicode,
)
from app.ingestion.models import PageRecord


def make_page(number: int, text: str, tables: list[str] | None = None) -> PageRecord:
    return PageRecord(
        doc_id="doc",
        filename="doc.pdf",
        title="Doc",
        page_number=number,
        text=text,
        tables=tables or [],
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("beneﬁt ﬂow", "benefit flow"),
        ("a b", "a b"),
        ("non‑financial", "non-financial"),
        ("₹500 “free”", "₹500 “free”"),
        ("5½%", "5 1⁄2%"),
        ("₹500¹", "₹500 1"),
    ],
)
def test_normalise_unicode(raw: str, expected: str) -> None:
    assert normalise_unicode(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("`5,500 half - yearly", "₹5,500 half - yearly"),
        ("below `6 crore but above `2.25 crore", "below ₹6 crore but above ₹2.25 crore"),
        ("run `code` here", "run `code` here"),
    ],
)
def test_default_symbol_rule_fixes_only_backticks_before_amounts(raw: str, expected: str) -> None:
    assert apply_symbol_rules(raw, DEFAULT_SYMBOL_RULES) == expected


def test_symbol_rules_are_configurable() -> None:
    rules = [SymbolRule(pattern=r"Rs\.?\s*(?=\d)", replacement="₹")]
    assert apply_symbol_rules("Rs. 100 and `5", rules) == "₹100 and `5"
    assert apply_symbol_rules("`5", []) == "`5"


def test_drop_repeated_lines_removes_header_and_changing_page_number() -> None:
    texts = [f"As on May 1\n \n{n}\nBody {word}" for n, word in enumerate(["a", "b", "c"], 1)]
    result = drop_repeated_lines(texts, threshold=0.6, edge_lines=3)
    assert [text.strip() for text in result] == ["Body a", "Body b", "Body c"]


def test_drop_repeated_lines_matches_spaced_out_page_footer() -> None:
    texts = ["P a g e 1 | 2\nFirst", "P a g e 2 | 2\nSecond"]
    assert drop_repeated_lines(texts, threshold=0.6, edge_lines=3) == ["First", "Second"]


def test_drop_repeated_lines_matches_bold_headers_marked_as_headings() -> None:
    texts = ["## P a g e 1 | 2\nFirst", "## P a g e 2 | 2\nSecond"]
    assert drop_repeated_lines(texts, threshold=0.6, edge_lines=3) == ["First", "Second"]


def test_drop_repeated_lines_keeps_repeats_in_the_page_body() -> None:
    texts = ["a1\na2\nComplimentary\na3\na4", "b1\nb2\nComplimentary\nb3\nb4"]
    assert drop_repeated_lines(texts, threshold=0.6, edge_lines=2) == texts


def test_drop_repeated_lines_keeps_lines_that_differ_only_by_amount() -> None:
    texts = ["Annual fee ₹500", "Annual fee ₹900"]
    assert drop_repeated_lines(texts, threshold=0.6, edge_lines=3) == texts


def test_drop_repeated_lines_does_not_treat_phone_numbers_as_page_numbers() -> None:
    texts = ["P a g e 1 | 2\nFirst", "P a g e 2 | 2\n1800 1234 / 1800 2100\n90226 90226"]
    result = drop_repeated_lines(texts, threshold=0.6, edge_lines=3)
    assert result == ["First", "1800 1234 / 1800 2100\n90226 90226"]


def test_drop_repeated_lines_respects_threshold_and_ignores_blank_pages() -> None:
    texts = ["Header\na", "Header\nb", "c", " \n"]
    assert drop_repeated_lines(texts, threshold=0.6, edge_lines=3) == ["a", "b", "c", " \n"]
    assert drop_repeated_lines(texts, threshold=0.7, edge_lines=3) == texts


def test_drop_repeated_lines_leaves_single_page_document_alone() -> None:
    assert drop_repeated_lines(["Title\nBody"], threshold=0.6, edge_lines=3) == ["Title\nBody"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Co-\nbranded card", "Co-branded card"),
        ("D- \n  Remit", "D-Remit"),
        ("₹500/-\nper year", "₹500/-\nper year"),
        ("Tier -\nII", "Tier -\nII"),
        ("end-\n\nNew paragraph", "end-\n\nNew paragraph"),
    ],
)
def test_join_hyphenated_lines(raw: str, expected: str) -> None:
    assert join_hyphenated_lines(raw) == expected


def test_collapse_whitespace_keeps_paragraph_breaks() -> None:
    assert collapse_whitespace("  a   b\t c \n \n  \n\n d\ne  ") == "a b c\n\nd\ne"


def test_drop_blank_pages_keeps_table_only_pages_and_page_numbers() -> None:
    pages = [make_page(1, " \n"), make_page(2, "", ["Fee: ₹5"]), make_page(3, "text")]
    assert [page.page_number for page in drop_blank_pages(pages)] == [2, 3]


def test_clean_document_runs_all_steps() -> None:
    pages = [
        make_page(1, "P a g e 1 | 3\nCo-\nbranded  ﬁrst", ["Fee:  `5,500"]),
        make_page(2, "P a g e 2 | 3\nSecond"),
        make_page(3, "P a g e 3 | 3\n "),
    ]
    result = clean_document(
        pages, symbol_rules=DEFAULT_SYMBOL_RULES, repeated_line_threshold=0.6, edge_lines=3
    )
    assert [(page.page_number, page.text) for page in result] == [
        (1, "Co-branded first"),
        (2, "Second"),
    ]
    assert result[0].tables == ["Fee: ₹5,500"]
    assert pages[0].tables == ["Fee:  `5,500"]
