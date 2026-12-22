"""Phase 4: the command of the Impressum (21.12.2026).

    .venv/bin/python werkzeuge/lead-engine-impressum.py fetch --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py live --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py read --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py compare --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py ai --zone 30 --dry-run

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

fetch    the Impressum pages of the firms and candidates (V1) from the
         archive, one a second, into the table page (lead_engine/
         impressum_fetch.py). After three refusals in a row the run stops by
         itself; started again later, it goes on where it stopped.
live     the websites the archive has no page of, visited themselves (V4,
         lead_engine/live_crawl.py): robots.txt obeyed, one request at a
         time per website. Only with Dafina's word, every time; the first
         visit is zone 30. Without --zone it needs --all.
read     the newest page of each firm read with the rules, into
         source_record and, for the firms we have, into their persons,
         e-mails and fields (lead_engine/impressum_store.py). --only-new
         (phase 9): only the pages not read with these rules yet.
compare  step 9: the heads the rules found against those of the old chain,
         firm by firm (reads only). The rules are good enough when they find
         the same head at 90 % of the firms where the old chain found one.
ai       the pages the rules read without a sure head, read by the AI
         (V6, lead_engine/impressum_ai.py): it costs money, so only with
         Dafina's word and a budget (--budget-usd), every time. --dry-run
         counts the pages and what they cost at most. Without --zone it
         needs --all.

Without --zone a run takes every firm and candidate. --profile narrows the
postcodes of a zone to those profiles (default: all three).

A run that writes first backs up the Lead Engine database and restores the
backup once as a proof. Everything it must leave alone is counted before and
after; a run during which any of it changed fails. --dry-run only counts:
no backup, nothing written (fetch: what would be fetched and how long it
takes; read: what the rules read on the pages that are there). --minutes
stops a run after that long; started again it goes on. What was done is not
done again, except with --again: the proof that a second run changes
nothing.

Nothing is sent. Only live visits websites, and only ai pays (the AI's
questions): both only with Dafina's word.

The report goes to laeufe/lead-engine/phase4/, readable only by its owner:
the comparison names persons, so it stays on this machine.

Exit codes: 0 done, 2 not finished yet (start it again), 1 failed or
refused, or something the run must leave alone changed.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from sqlalchemy import create_engine, exc, text
from sqlalchemy.pool import NullPool

from lead_engine import backup, discover_command, discovery, settings
from lead_engine import impressum_ai, impressum_fetch, impressum_nlp
from lead_engine import impressum_store, live_crawl, pages

PROFILES = discover_command.PROFILES
DONE, NOT_FINISHED, FAILED = (discover_command.DONE,
                              discover_command.NOT_FINISHED,
                              discover_command.FAILED)
REPORTS = discover_command.PROJECT / "laeufe" / "lead-engine" / "phase4"
THRESHOLD = 90.0             # step 9: the share of the same head, in %
_FETCH_SHOWN = ("pages", "stored", "stored_before", "same_page",
                "not_a_page", "unreadable")
_LIVE_SHOWN = ("sites", "visited_before", "stored", "same_page",
               "home_is_impressum", "rendered", "render_failed", "skipped",
               "failed")
_READ_SHOWN = ("pages_read", "sure", "unsure", "with_head", "heads",
               "heads_spacy_agrees", "heads_found_by_spacy",
               "address_by_libpostal", "linked", "not_linked",
               "persons_added", "persons_followed", "old_persons_seen_again",
               "persons_flagged_left", "heads_waiting",
               "emails_added_personal", "emails_added_generic",
               "emails_known", "emails_unassigned")
_AI_SHOWN = ("pages", "asked", "answered_before", "refused", "cut_off",
             "unreadable", "too_long", "newer_page_since",
             "no_longer_for_ai", "ai_with_head", "ai_found_no_head",
             "ai_heads", "persons_added", "persons_followed",
             "old_persons_seen_again", "persons_flagged_left",
             "heads_waiting", "emails_added_personal",
             "emails_added_generic", "emails_known", "emails_unassigned",
             "input_tokens", "output_tokens")
_AI_PLAN = ("not_read_yet", "read_with_other_rules", "sure", "no_use_asking",
            "not_a_company_yet", "answered_before", "too_long", "to_ask",
            "estimated_input_tokens", "estimated_output_tokens")


class LiveRefused(RuntimeError):
    """A live visit that may not start."""


def write_report(report, *parts):
    """As phase 3's reports, in the folder of phase 4."""
    return discover_command.write_report(report, *parts, folder=REPORTS)


