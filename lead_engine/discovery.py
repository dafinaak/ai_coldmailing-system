"""Phase 3: what the free sources find, in one common form (20.12.2026).

Plan: docs/lead-engine-faza3-plan-2026-12-18.md, approved by Dafina on
20.12.2026 with its recommendations V1-V7.

The three sources of the discovery - Common Crawl (lead_engine/
discovery_cc.py), OpenStreetMap (discovery_osm.py) and Overture
(discovery_overture.py) - turn what they find into Candidate rows. This
module writes them into source_record: one row per source and id inside
the source, with the run that wrote it (discovery_run).

What this phase does not do (V4-V6):

- it does not read Impressum pages; it keeps where they lie (phase 4);
- it creates no company and no firma_uid, and merges nothing (phase 5). A
  candidate is linked to a company only when an active company has the
  same domain - the strong evidence of AGENTS.md (15.12.2026). A link that
  is there is never taken away here;
- the page of a platform (Facebook, directories ...) is no website of the
  firm: the candidate has no domain, the link stays in raw.

How a second reading behaves:

- the same reading again changes nothing;
- Common Crawl: raw["seen"] keeps the numbers of every (crawl, index file)
  that saw a host; raw["impressum"], raw["kontakt"] and (since phase 5)
  raw["home"] keep the best page of each kind of all of them - the newest. Every reading keeps the better
  of the stored page and its own, so crawls read in any order give the
  same row. The row shows the Impressum page, else the Kontakt page;
- OpenStreetMap and Overture: a newer reading (a newer extract or
  release) replaces the row, an older one leaves it as it is;
- a row another kind of run wrote (phase 2's history import, or anything
  without a run) is never changed.

A run reads one thing - a crawl, a release, an extract - in steps
(lead_engine/jobs.py): one index file, one tile of the map, one file. A
run that is cut off goes on where it stopped the next time it is started;
a run that is done is not read again, unless it is asked for (again=True):
that is how a second reading is shown to change nothing.

Everything a run must leave alone - the companies, the rows of phase 2,
every other table - is counted with a checksum before and after the run
(fingerprint); a run during which any of it changed fails and says so.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from itertools import batched
import json
import re
import time
from typing import Callable, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from lead_engine import clean, jobs
from lead_engine.models import Base

SOURCES = ("common_crawl", "osm", "overture")
BATCH = 1000
# What a run writes: its own rows of these tables. job_item is the queue
# of the steps, not data: other kinds of jobs may change it meanwhile.
OWN_TABLES = ("discovery_run", "source_record", "job_item")


class DiscoveryRefused(RuntimeError):
    """The discovery stops before it writes anything wrong."""


@dataclass(frozen=True)
class Candidate:
    """What one source says about one firm, ready for source_record.

    domain is cleaned (lead_engine/clean.py) and None when the firm has no
    website of its own. postcode is the one THIS source gives, as it gives
    it: a firm belongs to a zone through the sources that place it there.
    """
    source: str
    source_id: str
    domain: Optional[str] = None
    url: Optional[str] = None
    postcode: Optional[str] = None
    fetched_at: Optional[datetime] = None
    crawl: Optional[str] = None
    content_digest: Optional[str] = None
    raw: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.source not in SOURCES:
            raise ValueError(f"unknown discovery source {self.source!r}; "
                             f"known: {', '.join(SOURCES)}")
        if not self.source_id:
            raise ValueError("a candidate needs the id it has in its source")
        if self.domain is not None and clean.domain(self.domain) != self.domain:
            raise ValueError(f"domain {self.domain!r} is not cleaned "
                             "(lead_engine/clean.py)")
        if self.fetched_at is not None and self.fetched_at.tzinfo is None:
            raise ValueError("fetched_at needs its time zone")

    def row(self) -> dict:
        return {"source": self.source, "source_id": self.source_id,
                "domain": self.domain, "url": self.url,
                "postcode": self.postcode, "crawl": self.crawl,
                "fetched_at": (None if self.fetched_at is None
                               else self.fetched_at.isoformat()),
                "content_digest": self.content_digest, "raw": self.raw}


# ------------------------------------------------------------ websites

@cache
def _platform_domains() -> tuple:
    # Imported here, not at the top: the Lead Engine image holds only the
    # package lead_engine/ (deploy/Dockerfile.lead-engine), and the package
    # must stay importable there - as in history_import.
    from pipeline.sources.overture import PLATFORM_DOMAINS
    return tuple(PLATFORM_DOMAINS)


def is_platform(domain) -> bool:
    """A page of a platform (Facebook, directories ...), not of a firm. The
    list is the one of pipeline/sources/overture.py, which grows with
    evidence: one list for the old chain and the Lead Engine."""
    return bool(domain) and any(domain == p or domain.endswith("." + p)
                                for p in _platform_domains())


def website_domain(url) -> Optional[str]:
    """The firm's domain from its website; None without a website of its
    own (none, not a domain, or a platform page)."""
    found = clean.domain(url)
    return None if found is None or is_platform(found) else found


_POSTCODE = re.compile(r"(?<![0-9A-Z])\d{5}(?![0-9A-Z])")


def german_postcode(text) -> Optional[str]:
    """The German postal code in what a source wrote: '30159', 'D-30159'
    and '30159 Hannover' all are 30159; None when there is none. Read as
    pipeline/sources/overture.py reads a code for a zone."""
    found = _POSTCODE.search((text or "").strip().upper())
    return found.group(0) if found else None


# --------------------------------------------------------- Common Crawl

def _when(text_value) -> datetime:
    return datetime.fromisoformat(text_value)


def _page_rank(page):
    """Newest first; then the shorter address (the main Impressum rather
    than a page below it); then the address itself, so that the choice
    never depends on the order the pages were read in."""
    return (_when(page["fetch_time"]), -len(page["url"]), page["url"])


def best_page(*pages):
    """The best of the pages given - the newest - or None. Empty ones are
    skipped."""
    found = [page for page in pages if page]
    return max(found, key=_page_rank) if found else None


def common_crawl_candidate(host: str, registered_domain, seen: dict,
                           impressum=None, kontakt=None,
                           home=None) -> Candidate:
    """The row of one host: a website, e.g. firma.de or firma.jimdo.de.

    seen: the numbers of every index file that saw the host -
          {"<crawl>/<index file>": {"pages", "ok_pages", "last_fetch",
                                    "impressum": bool, "kontakt": bool,
                                    "home": bool}}
    impressum, kontakt, home: the best page of each kind of all of them, or
          None - {"url", "crawl", "fetch_time", "warc_filename",
          "warc_record_offset", "warc_record_length", "digest"}. The home
          page (phase 5) is kept for the profile; the row shows the
          Impressum, else the Kontakt page, never the home page.
    Times are ISO texts with their zone.
    """
    if not seen:
        raise ValueError(f"{host}: a Common Crawl row needs what was seen")
    page = impressum or kontakt
    if page:
        url, crawl = page["url"], page["crawl"]
        fetched, digest = _when(page["fetch_time"]), page.get("digest")
    else:
        newest = max(seen, key=lambda key: (_when(seen[key]["last_fetch"]),
                                            key))
        url, crawl, digest = None, newest.split("/", 1)[0], None
        fetched = _when(seen[newest]["last_fetch"])
    raw = {"registered_domain": registered_domain,
           "crawls": sorted({key.split("/", 1)[0] for key in seen}),
           "pages": sum(entry["pages"] for entry in seen.values()),
           "ok_pages": sum(entry["ok_pages"] for entry in seen.values()),
           "impressum": impressum, "kontakt": kontakt, "home": home,
           "seen": {key: seen[key] for key in sorted(seen)}}
    return Candidate("common_crawl", host, domain=host, url=url,
                     fetched_at=fetched, crawl=crawl, content_digest=digest,
                     raw=raw)


def merged(stored: Optional[dict], candidate: Candidate) -> Optional[Candidate]:
    """What to write for a candidate, given its stored row (or None).

    None: the stored row stays as it is (an older reading of OSM or
    Overture). Common Crawl adds what the reading saw to what was seen
    before - an index file read again replaces its own numbers - and keeps
    the better of the stored and the new page of each kind."""
    if stored is None:
        return candidate
    if candidate.source == "common_crawl":
        old, new = stored.get("raw") or {}, candidate.raw
        return common_crawl_candidate(
            candidate.source_id,
            new.get("registered_domain") or old.get("registered_domain"),
            {**(old.get("seen") or {}), **new["seen"]},
            best_page(old.get("impressum"), new.get("impressum")),
            best_page(old.get("kontakt"), new.get("kontakt")),
            best_page(old.get("home"), new.get("home")))
    before = stored.get("fetched_at")
    if (before is not None and candidate.fetched_at is not None
            and candidate.fetched_at < before):
        return None
    return candidate


# ------------------------------------------------------------- writing

_STORED = """
SELECT s.source_id, s.raw, s.fetched_at, r.source AS run_source
FROM source_record s
LEFT JOIN discovery_run r ON r.id = s.discovery_run_id
WHERE s.source = :source AND s.source_id = ANY(CAST(:ids AS text[]))
FOR UPDATE OF s
"""

# A row of this kind of run follows the newer reading; a link to a company
# is filled when it is missing and never taken away; any other row stays.
_WRITE = """
INSERT INTO source_record AS s (source, source_id, firma_uid, domain, url,
                                postcode, crawl, fetched_at, content_digest,
                                raw, discovery_run_id)
