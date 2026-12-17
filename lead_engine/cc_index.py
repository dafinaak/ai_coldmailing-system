"""Common Crawl's columnar URL index: which files hold one TLD, and a polite
downloader for them (Lead Engine, phase 0, 15.12.2026).

Measured on 15.12.2026: data.commoncrawl.org answers "503 SlowDown" as soon
as a file is read over several connections (DuckDB, even with 2 threads),
while single requests work. So files are fetched one at a time, over one
connection, with growing pauses after every "try later" answer. Partial data
is kept in <name>.part and resumed with a Range request; the file only gets
its final name once every byte is there.
"""
from __future__ import annotations

import time
from pathlib import Path

import requests

BASE = "https://data.commoncrawl.org/"
USER_AGENT = "lead-engine-index-download/0.1"
RETRY_STATUS = {429, 500, 502, 503, 504}
WAITS = (10, 30, 60, 120, 300)          # seconds; the last one repeats
CHUNK = 1 << 20


class Brake:
    """The pace for many small requests to the archive, one after another.

    Common Crawl asks its users to slow down at the first refusal ("403",
    "503") instead of asking on. 15.12.2026: 179 lookups in about 4 minutes
    (0.5 s apart; about 1,800-2,000 requests, counted from one measured
    lookup of 11 requests) brought a "403" block of about 4-6 minutes; with
    5 s apart, 224 lookups went through without one refusal. So: after a
    failure the wait is longer, and stop_after failures in a row stop the
    run."""

    def __init__(self, wait: float, wait_after_failure: float, stop_after: int = 3):
        self.wait, self.wait_after_failure, self.stop_after = wait, wait_after_failure, stop_after
        self.in_a_row = 0

    def ok(self) -> float:
        """A good answer: the wait before the next request."""
        self.in_a_row = 0
        return self.wait

    def failed(self):
        """A failure: the wait before the next request, or None to stop."""
        self.in_a_row += 1
        return None if self.in_a_row >= self.stop_after else self.wait_after_failure


def warc_index_paths(paths_text: str) -> list[str]:
    """The Parquet files of the 'warc' subset, from cc-index-table.paths."""
    return [p for p in paths_text.split() if "/subset=warc/" in p]


def file_ranges(con, files: list[str]) -> list[dict]:
    """{file, min, max, rows} per file, in key order: the url_surtkey range
    each file holds. Reads the Parquet footers only, not the data."""
    rows = con.execute("""
        SELECT file_name, min(stats_min_value), max(stats_max_value),
               sum(row_group_num_rows)
        FROM parquet_metadata(?) WHERE path_in_schema = 'url_surtkey'
        GROUP BY file_name""", [list(files)]).fetchall()
    return [{"file": name, "min": lo, "max": hi, "rows": int(n)}
            for name, lo, hi, n in sorted(rows, key=lambda r: r[1])]


def file_ranges_slowly(con, files: list[str], *, batch: int = 10, wait: float = 10,
                       wait_after_failure: float = 60, stop_after: int = 3,
                       pause=time.sleep, report=print) -> list[dict]:
    """file_ranges for many files, a few at a time with a pause between.

    The .de files can lie anywhere among a crawl's 300 index files (the
    part numbers do not follow the key order), so every footer is read:
    some 600-900 small requests. Read at once that is a burst like the one
    that brought a "403" block on 15.12.2026; in batches of 10, 10 s apart,
    it spreads over about 7 minutes. A batch that fails is asked again
    after a longer wait (Brake); stop_after failures in a row raise
    RuntimeError, so nothing half is returned."""
    import duckdb
    brake = Brake(wait, wait_after_failure, stop_after)
    batches = [files[i:i + batch] for i in range(0, len(files), batch)]
    found, number = [], 0
    while number < len(batches):
        try:
            found += file_ranges(con, batches[number])
        except duckdb.Error as error:
            report(f"  footers, batch {number + 1}/{len(batches)} FAILED: {str(error)[-160:]}")
            next_wait = brake.failed()
            if next_wait is None:
                raise RuntimeError(f"the archive refuses: {brake.in_a_row} failures in a row; "
                                   "try again later") from error
            pause(next_wait)
            continue
        number += 1
        next_wait = brake.ok()
        if number < len(batches):
            pause(next_wait)
    return sorted(found, key=lambda r: r["min"])


