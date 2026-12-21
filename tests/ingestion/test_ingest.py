from pathlib import Path

import pymupdf
import pytest

from app.core.config import Settings
from app.ingestion import ingest


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    sources_csv = tmp_path / "sources.csv"
    sources_csv.write_text(
        "filename,title,doc_code,publisher,doc_type,department,access_level,version,"
        "effective_date,source\n"
        "a.pdf,Bank A Fees,A-SOC,Bank A,fees,retail,public,1.0,2026-10-01,test\n",
        encoding="utf-8",
    )
    return Settings(
        _env_file=None, database_url="unused", openai_api_key="unused", sources_csv=sources_csv
    )


def write_pdf(path: Path) -> None:
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "ATM use costs Rs 5.")
        doc.save(path)


def test_main_prints_counts_and_sample(
    tmp_path: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ingest, "get_settings", lambda: settings)
    write_pdf(tmp_path / "a.pdf")

    assert ingest.main([str(tmp_path)]) == 0

    output = capsys.readouterr().out
    assert "Total chunks: 1" in output
    assert "a.pdf: 1 (1 text, 0 table)" in output
    assert "ATM use costs Rs 5." in output


def test_main_reports_an_empty_folder(
    tmp_path: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ingest, "get_settings", lambda: settings)
    assert ingest.main([str(tmp_path)]) == 1
    assert "no PDF files found" in capsys.readouterr().err


def test_ingest_folder_rejects_a_pdf_missing_from_the_sources(
    tmp_path: Path, settings: Settings
) -> None:
    write_pdf(tmp_path / "unknown.pdf")
    with pytest.raises(ValueError, match="unknown.pdf"):
        ingest.ingest_folder(tmp_path, settings)