SELECT r.source, r.source_id, c.firma_uid, r.domain, r.url, r.postcode,
       r.crawl, r.fetched_at, r.content_digest, r.raw, CAST(:run AS bigint)
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    source text, source_id text, domain text, url text, postcode text,
    crawl text, fetched_at timestamptz, content_digest text, raw jsonb)
LEFT JOIN company c ON c.domain = r.domain AND c.merged_into IS NULL
ON CONFLICT (source, source_id) DO UPDATE SET
    firma_uid = COALESCE(s.firma_uid, EXCLUDED.firma_uid),
    domain = EXCLUDED.domain, url = EXCLUDED.url,
    postcode = EXCLUDED.postcode, crawl = EXCLUDED.crawl,
    fetched_at = EXCLUDED.fetched_at,
    content_digest = EXCLUDED.content_digest, raw = EXCLUDED.raw,
    discovery_run_id = EXCLUDED.discovery_run_id
WHERE s.discovery_run_id IN (SELECT id FROM discovery_run
                             WHERE source = :run_source)
  AND (s.firma_uid, s.domain, s.url, s.postcode, s.crawl, s.fetched_at,
       s.content_digest, s.raw)
      IS DISTINCT FROM (COALESCE(s.firma_uid, EXCLUDED.firma_uid),
                        EXCLUDED.domain, EXCLUDED.url, EXCLUDED.postcode,
                        EXCLUDED.crawl, EXCLUDED.fetched_at,
                        EXCLUDED.content_digest, EXCLUDED.raw)