def _codes(asked):
    """(scope, postcodes) of the zones asked for; (all, None) without."""
    if not asked.zone:
        return "all", None
    from lead_engine import gap_report
    found = discover_command._zones(asked, gap_report)
    codes = set()
    for _zone, _profile, zone_codes in found:
        codes |= set(zone_codes)
    if not codes:
        # An empty set of codes would read as no zone - every zone - in
        # the code that takes it (21.12.2026, phase 5).
        raise gap_report.GapReportRefused(
            f"zone {', '.join(asked.zone)}: its lists of postcodes are "
            f"empty, so no firm can lie in it; refused, as an empty zone "
            f"never stands for every zone")
    scope = "zone-" + "-".join(asked.zone)
    if asked.profile:
        scope += "-" + "-".join(asked.profile)
    return scope, codes


def _engine():
    return create_engine(discover_command.database_url(), poolclass=NullPool)


# ---------------------------------------------------------------- fetch

def _fetch(asked, scope, codes) -> dict:
    engine = _engine()
    try:
        with engine.begin() as connection:
            job, without = impressum_fetch.plan(connection, codes, scope)
    finally:
        engine.dispose()
    if asked.dry_run:
        return {"source": job.source, "key": job.key, "dry_run": True,
                "steps": len(job.steps), "params": job.params,
                "without_archive_page": without}
    impressum_fetch.reset()
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=None if asked.minutes is None else asked.minutes * 60,
        kind=impressum_fetch.KIND, again=asked.again,
        sources=(impressum_fetch.SOURCE,), guard=impressum_fetch.guard,
        should_stop=impressum_fetch.refused)
    report["params"] = job.params
    report["archive_refused"] = impressum_fetch.refused()
    report["without_archive_page"] = without
    return report


# ----------------------------------------------------------------- live

def _live(asked, scope, codes) -> dict:
    if codes is None and not asked.all:
        raise LiveRefused("a visit of the websites of every zone needs --all; "
                          "the first visit is one zone (--zone 30), with "
                          "Dafina's word")
    engine = _engine()
    try:
        with engine.begin() as connection:
            job = live_crawl.plan(connection, codes, scope)
            noted = live_crawl.waiting(connection, [
                domain for _, payload in job.steps
                for domain in payload["domains"]])
    finally:
        engine.dispose()
    if asked.dry_run:
        return {"source": job.source, "key": job.key, "dry_run": True,
                "steps": len(job.steps), "params": job.params,
                "crawl_job": noted}
    missing = live_crawl.renderer_ready()
    if missing:
        raise LiveRefused(missing)
    live_crawl.reset()
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=None if asked.minutes is None else asked.minutes * 60,
        kind=live_crawl.KIND, again=asked.again,
        sources=(live_crawl.SOURCE,), guard=live_crawl.guard,
        should_stop=live_crawl.offline, prepare=live_crawl.prepare)
    report["params"] = job.params
    report["offline"] = live_crawl.offline()
    return report


# ----------------------------------------------------------------- read

def _read_dry(job) -> dict:
    """What the rules read on the pages that are there; nothing written."""
    numbers = Counter()
    engine = _engine()
    try:
        with engine.begin() as connection:
            for _key, payload in job.steps:
                for domain in payload["domains"]:
                    newest = pages.newest(connection, domain)
                    if newest is None:
                        continue
                    reading = impressum_nlp.read(newest[1].html, domain)
                    numbers["pages_read"] += 1
                    numbers["sure" if reading.sure else "unsure"] += 1
                    numbers["with_head"] += bool(reading.persons)
                    numbers["heads"] += len(reading.persons)
                    numbers["heads_spacy_agrees"] += sum(
                        person.nlp == "person" for person in reading.persons)
                    numbers["heads_found_by_spacy"] += sum(
                        person.how == "language_model_one_person"
                        for person in reading.persons)
                    numbers["address_by_libpostal"] += (
                        reading.address_by == "libpostal")
                    for reason in reading.unsure:
                        numbers[f"unsure: {reason}"] += 1
    finally:
        engine.dispose()
    return {"source": job.source, "key": job.key, "dry_run": True,
            "steps": len(job.steps), "params": job.params,
            "counts": dict(numbers)}


