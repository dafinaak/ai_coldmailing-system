#!/usr/bin/env python3
"""Lead Engine, phase 0, step 0.1c: how many of the zone 30 firms we know
does the Common Crawl archive hold? (15.12.2026)

    .venv/bin/python werkzeuge/lead-engine-coverage.py

Free, nothing paid, nobody contacted. Needs the .de index files on disk
(werkzeuge/lead-engine-cc-index.py --fetch all). Domains outside .de (about
a quarter of zone 30, mostly .com) are looked up in the archive itself, one
domain at a time with a short wait: each lookup reads only the part of the
index file that holds the domain (about 1 MB, under a second). The rows are
kept on disk, so a second run asks only what failed.

Test set, per profile (IT, Prozess, UB):
  - the firms on the newest FERTIG list of zone 30 (sheets with a website);
  - the firms of the zone 30 run folders that passed the profile and whose
    postal code is on the zone's list.
Plus, as a wider check, every zone 30 firm with a website, whatever its
profile.

Writes to laeufe/lead-engine/phase0/ (not in git):
  coverage-<stamp>.json   the numbers
  coverage-<stamp>.csv    one line per domain
"""
import argparse
import csv
import gzip
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb
import openpyxl
import requests

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from lead_engine import cc_index  # noqa: E402
from lead_engine import coverage as cov  # noqa: E402

LEADQUELLEN = PROJEKT / "laeufe" / "leadquellen"
OUT = PROJEKT / "laeufe" / "lead-engine" / "phase0"
LISTS = {"IT": "IT-Liste-Emails-Zona30-FERTIG-20261201-1026.xlsx",
         "Prozess": "Prozess-Liste-Emails-Zona30-FERTIG-20261201-0835.xlsx",
         "UB": "Beratung-Liste-Emails-Zona30-FERTIG-20261201-0837.xlsx"}
# Domains that hold the sites of many firms (sites.google.com/view/…,
# firma.squarespace.com, skool.com/…, firma.eu.com): the archive cannot tell
# one firm's pages from the others', so they are left out of the count - as
# AGENTS.md leaves Facebook and the like out as a firm's website. Found
# 15.12.2026: one zone 30 firm each.
SHARED = {"google.com", "squarespace.com", "skool.com", "eu.com"}


def profile_of(folder: str) -> str:
    return "Prozess" if "prozess" in folder else "UB" if "-ub-" in folder else "IT"


def test_set():
    """(final, passed, every) - final/passed: profile -> domains."""
    zone_codes = {line.strip() for line in
                  (LEADQUELLEN / "plz-liste-hannover-zona30.txt").read_text().splitlines()
                  if line.strip()}
    final, passed, every = defaultdict(set), defaultdict(set), set()
    for profile, name in LISTS.items():
        book = openpyxl.load_workbook(PROJEKT / name, read_only=True)
        for sheet in book.worksheets:
            rows = sheet.iter_rows(values_only=True)
            head = next(rows)
            if "Webseite" not in head:
                continue
            column = head.index("Webseite")
            final[profile] |= {cov.registered_domain(r[column]) for r in rows
                               if r and r[column]} - SHARED
    for folder in sorted(LEADQUELLEN.iterdir()):
        if not folder.name.startswith("zona30") or "dropcontact" in folder.name:
            continue
        for firm in json.loads((folder / "firmen.json").read_text()):
            domain = cov.registered_domain(firm.get("domain") or firm.get("website") or "")
            if not domain or domain in SHARED or str(firm.get("plz") or "") not in zone_codes:
                continue
            every.add(domain)
            if firm.get("profil_passt") is True:
                passed[profile_of(folder.name)].add(domain)
    return final, passed, every


def all_ranges(crawl: str, index_dir: Path) -> list[dict]:
    """Key range of all index files (footers only), cached."""
    cache = index_dir / "all-files.json"
    if cache.exists():
        return json.loads(cache.read_text())
    answer = requests.get(f"{cc_index.BASE}crawl-data/{crawl}/cc-index-table.paths.gz",
                          headers={"User-Agent": cc_index.USER_AGENT}, timeout=60)
    answer.raise_for_status()
    paths = cc_index.warc_index_paths(gzip.decompress(answer.content).decode())
    con = duckdb.connect()
    con.execute("LOAD httpfs; SET threads=1;")
    ranges = cc_index.file_ranges_slowly(con, [cc_index.BASE + p for p in paths],
                                         report=lambda line: print(line, flush=True))
    cache.write_text(json.dumps(ranges, indent=0))
    return ranges


def fetch_other_rows(domains, ranges, index_dir: Path) -> tuple[Path, list]:
    """Rows of the non-.de domains, looked up in the archive one domain at a
    time and kept in other-tlds.parquet. Returns the file and the domains
    that could not be looked up.

    The rows live in other-tlds-by-domain.duckdb across runs (tables rows
    and done); other-tlds.parquet is written fresh from it at the end."""
    pairs = [(name, domain) for domain in sorted(domains)
             for name in cc_index.files_for_range(ranges, *cov.surt_range(domain))]
    con = duckdb.connect(str(index_dir / "other-tlds-by-domain.duckdb"))
    # one request at a time; a "503 slow down" waits 10 s and longer; the
    # head and the footer of a file are asked once, not at every lookup
    con.execute("LOAD httpfs; SET threads=1; SET http_retries=8; "
                "SET http_retry_wait_ms=2000; SET http_retry_backoff=2; "
                "SET http_retry_throttled_wait_ms=10000; "
                "SET enable_http_metadata_cache=true; SET parquet_metadata_cache=true;")
    print(f"  {len(pairs)} lookups ({len(set(domains))} domains in "
          f"{len({name for name, _ in pairs})} index files)", flush=True)
    # 15.12.2026: with 0.5 s between lookups (about 7-8 requests a second,
    # counted from one measured lookup of 11 requests) the archive blocked
    # us with "403" after 4 minutes; 5 s is about ten times fewer requests
    # a minute, and 224 lookups went through without one refusal
    failed = cov.store_domain_rows(con, pairs, wait=5, wait_after_failure=60, stop_after=3,
                                   report=lambda line: print(line, flush=True))
    store = index_dir / "other-tlds.parquet"
    con.execute(f"COPY rows TO '{store}' (FORMAT parquet)")
    con.close()
    return store, failed


