#!/usr/bin/env python3
"""Lead Engine, phase 0, steps 0.1a and 0.1b: fetch the Common Crawl index
files that hold German (.de) pages, one at a time (15.12.2026).

    .venv/bin/python werkzeuge/lead-engine-cc-index.py              # list only
    .venv/bin/python werkzeuge/lead-engine-cc-index.py --fetch 1    # + one file
    .venv/bin/python werkzeuge/lead-engine-cc-index.py --fetch all  # all of them

Free public data, no account, nothing paid. One connection, growing pauses
after every "try later" answer (see lead_engine/cc_index.py for why).

Writes to laeufe/lead-engine/cc-index/<crawl>/ (not in git):
  de-files.json        the .de files and their row counts, from the footers
  *.parquet            the downloaded index files
  download-log.jsonl   one line per file: size, seconds, MB/s, retries, and
                       whether the rows on disk match the footer count
"""
import argparse
import gzip
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import duckdb
import requests

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from lead_engine import cc_index  # noqa: E402


def listing(session, crawl: str, tld: str, out: Path) -> list[dict]:
    """The files holding the TLD, from the footers of all the crawl's index
    files: the TLD's files can lie anywhere among them (the part numbers do
    not follow the key order). The footers are read slowly, 10 files at a
    time (cc_index.file_ranges_slowly), once: all-files.json keeps every
    file's key range, <tld>-files.json the TLD's files."""
    cache = out / f"{tld}-files.json"
    if cache.exists():
        return json.loads(cache.read_text())
    ranges_cache = out / "all-files.json"
    if ranges_cache.exists():
        ranges = json.loads(ranges_cache.read_text())
    else:
        url = f"{cc_index.BASE}crawl-data/{crawl}/cc-index-table.paths.gz"
        answer = session.get(url, headers={"User-Agent": cc_index.USER_AGENT}, timeout=60)
        answer.raise_for_status()
        paths = cc_index.warc_index_paths(gzip.decompress(answer.content).decode())
        con = duckdb.connect()
        con.execute("LOAD httpfs; SET threads=1;")
        started = time.monotonic()
        ranges = cc_index.file_ranges_slowly(con, [cc_index.BASE + p for p in paths],
                                             report=lambda line: print(line, flush=True))
        print(f"footers of {len(paths)} files read in {time.monotonic() - started:.0f} s",
              flush=True)
        ranges_cache.write_text(json.dumps(ranges, indent=0))
    hits = set(cc_index.files_for_range(ranges, f"{tld},", f"{tld},~"))
    files = [{"url": r["file"], "rows": r["rows"]} for r in ranges if r["file"] in hits]
    cache.write_text(json.dumps(files, indent=1))
    return files


def middle(files: list, count: int) -> list:
    """count files from the middle of the key range (pure .de, no edges)."""
    start = max(0, (len(files) - count) // 2)
    return files[start:start + count]


def printer():
    shown = {"next": 0, "start": time.monotonic()}

    def show(written, expected):
        if written >= shown["next"]:
            seconds = max(time.monotonic() - shown["start"], 0.001)
            total = f" / {expected / 1e6:.0f}" if expected else ""
            print(f"  {written / 1e6:6.0f}{total} MB   {written / 1e6 / seconds:5.1f} MB/s",
                  flush=True)
            shown["next"] = written + 50_000_000
    return show


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--crawl", default="CC-MAIN-2026-47")
    ap.add_argument("--tld", default="de")
    ap.add_argument("--fetch", default="0",
                    help="0 = list only, a number = that many from the middle, all")
    ap.add_argument("--out", default=str(PROJEKT / "laeufe" / "lead-engine" / "cc-index"))
    args = ap.parse_args()

    out = Path(args.out) / args.crawl
    out.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    try:
        files = listing(session, args.crawl, args.tld, out)
    except RuntimeError as error:
        print(f"STOPPED while reading the footers: {error}")
        return 1
    print(f".{args.tld}: {len(files)} files, {sum(f['rows'] for f in files):,} rows "
          f"(edge files also hold some rows of the neighbouring TLDs)")

    chosen = files if args.fetch == "all" else middle(files, int(args.fetch))
    log = out / "download-log.jsonl"
    for number, entry in enumerate(chosen, 1):
        dest = out / Path(entry["url"]).name
        print(f"[{number}/{len(chosen)}] {dest.name}", flush=True)
        try:
            stats = cc_index.download(entry["url"], dest, session=session,
                                      progress=printer())
        except RuntimeError as error:
            print(f"  STOPPED: {error}")
            with log.open("a") as f:
                f.write(json.dumps({"when": datetime.now().isoformat(timespec="seconds"),
                                    "file": dest.name, "error": str(error)}) + "\n")
            return 1
        rows = cc_index.parquet_rows(dest)
        megabytes = stats["bytes"] / 1e6
        rate = round(megabytes / stats["seconds"], 2) if stats["seconds"] else None
        line = {"when": datetime.now().isoformat(timespec="seconds"), "file": dest.name,
                "mb": round(megabytes, 1), "seconds": stats["seconds"], "mb_per_s": rate,
                "tries": stats["tries"], "retries": stats["retries"],
                "resumed": stats["resumed"], "skipped": stats["skipped"],
                "rows_expected": entry["rows"], "rows_on_disk": rows,
                "rows_ok": rows == entry["rows"]}
        with log.open("a") as f:
            f.write(json.dumps(line) + "\n")
        print(f"  {megabytes:.0f} MB in {stats['seconds']:.0f} s ({rate} MB/s), "
              f"tries {stats['tries']}, retries {stats['retries'] or 'none'}, "
              f"rows {rows:,} of {entry['rows']:,} -> {'OK' if line['rows_ok'] else 'MISMATCH'}",
              flush=True)
        if number < len(chosen):
            time.sleep(5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