RETURNING (xmax = 0)
"""

# Every row a reading saw, changed or not, carries the moment (phase 9,
# V4): a place a newer reading no longer has keeps an older one. Only the
# rows of this kind of run - the others belong to another job.
_SEEN = """
UPDATE source_record SET last_seen_at = now()
WHERE source = :source AND source_id = ANY(CAST(:ids AS text[]))
  AND discovery_run_id IN (SELECT id FROM discovery_run
                           WHERE source = :source)
"""

_COUNT = """
SELECT count(*),
       count(*) FILTER (WHERE firma_uid IS NOT NULL AND discovery_run_id IN (
           SELECT id FROM discovery_run WHERE source = :source))
FROM source_record
WHERE source = :source AND source_id = ANY(CAST(:ids AS text[]))
"""

# One writer per source at a time, until its transaction ends: a host can
# lie in two index files, and two steps writing it at once would each merge
# what was seen without the other's reading.
_ONE_WRITER = "SELECT pg_advisory_xact_lock(hashtext(:name))"


def _empty_counts() -> dict:
    return {"candidates": 0, "inserted": 0, "updated": 0, "unchanged": 0,
            "older_reading": 0, "other_job": 0, "linked": 0}


def _start(connection, source, run_id):
    """Before the first row: the run must be a running run of the source;
    then the source's writers wait for each other (_ONE_WRITER)."""
    run_source = connection.scalar(text(
        "SELECT source FROM discovery_run WHERE id = :id "
        "AND status = 'running'"), {"id": run_id})
    if run_source != source:
        raise DiscoveryRefused(f"run {run_id} is not a running {source} run "
                               f"(found: {run_source})")
    connection.execute(text(_ONE_WRITER),
                       {"name": f"lead_engine.discovery.{source}"})


