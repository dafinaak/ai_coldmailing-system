"""Does the archive hold a firm, and where is its Impressum? (Lead Engine,
phase 0 steps 0.1c and 0.1d; 15.12.2026)

Works on Common Crawl's index files, local or remote (DuckDB). A page
counts only with the answer 200: a 404 or a redirect is no page.
"""
from __future__ import annotations

import re
import time

import duckdb

from lead_engine.cc_index import Brake

TWO_PART_ENDINGS = {"co.at", "or.at", "co.uk", "org.uk", "com.tr", "com.au",
                    "co.nz", "com.br", "co.jp"}
IMPRESSUM = "impressum|imprint"
KONTAKT = "kontakt|contact|ueber-uns|uber-uns|about|team"
# The home page (phase 5, docs/lead-engine-faza5-plan-2026-12-21.md, V6):
# the root, an index file, "home" or "startseite" - also below /de/ or
# /en/. Read on the path in small letters, whole.
HOME = (r"^/?(?:(?:de|en)/?)?(?:(?:index|home|startseite)"
        r"(?:\.(?:html?|php))?/?)?$")


def registered_domain(value: str) -> str:
    """'https://www.Firma.de/x', 'web.firma.de' and 'firma.de' -> 'firma.de'."""
    host = re.sub(r"^[a-z][a-z0-9+.\-]*://", "", (value or "").strip().casefold())
    host = re.split(r"[/?#:]", host)[0].strip(".")
    labels = [label for label in host.split(".") if label]
    if len(labels) < 2:
        return host
    keep = 3 if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_PART_ENDINGS else 2
    return ".".join(labels[-keep:])


def page_kind(path: str):
    """'impressum', 'kontakt' or None, by the page's path."""
    path = (path or "").casefold()
    if re.search(IMPRESSUM, path):
        return "impressum"
    if re.search(KONTAKT, path):
        return "kontakt"
    return None


def surt_range(domain: str) -> tuple[str, str]:
    """The url_surtkey range of a domain and all its subdomains:
    'firma.com' -> ('com,firma)', 'com,firma,~')."""
    key = ",".join(reversed(registered_domain(domain).split(".")))
    return f"{key})", f"{key},~"


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _in_list(domains) -> str:
    return ", ".join(_quote(d) for d in sorted(set(domains)))


def domain_rows_sql(source: str, domain: str, columns: str) -> str:
    """The query for the rows of one domain and its subdomains in one index
    file (a local path or an archive address).

    The key range comes first: the index files are sorted by url_surtkey,
    so the reader skips every part of the file outside the range. With the
    domain test alone it reads the whole file (about 600 MB at the
    archive, about 60 s); with the range, about 1 MB in under a second
    (measured 15.12.2026). The domain test keeps the rows the same as
    archive_coverage's: a host under the domain that counts as a domain
    of its own stays out."""
    lo, hi = surt_range(domain)
    return (f"SELECT {columns} FROM read_parquet({_quote(source)}) "
            f"WHERE url_surtkey BETWEEN {_quote(lo)} AND {_quote(hi)} "
            f"AND url_host_registered_domain = {_quote(registered_domain(domain))}")


ROW_TYPES = {"url_surtkey": "VARCHAR", "url_host_registered_domain": "VARCHAR",
             "url_path": "VARCHAR", "fetch_status": "SMALLINT", "fetch_time": "TIMESTAMPTZ",
             "warc_filename": "VARCHAR", "warc_record_offset": "BIGINT",
             "warc_record_length": "BIGINT"}


