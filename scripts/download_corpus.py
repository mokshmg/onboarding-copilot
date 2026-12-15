"""Download the PDF corpus listed in a sources CSV into a raw-data folder.

Rows with download=auto are fetched over HTTP. Rows with download=manual are never
fetched (their sites block scripts); the script only reports whether the file is present.

Usage:
    uv run python -m scripts.download_corpus
    uv run python -m scripts.download_corpus --csv data/sources.csv --out data/raw
"""

import argparse
import csv
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REQUIRED_COLUMNS = {"filename", "title", "source_url", "publisher", "doc_type", "date", "download"}
DOWNLOAD_MODES = {"auto", "manual"}
PDF_MAGIC = b"%PDF-"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

Fetcher = Callable[[str, float, str], bytes]


@dataclass(frozen=True)
class Source:
    """One row of the sources CSV."""

    filename: str
    title: str
    source_url: str
    download: str


@dataclass(frozen=True)
class Result:
    """Outcome of processing one source."""

    filename: str
    status: str  # downloaded | skipped | failed | manual_present | manual_missing | manual_invalid
    detail: str = ""


class NotAPdfError(Exception):
    """Raised when a server returns something that is not a PDF."""


def load_sources(csv_path: Path) -> list[Source]:
    """Read and validate the sources CSV."""
    with csv_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{csv_path} is missing columns: {sorted(missing)}")
        sources = [_row_to_source(row, line) for line, row in enumerate(reader, start=2)]
    return sources


def _row_to_source(row: dict[str, str], line: int) -> Source:
    """Validate one CSV row and convert it to a Source."""
    filename = row["filename"].strip()
    download = row["download"].strip().lower()
    if download not in DOWNLOAD_MODES:
        raise ValueError(f"line {line}: download must be one of {sorted(DOWNLOAD_MODES)}")
    if not filename or Path(filename).name != filename:
        raise ValueError(f"line {line}: filename must be a plain file name, got {filename!r}")
    return Source(filename, row["title"].strip(), row["source_url"].strip(), download)


def is_pdf(path: Path) -> bool:
    """Return True if the file exists and starts with the PDF magic bytes."""
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return f.read(len(PDF_MAGIC)) == PDF_MAGIC


def fetch(url: str, timeout: float, user_agent: str) -> bytes:
    """Download a URL and return the response body."""
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _is_retryable(error: Exception) -> bool:
    """Retry network problems and 5xx server errors, but not 4xx client errors."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500
    return isinstance(error, urllib.error.URLError | TimeoutError | ConnectionError)


def fetch_pdf_with_retries(
    url: str,
    *,
    timeout: float,
    retries: int,
    user_agent: str,
    fetcher: Fetcher = fetch,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """Fetch a URL, retrying with exponential backoff, and check the body is a PDF."""
    for attempt in range(retries + 1):
        try:
            body = fetcher(url, timeout, user_agent)
            break
        except Exception as error:
            if attempt == retries or not _is_retryable(error):
                raise
            sleep(2**attempt)
    if not body.startswith(PDF_MAGIC):
        raise NotAPdfError(f"response is not a PDF (starts with {body[:15]!r})")
    return body


def process_source(
    source: Source,
    out_dir: Path,
    *,
    timeout: float,
    retries: int,
    user_agent: str,
    fetcher: Fetcher = fetch,
    sleep: Callable[[float], None] = time.sleep,
) -> Result:
    """Download one auto source, or report on one manual source."""
    target = out_dir / source.filename
    if source.download == "manual":
        return _check_manual(source, target)
    if is_pdf(target):
        return Result(source.filename, "skipped", "already present")
    try:
        body = fetch_pdf_with_retries(
            source.source_url,
            timeout=timeout,
            retries=retries,
            user_agent=user_agent,
            fetcher=fetcher,
            sleep=sleep,
        )
    except Exception as error:
        return Result(source.filename, "failed", f"{type(error).__name__}: {error}")
    _write_atomically(target, body)
    return Result(source.filename, "downloaded", f"{len(body):,} bytes")


def _check_manual(source: Source, target: Path) -> Result:
    """Report whether a manually downloaded file is present and valid."""
    if not target.exists():
        return Result(source.filename, "manual_missing", f"save from {source.source_url}")
    if not is_pdf(target):
        return Result(source.filename, "manual_invalid", "file exists but is not a PDF")
    return Result(source.filename, "manual_present")


def _write_atomically(target: Path, body: bytes) -> None:
    """Write to a .part file first, then rename, so a crash never leaves a half file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.write_bytes(body)
    part.replace(target)


def print_summary(results: list[Result]) -> None:
    """Print one line per file, then counts per status."""
    width = max((len(r.filename) for r in results), default=10)
    for r in results:
        print(f"{r.status:<15} {r.filename:<{width}}  {r.detail}")
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    print("\nSummary: " + ", ".join(f"{status}={n}" for status, n in sorted(counts.items())))


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, default=Path("data/sources.csv"))
    parser.add_argument("--out", type=Path, default=Path("data/raw"))
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    parser.add_argument("--retries", type=int, default=3, help="extra attempts after the first")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the downloader. Returns 1 if any auto download failed, else 0."""
    args = parse_args(argv)
    sources = load_sources(args.csv)
    results = [
        process_source(
            source, args.out, timeout=args.timeout, retries=args.retries, user_agent=args.user_agent
        )
        for source in sources
    ]
    print_summary(results)
    return 1 if any(r.status == "failed" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