def write(connection, candidates, run_id) -> dict:
    """Write the candidates of one source in the caller's transaction.

    candidates: any iterable, also a generator. It is read in parts of
    BATCH, so that a big index file never has to be in memory at once.

    Refuses when the run is not a running run of the candidates' source,
    when they come from two sources, when one id comes twice, or when a row
    is missing after writing. The caller's transaction is then not
    committed, and nothing of it is stored. Returns the counts: new,
    updated, unchanged, kept because the stored reading is newer, left to
    another job, and how many rows of this kind of run are linked to a
    company.
    """
    counts = _empty_counts()
    source, ids_seen = None, set()
    for part in batched(candidates, BATCH):
        if source is None:
            source = part[0].source
            _start(connection, source, run_id)
        others = sorted({c.source for c in part} - {source})
        if others:
            raise DiscoveryRefused(f"one source per write: {source} and "
                                   f"{', '.join(others)}")
        ids = [c.source_id for c in part]
        twice = sorted({i for i, n in Counter(ids).items() if n > 1}
                       | (set(ids) & ids_seen))
        if twice:
            raise DiscoveryRefused(f"{len(twice)} id(s) come twice, e.g. "
                                   f"{', '.join(twice[:5])}; nothing is "
                                   f"stored")
        ids_seen.update(ids)
        counts["candidates"] += len(part)

        stored = {row.source_id: row._asdict() for row in connection.execute(
            text(_STORED), {"source": source, "ids": ids})}
        rows = []
        for candidate in part:
            before = stored.get(candidate.source_id)
            if before is not None and before["run_source"] != source:
                counts["other_job"] += 1
                continue
            after = merged(before, candidate)
            if after is None:
                counts["older_reading"] += 1
                continue
            rows.append(after.row())
        if rows:
            result = connection.execute(text(_WRITE), {
                "rows": json.dumps(rows, ensure_ascii=False),
                "run": run_id, "run_source": source})
            for (new,) in result:
                counts["inserted"] += bool(new)
                counts["updated"] += not new
            connection.execute(text(_SEEN), {
                "source": source,
                "ids": [row["source_id"] for row in rows]})
        found, linked = connection.execute(text(_COUNT), {
            "source": source, "ids": ids}).one()
        if found != len(ids):
            raise DiscoveryRefused(f"check: {len(ids) - found} of {len(ids)} "
                                   f"{source} rows are missing after "
                                   f"writing; nothing is stored")
        counts["linked"] += linked
    counts["unchanged"] = (counts["candidates"] - counts["older_reading"]
                           - counts["other_job"] - counts["inserted"]
                           - counts["updated"])
    return counts


# ---------------------------------------------------------------- runs

def kind_of(source: str) -> str:
    """The job kind (lead_engine/jobs.py) whose steps read a source."""
    return f"discover_{source}"


def register(source, read_step):
    """Make read_step the job step of a source. read_step(payload) reads one
    piece - an index file, a tile, a file - and returns (candidates,
    numbers); the step writes the candidates in its own transaction and
    keeps the numbers next to the counts of the writing."""
    @jobs.handler(kind_of(source))
    def step(session, item):
        candidates, numbers = read_step(item.payload)
        # Written first: a source that reads lazily fills its numbers while
        # the candidates are written.
        written = write(session.connection(), candidates,
                        item.payload["run_id"])
        return {**numbers, **written}
    return step


def dry_run(job, read_step) -> dict:
    """Read every step of a job and count what it found, without writing
    anything and without a database."""
    results = []
    for _key, payload in job.steps:
        candidates, numbers = read_step(payload)
        found = sum(1 for _ in candidates)
        results.append({**numbers, "candidates": found})
    return {"source": job.source, "key": job.key, "steps": len(job.steps),
            "dry_run": True, "params": job.params, "counts": add_up(results)}