def _read(asked, scope, codes) -> dict:
    engine = _engine()
    try:
        with engine.begin() as connection:
            job = impressum_store.plan(connection, codes, scope,
                                       only_new=asked.only_new)
    finally:
        engine.dispose()
    if asked.dry_run:
        return _read_dry(job)
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=None if asked.minutes is None else asked.minutes * 60,
        kind=impressum_store.KIND, again=asked.again,
        sources=(impressum_store.SOURCE,), guard=impressum_store.guard)
    report["params"] = job.params
    return report


# ------------------------------------------------------------------- ai

def _ai(asked, scope, codes) -> dict:
    if codes is None and not asked.all:
        raise impressum_ai.AiRefused(
            "the AI for the pages of every zone needs --all; the first run "
            "is one zone (--zone 30), with Dafina's word")
    engine = _engine()
    try:
        with engine.begin() as connection:
            job = impressum_ai.plan(connection, codes, scope)
    finally:
        engine.dispose()
    if asked.dry_run:
        return {"source": job.source, "key": job.key, "dry_run": True,
                "steps": len(job.steps), "params": job.params}
    if asked.budget_usd is None or asked.budget_usd <= 0:
        raise impressum_ai.AiRefused(
            f"the AI costs money: a run needs Dafina's word and a budget, "
            f"--budget-usd (this one is estimated at most "
            f"{job.params['estimated_usd']} USD; --dry-run shows the "
            f"numbers)")
    missing = impressum_ai.ready()
    if missing:
        raise impressum_ai.AiRefused(missing)
    impressum_ai.reset(asked.budget_usd)
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=None if asked.minutes is None else asked.minutes * 60,
        kind=impressum_ai.KIND, again=asked.again,
        sources=(impressum_ai.SOURCE,), guard=impressum_ai.guard,
        should_stop=impressum_ai.should_stop, prepare=impressum_ai.prepare)
    report["params"] = job.params
    report["budget_usd"] = asked.budget_usd
    report["spent_usd"] = round(impressum_ai.spent(), 6)
    report["ai_stopped"] = impressum_ai.why_stopped()
    report["ai_fatal"] = impressum_ai.fatal()
    return report


def _print_ai(report):
    params = report.get("params") or {}
    for key in _AI_PLAN:
        if params.get(key):
            print(f"  {key:<24} {params[key]:>10,}")
    print(f"  the AI: {params.get('model')}, effort {params.get('effort')}; "
          f"at most about {params.get('estimated_usd', 0):.4f} USD for the "
          f"pages it has not answered yet")
    counts = report.get("counts") or {}
    for key in sorted(counts):
        if key.startswith("ai_left_out: ") and counts[key]:
            print(f"  {key}: {counts[key]:,}")
    if "spent_usd" in report:
        print(f"  spent: {report['spent_usd']:.4f} USD of a budget of "
              f"{report['budget_usd']} USD")
    if report.get("ai_stopped"):
        print(f"  stopped: {report['ai_stopped']}")
    if report.get("dry_run") and params.get("to_ask"):
        print("  asking needs Dafina's word and a budget: the same command "
              "without --dry-run, with --budget-usd <USD>")