def store_domain_rows(con, pairs, *, pause=time.sleep, wait=0.5, wait_after_failure=60,
                      stop_after=3, report=print) -> list:
    """Read the rows of each (index file, domain) pair into the table rows of
    con, one lookup at a time, with a short wait between them.

    A pair's rows and its line in the table done are written in one step:
    a run that is stopped neither loses a pair nor stores one twice, and
    the next run skips the pairs that are done.

    The pace is cc_index.Brake's: after a failed lookup the wait is longer,
    and stop_after failures in a row stop the run (15.12.2026: blocked with
    "403", the first version went on asking 200 more times). Returns the
    domains not looked up in this run, failed or not tried; they are asked
    again next time."""
    con.execute("CREATE TABLE IF NOT EXISTS rows ("
                + ", ".join(f"{name} {kind}" for name, kind in ROW_TYPES.items()) + ")")
    con.execute("CREATE TABLE IF NOT EXISTS done (domain VARCHAR, file VARCHAR, "
                "rows BIGINT, seconds DOUBLE)")
    done = {(source, domain) for domain, source in
            con.execute("SELECT domain, file FROM done").fetchall()}
    todo = sorted(set(pairs) - done)
    failed, brake = set(), Brake(wait, wait_after_failure, stop_after)
    started = time.monotonic()
    for number, (source, domain) in enumerate(todo, 1):
        began = time.monotonic()
        try:
            con.execute("BEGIN TRANSACTION")
            found = con.execute("INSERT INTO rows "
                                + domain_rows_sql(source, domain, ", ".join(ROW_TYPES))
                                ).fetchall()[0][0]
            con.execute("INSERT INTO done VALUES (?, ?, ?, ?)",
                        [domain, source, found, round(time.monotonic() - began, 2)])
            con.execute("COMMIT")
        except duckdb.Error as error:
            try:
                con.execute("ROLLBACK")
            except duckdb.Error:
                pass
            failed.add(domain)
            report(f"  [{number}/{len(todo)}] FAILED {domain} in {source}: {str(error)[-160:]}")
            next_wait = brake.failed()
            if next_wait is None:
                report(f"  STOPPED after {brake.in_a_row} failed lookups in a row: the archive "
                       f"refuses. {len(todo) - number} lookups not tried; run again later.")
                return sorted(failed | {d for _, d in todo[number:]})
            if number < len(todo):
                pause(next_wait)
            continue
        next_wait = brake.ok()
        if number % 25 == 0 or number == len(todo):
            report(f"  [{number}/{len(todo)}] lookups done, {time.monotonic() - started:.0f} s")
        if number < len(todo):
            pause(next_wait)
    return sorted(failed)


def archive_coverage(con, files, domains) -> dict:
    """domain -> pages, ok_pages, impressum, kontakt (only domains the files
    hold at all)."""
    if not domains:
        return {}
    rows = con.execute(f"""
        SELECT url_host_registered_domain, count(*),
               count(*) FILTER (WHERE fetch_status = 200),
               bool_or(fetch_status = 200
                       AND regexp_matches(lower(url_path), '{IMPRESSUM}')),
               bool_or(fetch_status = 200
                       AND regexp_matches(lower(url_path), '{KONTAKT}'))
        FROM read_parquet(?)
        WHERE url_host_registered_domain IN ({_in_list(domains)})
        GROUP BY 1""", [list(files)]).fetchall()
    return {d: {"pages": int(pages), "ok_pages": int(ok), "impressum": bool(imp),
                "kontakt": bool(kontakt)}
            for d, pages, ok, imp, kontakt in rows}


def combine(results) -> dict:
    """Several crawls' archive_coverage for the same domains, as one: the
    pages add up, and a page kind counts when any crawl has it."""
    out = {}
    for result in results:
        for domain, info in result.items():
            have = out.setdefault(domain, {"pages": 0, "ok_pages": 0, "impressum": False,
                                           "kontakt": False})
            have["pages"] += info["pages"]
            have["ok_pages"] += info["ok_pages"]
            have["impressum"] = have["impressum"] or info["impressum"]
            have["kontakt"] = have["kontakt"] or info["kontakt"]
    return out


def impressum_copies(con, files, domains) -> dict:
    """domain -> the newest good (200) Impressum copy and where its record
    lies in the archive: warc_filename, offset, length."""
    if not domains:
        return {}
    rows = con.execute(f"""
        SELECT d, url_path, fetch_time, warc_filename, warc_record_offset,
               warc_record_length
        FROM (SELECT url_host_registered_domain AS d, url_path, fetch_time,
                     warc_filename, warc_record_offset, warc_record_length,
                     row_number() OVER (PARTITION BY url_host_registered_domain
                                        ORDER BY fetch_time DESC, length(url_path)) AS n
              FROM read_parquet(?)
              WHERE url_host_registered_domain IN ({_in_list(domains)})
                AND fetch_status = 200
                AND regexp_matches(lower(url_path), '{IMPRESSUM}'))
        WHERE n = 1""", [list(files)]).fetchall()
    return {d: {"url_path": path, "fetch_time": str(when), "warc_filename": name,
                "warc_record_offset": int(offset), "warc_record_length": int(length)}
            for d, path, when, name, offset, length in rows}
