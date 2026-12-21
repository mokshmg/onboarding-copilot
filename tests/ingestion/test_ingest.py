from collections.abc import Callable
from pathlib import Path

import psycopg
import pymupdf
import pytest

from app.core.config import Settings
from app.ingestion import ingest
from app.ingestion.embedder import Embedder
from tests.ingestion.fakes import FakeClient


def make_settings(tmp_path: Path, database_url: str = "unused") -> Settings:
    sources_csv = tmp_path / "sources.csv"
    sources_csv.write_text(
        "filename,title,doc_code,publisher,doc_type,department,access_level,version,"
        "effective_date,source\n"
        "a.pdf,Bank A Fees,A-SOC,Bank A,fees,retail,public,1.0,2026-10-01,test\n",
        encoding="utf-8",
    )
    return Settings(
        _env_file=None, database_url=database_url, openai_api_key="unused", sources_csv=sources_csv
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def fake_client() -> FakeClient:
    return FakeClient(dim=1536)


@pytest.fixture
def run_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_client: FakeClient,
) -> Callable[..., tuple[int, str, str]]:
    """Return a function that runs the command on tmp_path against the given database."""

    def fake_embedder(settings: Settings) -> Embedder:
        return Embedder(
            client=fake_client,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
            batch_size=settings.embedding_batch_size,
            max_attempts=1,
            backoff_base_seconds=0.0,
        )

    def run(database_url: str, *flags: str) -> tuple[int, str, str]:
        settings = make_settings(tmp_path, database_url)
        monkeypatch.setattr(ingest, "get_settings", lambda: settings)
        monkeypatch.setattr(ingest, "build_embedder", fake_embedder)
        code = ingest.main([str(tmp_path), *flags])
        out, err = capsys.readouterr()
        return code, out, err

    write_pdf(tmp_path / "a.pdf")
    return run


def write_pdf(path: Path) -> None:
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "ATM use costs Rs 5.")
        doc.save(path)


def test_main_embeds_then_skips_unchanged_chunks(
    db: psycopg.Connection, test_database_url: str, run_main: Callable[..., tuple[int, str, str]]
) -> None:
    code, first, _ = run_main(test_database_url)
    assert code == 0
    assert "Chunks found: 1\nEmbedded: 1\nSkipped (unchanged): 0\nDeleted: 0" in first
    assert "Total tokens: 10\nEstimated cost: $0.0000" in first
    assert "Total chunks" not in first  # per-document counts need --verbose

    _, second, _ = run_main(test_database_url)
    assert "Embedded: 0\nSkipped (unchanged): 1" in second
    assert "Total tokens: 0" in second


def test_main_verbose_adds_counts_and_sample(
    db: psycopg.Connection, test_database_url: str, run_main: Callable[..., tuple[int, str, str]]
) -> None:
    code, output, _ = run_main(test_database_url, "--verbose")
    assert code == 0
    assert "a.pdf: 1 (1 text, 0 table)" in output
    assert '"access_level": "public"' in output
    assert "ATM use costs Rs 5." in output
    assert "Chunks found: 1" in output


def test_main_says_to_migrate_when_the_table_is_missing(
    empty_db: str, run_main: Callable[..., tuple[int, str, str]], fake_client: FakeClient
) -> None:
    code, _, err = run_main(empty_db)
    assert code == 1
    assert "SchemaError" in err and "app.core.migrate" in err
    assert fake_client.embeddings.calls == []  # checked before paying for embeddings


def test_format_report_estimates_cost() -> None:
    report = ingest.SyncReport(found=3, embedded=2, skipped=1, deleted=0, tokens=1_500_000)
    assert ingest.format_report(report, price_per_million_tokens=0.02).endswith(
        "Total tokens: 1,500,000\nEstimated cost: $0.0300"
    )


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