def _print_run(report, path, shown):
    name = f"{report['source']} {report['key']}"
    params = report.get("params") or {}
    if report.get("dry_run"):
        print(f"{name}: dry run, counted only, nothing written")
    elif report.get("already_done"):
        print(f"{name}: already done (discovery_run {report['run_id']}), "
              f"nothing to do")
    else:
        progress = report.get("progress") or {}
        print(f"{name}: {report['status']} (discovery_run "
              f"{report['run_id']}; steps: {progress.get('done', 0)} done, "
              f"{progress.get('pending', 0)} waiting, "
              f"{progress.get('failed', 0)} failed)")
    for key in ("targets", "with_archive_page", "without_archive_page",
                "with_page", "estimated_hours"):
        if key in params:
            print(f"  {key:<22} {params[key]:>10,}")
    if params.get("nlp_version"):
        print(f"  read with the rules {params['rules_version']} and "
              f"{params['nlp_version']}")
    if report["source"] == impressum_ai.SOURCE:
        _print_ai(report)
    counts = report.get("counts") or {}
    for key in shown:
        if counts.get(key):
            print(f"  {key:<22} {counts[key]:>10,}")
    for key in sorted(counts):
        if key.startswith(("unsure: ", "field_", "skipped: ", "failed: ",
                           "kind: ")) and counts[key]:
            print(f"  {key}: {counts[key]:,}")
    if report.get("crawl_job"):
        print("  crawl_job: " + ", ".join(
            f"{status} {count:,}" for status, count in
            sorted(report["crawl_job"].items()) if count))
    if params.get("user_agent"):
        print(f"  the websites see the name: {params['user_agent']}")
    others = report.get("others")
    if others is not None:
        print("  left alone, checked before and after: "
              f"{len(others)} parts as they were"
              if report.get("others_unchanged") else
              "  WARNING: data this run must leave alone changed")
    if report.get("archive_refused"):
        print("  the archive refused three times in a row: start the same "
              "command again later (an hour), it goes on where it stopped")
    elif report.get("offline"):
        print("  no website answered: is this machine online? Start the "
              "same command again, it goes on where it stopped")
    elif report.get("status") == "running":
        print("  not finished: start the same command again to go on")
    if "seconds" in report:
        print(f"  took {report['seconds']:,} s")
    for error in report.get("errors") or []:
        print(f"  failed: {error}")
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    print(f"report: {path}")


def _exit(report) -> int:
    if report.get("dry_run") or report.get("already_done"):
        return DONE
    if report.get("others_unchanged") is False or report.get("ai_fatal"):
        return FAILED
    return {"done": DONE, "running": NOT_FINISHED}.get(report["status"],
                                                       FAILED)


# -------------------------------------------------------------- compare

_COMPARE = """
WITH firms AS (
    SELECT firma_uid, domain FROM company
    WHERE merged_into IS NULL AND domain IS NOT NULL
      AND (CAST(:codes AS text[]) IS NULL
           OR postcode = ANY(CAST(:codes AS text[])))
), old AS (
    SELECT firma_uid, array_agg(name_key ORDER BY name_key) AS old_keys,
           array_agg(full_name ORDER BY name_key) AS old_names
    FROM person WHERE found_on = 'history' GROUP BY firma_uid
), newest AS (
    SELECT DISTINCT ON (firma_uid) firma_uid, raw
    FROM source_record
    WHERE source = 'impressum' AND firma_uid IS NOT NULL
      AND raw->>'method' = 'rules'
    ORDER BY firma_uid, fetched_at DESC, id DESC
)
SELECT f.firma_uid, f.domain, o.old_keys, o.old_names, n.raw
FROM firms f
LEFT JOIN old o USING (firma_uid)
LEFT JOIN newest n USING (firma_uid)
ORDER BY f.domain
"""


def compare(connection, codes=None) -> dict:
    """Step 9: for every firm, the old chain's persons against the heads
    the rules read on the firm's newest Impressum. Only the rules' readings
    count here: the threshold decides how much is left for the AI."""
    counts, firms = Counter(), []
    for row in connection.execute(text(_COMPARE), {
            "codes": sorted(codes) if codes else None}):
        counts["firms"] += 1
        old = set(row.old_keys or [])
        if row.raw is None:
            counts["no_impressum_read"] += 1
            continue
        reading = row.raw["reading"]
        new = {p["name_key"] for p in reading["persons"]}
        sure = not reading["unsure"]
        counts["read"] += 1
        counts["read_sure"] += sure
        if not old:
            counts["old_chain_found_nobody"] += 1
            counts["rules_found_a_head_where_the_old_chain_did_not"] += bool(
                new)
            continue
        counts["old_chain_found_a_head"] += 1
        if old & new:
            verdict = "same" if sure else "same_but_unsure"
        elif new:
            verdict = "different"
        else:
            verdict = "rules_found_nobody"
        counts[verdict] += 1
        if verdict != "same":
            firms.append({
                "domain": row.domain, "firma_uid": row.firma_uid,
                "verdict": verdict, "old_chain": sorted(row.old_names or []),
                "rules": [f"{p['full_name']} ({p['role'] or p['group']})"
                          for p in reading["persons"]],
                "unsure": reading["unsure"],
                "left_out": [f"{p['name']}: {p['reason']}"
                             for p in reading["left_out"]]})
    base = counts["old_chain_found_a_head"]
    share = round(100 * counts["same"] / base, 1) if base else None
    return {"counts": dict(counts), "same_head_percent": share,
            "threshold_percent": THRESHOLD,
            "good_enough": share is not None and share >= THRESHOLD,
            "differences": firms}