def row(domains, found) -> dict:
    n = len(domains)

    def pct(k):
        return round(100 * k / n, 1) if n else 0.0
    in_archive = [d for d in domains if d in found]
    ok = [d for d in in_archive if found[d]["ok_pages"]]
    imp = [d for d in in_archive if found[d]["impressum"]]
    imp_or_k = [d for d in in_archive if found[d]["impressum"] or found[d]["kontakt"]]
    return {"firms": n, "not_de": sum(1 for d in domains if not d.endswith(".de")),
            "in_archive": [len(in_archive), pct(len(in_archive))],
            "good_page": [len(ok), pct(len(ok))],
            "impressum": [len(imp), pct(len(imp))],
            "impressum_or_kontakt": [len(imp_or_k), pct(len(imp_or_k))],
            "impressum_de": pct_of([d for d in domains if d.endswith(".de")], imp),
            "impressum_not_de": pct_of([d for d in domains if not d.endswith(".de")], imp)}


def pct_of(group, hits) -> list:
    k = len(set(group) & set(hits))
    return [k, len(group), round(100 * k / len(group), 1) if group else 0.0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--crawl", default="CC-MAIN-2026-47")
    args = ap.parse_args()
    index_dir = PROJEKT / "laeufe" / "lead-engine" / "cc-index" / args.crawl
    OUT.mkdir(parents=True, exist_ok=True)

    final, passed, every = test_set()
    wanted = set(every) | {d for s in final.values() for d in s}
    de = sorted(d for d in wanted if d.endswith(".de"))
    other = sorted(d for d in wanted if not d.endswith(".de"))
    print(f"test set: {len(wanted)} domains ({len(de)} .de, {len(other)} other)")

    de_files = [str(index_dir / Path(f["url"]).name)
                for f in json.loads((index_dir / "de-files.json").read_text())]
    missing = [f for f in de_files if not Path(f).exists()]
    if missing:
        print(f"STOP: {len(missing)} of the .de index files are not on disk yet")
        return 1
    con = duckdb.connect()
    started = time.monotonic()
    found = cov.archive_coverage(con, de_files, de)
    print(f".de: {len(de)} domains looked up on disk in {time.monotonic() - started:.0f} s")

    ranges = all_ranges(args.crawl, index_dir)
    store, failed = fetch_other_rows(other, ranges, index_dir)
    found.update(cov.archive_coverage(con, [str(store)], other) if store.exists() else {})
    print(f"other endings: {len(other)} domains, {len(failed)} could not be looked up")

    result = {"when": datetime.now().isoformat(timespec="seconds"), "crawl": args.crawl,
              "not_looked_up": sorted(failed), "profiles": {}}
    for profile in LISTS:
        group = sorted(final[profile] | passed[profile])
        result["profiles"][profile] = {"known": row(group, found),
                                       "final_lists_only": row(sorted(final[profile]), found)}
    result["every_zone30_firm"] = row(sorted(every), found)

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (OUT / f"coverage-{stamp}.json").write_text(json.dumps(result, indent=1))
    with (OUT / f"coverage-{stamp}.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["domain", "profiles", "on_final_list", "in_archive", "ok_pages",
                         "impressum", "kontakt"])
        for d in sorted(wanted):
            info = found.get(d, {})
            writer.writerow([d, "+".join(p for p in LISTS if d in final[p] | passed[p]),
                             any(d in final[p] for p in LISTS), d in found,
                             info.get("ok_pages", 0), info.get("impressum", False),
                             info.get("kontakt", False)])

    print("\n                    firms  not .de  in archive   good page    Impressum   Imp.+Kontakt")
    lines = [(f"{p} (known)", result["profiles"][p]["known"]) for p in LISTS]
    lines += [(f"{p} (FERTIG only)", result["profiles"][p]["final_lists_only"]) for p in LISTS]
    lines.append(("every zone 30 firm", result["every_zone30_firm"]))
    for label, r in lines:
        print(f"  {label:18} {r['firms']:5}  {r['not_de']:7}  "
              + "  ".join(f"{r[k][0]:5} {r[k][1]:5}%" for k in
                          ("in_archive", "good_page", "impressum", "impressum_or_kontakt")))
    r = result["every_zone30_firm"]
    print(f"\nImpressum, every zone 30 firm: .de {r['impressum_de'][2]} % "
          f"({r['impressum_de'][0]}/{r['impressum_de'][1]}), other {r['impressum_not_de'][2]} % "
          f"({r['impressum_not_de'][0]}/{r['impressum_not_de'][1]})")
    print(f"written: {OUT / f'coverage-{stamp}.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