def files_for_range(ranges: list[dict], lo: str, hi: str) -> list[str]:
    """The files whose key range touches [lo, hi]."""
    return [r["file"] for r in ranges if r["min"] <= hi and r["max"] >= lo]


def files_for_tld(con, files: list[str], tld: str) -> list[tuple[str, int]]:
    """(file, rows) for every file whose url_surtkey range touches the TLD,
    in key order."""
    ranges = file_ranges(con, files)
    hits = set(files_for_range(ranges, f"{tld},", f"{tld},~"))
    return [(r["file"], r["rows"]) for r in ranges if r["file"] in hits]


def parquet_rows(path) -> int:
    """Rows in a local Parquet file (from its footer): the proof that a
    downloaded file is whole and readable."""
    import duckdb
    return duckdb.connect().execute(
        "SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchall()[0][0]


def _expected_total(response, start: int):
    """The full file size the server announces, or None."""
    content_range = response.headers.get("Content-Range", "")
    if "/" in content_range:
        total = content_range.rsplit("/", 1)[1]
        return int(total) if total.isdigit() else None
    length = response.headers.get("Content-Length")
    return start + int(length) if length and length.isdigit() else None


def download(url: str, dest, *, session=None, pause=time.sleep, max_tries: int = 8,
             progress=None) -> dict:
    """Fetch url into dest over one connection, politely.

    Returns {"bytes", "seconds", "tries", "retries", "resumed", "skipped"}.
    Raises RuntimeError on a hard error (404 ...) or after max_tries; the
    partial data then stays in dest.part for the next call to resume.
    """
    dest = Path(dest)
    if dest.exists():
        return {"bytes": dest.stat().st_size, "seconds": 0.0, "tries": 0,
                "retries": {}, "resumed": 0, "skipped": True}
    session = session or requests.Session()
    part = Path(str(dest) + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    retries: dict[str, int] = {}
    resumed = 0
    waited = 0
    started = time.monotonic()

    def wait(reason: str):
        """Count the reason; pause before the next try (none after the last)."""
        nonlocal waited
        retries[reason] = retries.get(reason, 0) + 1
        if attempt < max_tries:
            pause(WAITS[min(waited, len(WAITS) - 1)])
            waited += 1

    for attempt in range(1, max_tries + 1):
        have = part.stat().st_size if part.exists() else 0
        headers = {"User-Agent": USER_AGENT}
        if have:
            headers["Range"] = f"bytes={have}-"
            resumed += 1
        try:
            response = session.get(url, headers=headers, stream=True, timeout=60)
        except (requests.ConnectionError, requests.Timeout):
            wait("connection")
            continue
        try:
            status = response.status_code
            if status in RETRY_STATUS:
                wait(str(status))
                continue
            if status == 416 and have:
                expected = _expected_total(response, 0)
                if expected is None or expected == have:
                    break
                part.unlink()
                wait("416")
                continue
            if status == 206 and have:
                mode, start = "ab", have
            elif status == 200:
                mode, start = "wb", 0
            else:
                raise RuntimeError(f"{url}: HTTP {status}")
            expected = _expected_total(response, start)
            written = start
            try:
                with part.open(mode) as out:
                    for block in response.iter_content(chunk_size=CHUNK):
                        out.write(block)
                        written += len(block)
                        if progress:
                            progress(written, expected)
            except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError,
                    requests.Timeout):
                wait("dropped")
                continue
            if expected is not None and written < expected:
                wait("short")
                continue
            break
        finally:
            response.close()
    else:
        raise RuntimeError(
            f"{url}: gave up after {max_tries} tries; partial data kept in {part.name}")

    part.rename(dest)
    return {"bytes": dest.stat().st_size, "seconds": round(time.monotonic() - started, 1),
            "tries": attempt, "retries": retries, "resumed": resumed, "skipped": False}
