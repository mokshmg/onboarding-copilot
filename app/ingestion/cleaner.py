"""Clean page records. Every function is pure: rules come in as arguments."""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from app.core.config import SymbolRule
from app.ingestion.models import HEADING_MARK, PageRecord

# NFKC turns "5½" into "51⁄2" and "500¹" into "5001", so separate these from a digit first.
_FRACTION_OR_SUPERSCRIPT = re.compile(r"(?<=\d)(?=[¼-¾⅐-⅞¹²³⁰⁴-⁹])")
# Short numbers only, with no spaces between digits, so phone numbers never match.
_PAGE_NUMBER = re.compile(
    r"\s*(p\s*a\s*g\s*e\s*)?\d{1,3}(\s*(o\s*f|/|\|)\s*\d{1,3})?\s*", re.IGNORECASE
)
_MIN_PAGES_FOR_REPEATS = 2


def normalise_unicode(text: str) -> str:
    """Apply NFKC (ligatures, non-breaking spaces) and use a plain ASCII hyphen."""
    text = _FRACTION_OR_SUPERSCRIPT.sub(" ", text)
    return unicodedata.normalize("NFKC", text).replace("‐", "-")


def apply_symbol_rules(text: str, rules: Sequence[SymbolRule]) -> str:
    """Replace wrongly decoded symbols using configured regex rules, in order."""
    for rule in rules:
        text = re.sub(rule.pattern, rule.replacement, text)
    return text


def _line_key(line: str) -> str:
    """Return a comparison key that ignores spacing, case and page numbers."""
    line = line.removeprefix(HEADING_MARK)
    if _PAGE_NUMBER.fullmatch(line):
        return "<page-number>"
    return re.sub(r"\s+", "", line).casefold()


def _edge_indexes(lines: list[str], edge_lines: int) -> set[int]:
    """Return the positions of the first and last few non-blank lines."""
    filled = [i for i, line in enumerate(lines) if line.strip()]
    return set(filled[:edge_lines]) | set(filled[max(0, len(filled) - edge_lines) :])


def drop_repeated_lines(texts: Sequence[str], threshold: float, edge_lines: int) -> list[str]:
    """Drop headers and footers: edge lines found on at least `threshold` of non-blank pages."""
    pages = [text.split("\n") for text in texts]
    edges = [_edge_indexes(lines, edge_lines) for lines in pages]
    counts = Counter(
        key
        for lines, edge in zip(pages, edges, strict=True)
        for key in {_line_key(lines[i]) for i in edge}
    )
    page_count = sum(1 for edge in edges if edge)
    needed = max(_MIN_PAGES_FOR_REPEATS, threshold * page_count)
    repeated = {key for key, count in counts.items() if count >= needed}
    return [
        "\n".join(
            line for i, line in enumerate(lines) if i not in edge or _line_key(line) not in repeated
        )
        for lines, edge in zip(pages, edges, strict=True)
    ]


def join_hyphenated_lines(text: str) -> str:
    """Join a word split after a hyphen at a line end, keeping the hyphen."""
    return re.sub(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)", "-", text)


def collapse_whitespace(text: str) -> str:
    """Collapse spaces within lines and keep at most one blank line between paragraphs."""
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def drop_blank_pages(pages: Sequence[PageRecord]) -> list[PageRecord]:
    """Drop pages with neither text nor tables; the others keep their page numbers."""
    return [page for page in pages if page.text.strip() or page.tables]


def clean_document(
    pages: Sequence[PageRecord],
    *,
    symbol_rules: Sequence[SymbolRule],
    repeated_line_threshold: float,
    edge_lines: int,
) -> list[PageRecord]:
    """Clean all pages of ONE document (repeated lines are counted across its pages)."""

    def fix_characters(text: str) -> str:
        return apply_symbol_rules(normalise_unicode(text), symbol_rules)

    texts = drop_repeated_lines(
        [fix_characters(page.text) for page in pages], repeated_line_threshold, edge_lines
    )
    cleaned = [
        page.model_copy(
            update={
                "text": collapse_whitespace(join_hyphenated_lines(text)),
                "tables": [collapse_whitespace(fix_characters(row)) for row in page.tables],
            }
        )
        for page, text in zip(pages, texts, strict=True)
    ]
    return drop_blank_pages(cleaned)
