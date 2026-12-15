import urllib.error
from pathlib import Path

import pytest

from scripts.download_corpus import (
    Source,
    load_sources,
    main,
    process_source,
)

PDF_BODY = b"%PDF-1.7\nfake pdf body"
HTML_BODY = b"<!DOCTYPE html><html>bot check</html>"
HEADER = "filename,title,source_url,publisher,doc_type,date,download\n"
OPTS = {"timeout": 1.0, "retries": 2, "user_agent": "test-agent"}


def no_sleep(_: float) -> None:
    pass


def auto_source(filename: str = "doc.pdf") -> Source:
    return Source(filename, "Doc", "https://example.com/doc.pdf", "auto")


def manual_source(filename: str = "rbi.pdf") -> Source:
    return Source(filename, "RBI doc", "https://example.com/rbi.pdf", "manual")


def fetcher_returning(*outcomes: bytes | Exception):
    """Build a fake fetcher that returns or raises each outcome in turn."""
    calls: list[str] = []
    remaining = list(outcomes)

    def fake_fetch(url: str, timeout: float, user_agent: str) -> bytes:
        calls.append(url)
        outcome = remaining.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return fake_fetch, calls


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.com", code, "error", {}, None)


def test_load_sources_reads_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "sources.csv"
    csv_path.write_text(
        HEADER + 'a.pdf,"Title, with comma",https://x/a.pdf,Pub,type,,auto\n', encoding="utf-8"
    )

    sources = load_sources(csv_path)

    assert sources == [Source("a.pdf", "Title, with comma", "https://x/a.pdf", "auto")]


def test_load_sources_rejects_unknown_download_mode(tmp_path: Path) -> None:
    csv_path = tmp_path / "sources.csv"
    csv_path.write_text(HEADER + "a.pdf,T,https://x/a.pdf,P,t,,sometimes\n", encoding="utf-8")

    with pytest.raises(ValueError, match="download must be one of"):
        load_sources(csv_path)


def test_load_sources_rejects_path_in_filename(tmp_path: Path) -> None:
    csv_path = tmp_path / "sources.csv"
    csv_path.write_text(HEADER + "../evil.pdf,T,https://x/a.pdf,P,t,,auto\n", encoding="utf-8")

    with pytest.raises(ValueError, match="plain file name"):
        load_sources(csv_path)


def test_load_sources_rejects_missing_column(tmp_path: Path) -> None:
    csv_path = tmp_path / "sources.csv"
    csv_path.write_text("filename,title\na.pdf,T\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing columns"):
        load_sources(csv_path)


def test_auto_source_is_downloaded(tmp_path: Path) -> None:
    fake_fetch, _ = fetcher_returning(PDF_BODY)

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "downloaded"
    assert (tmp_path / "doc.pdf").read_bytes() == PDF_BODY
    assert not (tmp_path / "doc.pdf.part").exists()


def test_existing_pdf_is_skipped_without_fetching(tmp_path: Path) -> None:
    (tmp_path / "doc.pdf").write_bytes(PDF_BODY)
    fake_fetch, calls = fetcher_returning()

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "skipped"
    assert calls == []


def test_html_response_is_rejected_and_not_saved(tmp_path: Path) -> None:
    fake_fetch, _ = fetcher_returning(HTML_BODY)

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "failed"
    assert "not a PDF" in result.detail
    assert not (tmp_path / "doc.pdf").exists()


def test_server_error_is_retried_then_succeeds(tmp_path: Path) -> None:
    fake_fetch, calls = fetcher_returning(http_error(503), TimeoutError(), PDF_BODY)

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "downloaded"
    assert len(calls) == 3


def test_client_error_is_not_retried(tmp_path: Path) -> None:
    fake_fetch, calls = fetcher_returning(http_error(403))

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "failed"
    assert len(calls) == 1


def test_gives_up_after_all_retries(tmp_path: Path) -> None:
    fake_fetch, calls = fetcher_returning(TimeoutError(), TimeoutError(), TimeoutError())

    result = process_source(auto_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == "failed"
    assert len(calls) == 3  # first attempt + 2 retries


@pytest.mark.parametrize(
    ("contents", "expected"),
    [(None, "manual_missing"), (PDF_BODY, "manual_present"), (HTML_BODY, "manual_invalid")],
)
def test_manual_source_is_reported_never_fetched(
    tmp_path: Path, contents: bytes | None, expected: str
) -> None:
    if contents is not None:
        (tmp_path / "rbi.pdf").write_bytes(contents)
    fake_fetch, calls = fetcher_returning()

    result = process_source(manual_source(), tmp_path, fetcher=fake_fetch, sleep=no_sleep, **OPTS)

    assert result.status == expected
    assert calls == []


def test_main_exit_code_is_zero_when_nothing_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "sources.csv"
    csv_path.write_text(HEADER + "rbi.pdf,T,https://x/rbi.pdf,P,t,,manual\n", encoding="utf-8")

    exit_code = main(["--csv", str(csv_path), "--out", str(tmp_path / "raw")])

    assert exit_code == 0
    assert "manual_missing=1" in capsys.readouterr().out
