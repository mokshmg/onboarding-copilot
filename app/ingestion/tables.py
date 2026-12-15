"""Turn raw table cells into readable row-lines such as "Service: ATM · Charge: ₹21"."""

import re
from collections.abc import Sequence

from app.ingestion.cleaner import join_hyphenated_lines

Row = Sequence[str | None]

CELL_SEPARATOR = " · "
SECTION_SEPARATOR = " | "
BULLET = "•"
_MAX_HEADER_CHARS = 60
_MAX_SECTION_CHARS = 100
_STARTS_WITH_NUMBER = re.compile(r"\W*\d")


def table_to_lines(rows: Sequence[Row]) -> list[str]:
    """Convert one extracted table to row-lines, adding section labels and column names."""
    cells = _drop_empty_columns([[(cell or "").strip() for cell in row] for row in rows])
    header, header_indexes = _find_header(cells)
    lines: list[str] = []
    section: list[str] = []
    previous_was_label = False
    for index, row in enumerate(cells):
        if index in header_indexes or not any(row):
            continue
        is_label = _is_section_label(row)
        if is_label:
            # Consecutive labels are a heading and its sub-heading, so keep both.
            label = _flatten("".join(row).removeprefix(BULLET))
            section = [*section, label] if previous_was_label else [label]
        else:
            lines.extend(_format_row(part, header, section) for part in split_bullet_row(row))
        previous_was_label = is_label
    return lines


def split_section(line: str) -> tuple[str, str]:
    """Split a row-line into its section label ("" if none) and its content."""
    section, _, content = line.rpartition(SECTION_SEPARATOR)
    return section, content


def split_bullet_row(row: list[str]) -> list[list[str]]:
    """Split a row holding several bulleted services, only if every cell's count matches."""
    filled = [i for i, cell in enumerate(row) if cell]
    if len(filled) < 2 or not row[filled[0]].startswith(BULLET):
        return [row]
    columns = {filled[0]: [item.strip() for item in row[filled[0]].split(BULLET)[1:]]}
    columns |= {i: row[i].split("\n") for i in filled[1:]}
    counts = {len(values) for values in columns.values()}
    if len(counts) != 1:
        return [row]
    return [
        [columns[i][n] if i in columns else "" for i in range(len(row))] for n in range(*counts)
    ]


def _flatten(cell: str) -> str:
    return " ".join(join_hyphenated_lines(cell).split())


def _filled_count(row: list[str]) -> int:
    return sum(1 for cell in row if cell)


def _is_section_label(row: list[str]) -> bool:
    """A lone, short first cell is a heading; a long one or a "*" footnote is content."""
    text = row[0]
    is_note = text.startswith("*") or len(text) > _MAX_SECTION_CHARS
    return bool(text) and _filled_count(row) == 1 and not is_note


def _drop_empty_columns(rows: list[list[str]]) -> list[list[str]]:
    """Drop columns that are filled only by lone cells (titles spanning the table)."""
    used = sorted({i for row in rows if _filled_count(row) > 1 for i, c in enumerate(row) if c})
    if not used:
        return rows
    result = []
    for row in rows:
        kept = [row[i] for i in used]
        if _filled_count(row) == 1 and not any(kept):
            kept[0] = "".join(row)
        result.append(kept)
    return result


def _find_header(rows: list[list[str]]) -> tuple[list[str], set[int]]:
    """Return column names and the row indexes they came from, or nothing if unsure."""
    candidates = [i for i, row in enumerate(rows) if _filled_count(row) > 1]
    if len(candidates) < 2:
        return [], set()
    first, second = candidates[:2]
    if _looks_like_header(rows[first]):
        return [_flatten(cell) for cell in rows[first]], {first}
    is_group = second == first + 1 and rows[first][0] and _has_header_text(rows[first])
    if is_group and len(candidates) > 2 and _looks_like_header(rows[second]):
        names, group = [], ""
        for group_cell, cell in zip(rows[first], rows[second], strict=True):
            group = group_cell or group
            names.append(_flatten(f"{group} {cell}"))
        return names, {first, second}
    return [], set()


def _looks_like_header(row: list[str]) -> bool:
    return all(row) and _has_header_text(row)


def _has_header_text(row: list[str]) -> bool:
    """Column names are short, unbulleted and do not start with an amount."""
    return all(
        len(cell) <= _MAX_HEADER_CHARS
        and BULLET not in cell
        and not _STARTS_WITH_NUMBER.match(cell)
        for cell in row
    )


def _format_row(row: list[str], header: list[str], section: list[str]) -> str:
    # A lone cell is a note spanning the table, so a column name would mislead.
    names = header if header and _filled_count(row) > 1 else [""] * len(row)
    parts = [
        f"{name}: {_flatten(cell)}" if name else _flatten(cell)
        for name, cell in zip(names, row, strict=True)
        if cell
    ]
    return SECTION_SEPARATOR.join([*section, CELL_SEPARATOR.join(parts)])
