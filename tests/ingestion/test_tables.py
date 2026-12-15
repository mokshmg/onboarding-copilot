from app.ingestion.tables import split_bullet_row, split_section, table_to_lines


def test_rows_use_column_names_and_flatten_wrapped_cells() -> None:
    rows = [["Description of\nService", "Charges"], ["Every Non-\nfinancial use", "₹ 10\n+ GST"]]
    assert table_to_lines(rows) == [
        "Description of Service: Every Non-financial use · Charges: ₹ 10 + GST"
    ]


def test_title_row_labels_the_rows_and_unused_columns_are_dropped() -> None:
    rows = [
        ["", "Salary Accounts", None, ""],
        ["Particulars", None, "Existing", None],
        ["Cash withdrawal", None, "NIL", None],
    ]
    assert table_to_lines(rows) == [
        "Salary Accounts | Particulars: Cash withdrawal · Existing: NIL"
    ]


def test_two_level_header_is_merged() -> None:
    rows = [
        ["Existing", None, "Proposed", None],
        ["Service", "Charge", "Service", "Charge"],
        ["GRC", "₹25", "GRC", "FREE"],
    ]
    assert table_to_lines(rows) == [
        "Existing Service: GRC · Existing Charge: ₹25"
        " · Proposed Service: GRC · Proposed Charge: FREE"
    ]


def test_table_without_header_has_no_column_names() -> None:
    rows = [["Bahrain", "808 011 29"], ["Canada", "977 218 5618"]]
    assert table_to_lines(rows) == ["Bahrain · 808 011 29", "Canada · 977 218 5618"]


def test_section_labels_stack_then_reset() -> None:
    rows = [
        ["I. General", None],
        ["a) Fees", None],
        ["• Cheque", "`50"],
        ["b) Closure", None],
        ["• Early", "`500"],
    ]
    assert table_to_lines(rows) == [
        "I. General | a) Fees | Cheque · `50",
        "b) Closure | Early · `500",
    ]


def test_footnote_is_kept_but_does_not_become_a_label() -> None:
    rows = [["Service", "Charge"], ["ATM", "₹5"], ["* Daily limit applies", None], ["POS", "₹6"]]
    assert table_to_lines(rows) == [
        "Service: ATM · Charge: ₹5",
        "* Daily limit applies",
        "Service: POS · Charge: ₹6",
    ]


def test_stray_text_in_a_later_column_is_not_a_label() -> None:
    rows = [["Exit", "₹125 (Tier II"], ["", "accounts)"], ["Entry", "₹50"]]
    assert table_to_lines(rows) == ["Exit · ₹125 (Tier II", "accounts)", "Entry · ₹50"]


def test_bullets_are_paired_when_counts_match() -> None:
    row = ["• Statement\n(monthly)\n• Swift copy", "Free\n₹50"]
    assert split_bullet_row(row) == [["Statement\n(monthly)", "Free"], ["Swift copy", "₹50"]]


def test_bullets_are_not_paired_when_counts_differ() -> None:
    row = ["• Heading without fee\n• Cheque\n• Draft", "Free\n₹50"]
    assert split_bullet_row(row) == [row]
    assert table_to_lines([["Fees", None], row, ["• Other", "₹1"]])[0] == (
        "Fees | • Heading without fee • Cheque • Draft · Free ₹50"
    )


def test_empty_table_gives_no_lines() -> None:
    assert table_to_lines([["", None], [None, ""]]) == []


def test_split_section_separates_the_label_from_the_content() -> None:
    assert split_section("I. General | a) Fees | ATM · ₹5") == ("I. General | a) Fees", "ATM · ₹5")
    assert split_section("ATM · ₹5") == ("", "ATM · ₹5")