def start_run(connection, source, key, params) -> int:
    return connection.scalar(text(
        "INSERT INTO discovery_run (source, params) "
        "VALUES (:source, CAST(:params AS jsonb)) RETURNING id"), {
            "source": source,
            "params": json.dumps({"key": key, **params}, default=str)})


def last_run(connection, source, key) -> Optional[dict]:
    """The newest run of a source that read this key, or None."""
    row = connection.execute(text(
        "SELECT id, status, counts FROM discovery_run "
        "WHERE source = :source AND params->>'key' = :key "
        "ORDER BY id DESC LIMIT 1"), {"source": source, "key": key}).first()
    return None if row is None else row._asdict()


def finish_run(connection, run_id, status, counts, errors=()):
    connection.execute(text(
        "UPDATE discovery_run SET status = :status, "
        "counts = CAST(:counts AS jsonb), errors = CAST(:errors AS jsonb), "
        "completed_at = now() WHERE id = :id AND status = 'running'"), {
            "id": run_id, "status": status,
            "counts": json.dumps(counts, default=str),
            "errors": json.dumps(list(errors), default=str)})


def fingerprint(connection) -> dict:
    """Rows and a checksum of everything a run of the discovery must leave
    as it is: every table but its own, and of its own tables the rows that
    are not the discovery's - phase 2's history import above all."""
    ours = ", ".join(f"'{source}'" for source in SOURCES)
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in OWN_TABLES}
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source NOT IN ({ours}))")
    parts["source_record"] = (
        "(SELECT s.* FROM source_record s LEFT JOIN discovery_run r "
        "ON r.id = s.discovery_run_id "
        f"WHERE r.source IS NULL OR r.source NOT IN ({ours}))")
    return checksum(connection, parts)


def checksum(connection, parts: dict) -> dict:
    """Rows and an md5 of each part: {name: a table, or "(SELECT ...)"}.
    The order of the rows does not matter."""
    found = {}
    for name, rows in sorted(parts.items()):
        count, digest = connection.execute(text(
            "SELECT count(*), md5(coalesce(string_agg(md5(t::text), '' "
            f"ORDER BY md5(t::text)), '')) FROM {rows} t")).one()
        found[name] = {"rows": count, "md5": digest}
    return found


def add_up(results) -> dict:
    """The counts of every step of a run, added up: numbers are summed, a
    dict of numbers key by key; anything else is left out."""
    total = {}
    for result in results:
        for key, value in (result or {}).items():
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                total[key] = total.get(key, 0) + value
            elif isinstance(value, dict):
                total[key] = add_up([total.get(key) or {}, value])
    return total


@dataclass
class Job:
    """What one run reads, in steps.

    key: what is read - a crawl, a release, an extract; a run of the same
    source and key that is done is not read again, unless run_job is asked
    to (again=True).
    steps: [(item key, payload)]; the run id is added to every payload.
    params: what the run asked for, kept at the run.
    """
    source: str
    key: str
    steps: list
    params: dict = field(default_factory=dict)


def _step_results(connection, kind, job_key):
    rows = connection.execute(text(
        "SELECT status, result, last_error, item_key FROM job_item "
        "WHERE job_kind = :kind AND job_key = :key ORDER BY id"),
        {"kind": kind, "key": job_key}).all()
    done = [row.result for row in rows if row.status == "done"]
    errors = [f"{row.item_key}: {row.last_error}" for row in rows
              if row.status == "failed"]
    return done, errors


CHANGED_OUTSIDE = ("data this run must leave alone changed during the run "
                   "- find out what changed it before going on")


def _note(connection, run_id, problem):
    """A problem of a run, kept at the run at once: a later start that
    finishes the run cannot end it as done."""
    connection.execute(text(
        "UPDATE discovery_run SET errors = errors || CAST(:problem AS jsonb) "
        "WHERE id = :id AND status = 'running'"),
        {"id": run_id, "problem": json.dumps([problem])})


def _noted(connection, run_id) -> list:
    return list(connection.scalar(text(
        "SELECT errors FROM discovery_run WHERE id = :id"), {"id": run_id}))