def _compare(asked, scope, codes) -> int:
    engine = _engine()
    try:
        with engine.begin() as connection:
            report = {"scope": scope, **compare(connection, codes)}
    finally:
        engine.dispose()
    path = write_report(report, "compare", scope)
    counts = report["counts"]
    print(f"compare {scope}: {counts.get('firms', 0):,} firms, "
          f"{counts.get('read', 0):,} with an Impressum read")
    for key in ("old_chain_found_a_head", "same", "same_but_unsure",
                "different", "rules_found_nobody", "old_chain_found_nobody",
                "rules_found_a_head_where_the_old_chain_did_not",
                "no_impressum_read"):
        print(f"  {key:<48} {counts.get(key, 0):>8,}")
    share = report["same_head_percent"]
    if share is None:
        print("  no firm to compare yet")
    else:
        print(f"  the same head as the old chain: {share} % "
              f"(threshold {THRESHOLD} %: "
              f"{'reached' if report['good_enough'] else 'NOT reached'})")
    print(f"  the differences, firm by firm, are in the report: {path}")
    return DONE


# ---------------------------------------------------------- the command

def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 4: the Impressum pages, read with rules, into "
                    "the Lead Engine database.")
    commands = top.add_subparsers(dest="command", required=True)

    def scoped(name, text, writes=True):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--zone", action="append",
                         help="only the firms and candidates of this zone")
        sub.add_argument("--profile", action="append", choices=PROFILES,
                         help="the postcodes of these profiles' zones "
                              "(default: all)")
        if writes:
            sub.add_argument("--dry-run", action="store_true",
                             help="count only: no backup, nothing written")
            sub.add_argument("--minutes", type=float,
                             help="stop after that long; started again, it "
                                  "goes on where it stopped")
            sub.add_argument("--again", action="store_true",
                             help="do once more what was done, as a new "
                                  "run: shows that it changes nothing")
        return sub

    scoped("fetch", "the Impressum pages from the archive, one a second")
    live = scoped("live", "the websites the archive has no page of, "
                          "visited themselves (only with Dafina's word)")
    live.add_argument("--all", action="store_true",
                      help="every zone's websites: without --zone, needed")
    read = scoped("read", "the newest page of each firm, read with the "
                          "rules")
    read.add_argument("--only-new", action="store_true",
                      help="only the pages not read with these rules yet "
                           "(the monthly refresh, phase 9)")
    scoped("compare", "the heads the rules found against the old chain's "
                      "(reads only)", writes=False)
    ai = scoped("ai", "the pages the rules read without a sure head, read "
                      "by the AI (costs money: only with Dafina's word)")
    ai.add_argument("--all", action="store_true",
                    help="every zone's pages: without --zone, needed")
    ai.add_argument("--budget-usd", type=float,
                    help="the most this run may spend, in USD, all its "
                         "starts together; needed to ask")
    return top


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    refused = (discovery.DiscoveryRefused, backup.BackupError,
               settings.SettingsError, impressum_nlp.NlpMissing, LiveRefused,
               impressum_ai.AiRefused)
    try:
        from lead_engine.gap_report import GapReportRefused
        refused += (GapReportRefused,)
        scope, codes = _codes(asked)
        if asked.command == "compare":
            return _compare(asked, scope, codes)
        if asked.command == "fetch":
            report = _fetch(asked, scope, codes)
            shown = _FETCH_SHOWN
        elif asked.command == "live":
            report = _live(asked, scope, codes)
            shown = _LIVE_SHOWN
        elif asked.command == "ai":
            report = _ai(asked, scope, codes)
            shown = _AI_SHOWN
        else:
            report = _read(asked, scope, codes)
            shown = _READ_SHOWN
        path = write_report(report, report["source"], report["key"],
                            "dry-run" if asked.dry_run else "run")
        _print_run(report, path, shown)
        return _exit(report)
    except refused as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: the Lead Engine database is not reachable "
              f"({reason}); start it with werkzeuge/lead-engine-stack.sh "
              f"up db", file=sys.stderr)
        return FAILED


if __name__ == "__main__":
    sys.exit(main())