def run_job(url, job: Job, *, make_backup: Callable[[], dict],
            seconds=None, kind=None, again=False, sources=SOURCES,
            guard=None, should_stop=None, prepare=None, wait=False) -> dict:
    """Read a source into the Lead Engine database, step by step.

    A run of the same source and key that is done is not read again, unless
    again is set: then it is read once more as a new run, which shows that
    a second reading changes nothing. A run that was cut off goes on where
    it stopped; one that failed is read again as a new run. make_backup is
    called before anything is written - a run without it is refused
    (AGENTS.md: a backup before every import). Before and after writing,
    everything the run must leave alone is counted (fingerprint): if any of
    it changed, the run fails. seconds: how long to work at most; what is
    left waits for the next start. Returns the report: numbers only.

    The runs of phase 4 (lead_engine/impressum_fetch.py,
    impressum_store.py, live_crawl.py, impressum_ai.py) use the same way,
    with their own sources, their own guard - what they must leave alone,
    counted like fingerprint - and should_stop: the archive refused, the
    AI's budget is spent; the steps that are left wait for the next start.
    prepare(connection, job, run_id) is called once a run has its row,
    after the backup and the first count: the live visit notes there every
    website that waits (crawl_job), the AI counts what the run spent at its
    earlier starts. wait: the steps that wait (jobs.Later) are waited for
    within seconds, not left for the next start - the checks of phase 6,
    whose mail servers say "try again later".
    """
    guard = guard or fingerprint
    if job.source not in sources:
        raise DiscoveryRefused(f"unknown discovery source {job.source!r}")
    if make_backup is None:
        raise DiscoveryRefused("a backup is made before every run that "
                               "writes (AGENTS.md); run_job needs make_backup")
    kind = kind or kind_of(job.source)
    if kind not in jobs.kinds():
        raise DiscoveryRefused(f"no step handler for {kind!r}; import the "
                               "source's module first")
    started = time.monotonic()
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            last = last_run(connection, job.source, job.key)
        if last is not None and last["status"] == "done" and not again:
            return {"source": job.source, "key": job.key,
                    "run_id": last["id"], "status": "done",
                    "already_done": True, "counts": last["counts"]}
        report = {"source": job.source, "key": job.key,
                  "backup": make_backup()}
        with engine.begin() as connection:
            before = guard(connection)
            if last is not None and last["status"] == "running":
                run_id, report["resumed"] = last["id"], True
            else:
                params = {**job.params, "steps": len(job.steps),
                          "backup": report["backup"]}
                if last is not None and last["status"] == "done":
                    params["read_again"] = last["id"]
                run_id = start_run(connection, job.source, job.key, params)
                report["resumed"] = False
            if prepare is not None:
                prepare(connection, job, run_id)
        report["run_id"] = run_id
        job_key = f"run-{run_id}"
        with Session(engine) as session:
            report["steps_added"] = jobs.enqueue(
                session, kind, job_key,
                [(item_key, {**payload, "run_id": run_id})
                 for item_key, payload in job.steps])
            session.commit()
            report["worked"] = dict(jobs.drain(session, kind, job_key,
                                               seconds=seconds,
                                               should_stop=should_stop,
                                               wait=wait))
            report["progress"] = jobs.progress(session, kind, job_key)
        with engine.begin() as connection:
            done, failed_steps = _step_results(connection, kind, job_key)
            report["counts"] = add_up(done)
            after = guard(connection)
            changed = sorted(name for name in after.keys() | before.keys()
                             if after.get(name) != before.get(name))
            report["others"] = after
            report["others_unchanged"] = not changed
            if changed:
                _note(connection, run_id,
                      f"{CHANGED_OUTSIDE}: {', '.join(changed)}")
            # What an earlier start of this run noticed counts as well.
            errors = _noted(connection, run_id) + failed_steps
            if report["progress"]["pending"]:
                report["status"] = "running"
            else:
                report["status"] = "failed" if errors else "done"
                finish_run(connection, run_id, report["status"],
                           report["counts"], errors)
            report["errors"] = errors
            # The time and the disk of the run, for the report of phase 3.
            report["source_record_bytes"] = connection.scalar(text(
                "SELECT pg_total_relation_size('source_record')"))
        report["seconds"] = round(time.monotonic() - started, 1)
    finally:
        engine.dispose()
    return report
