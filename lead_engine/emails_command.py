"""Phase 6: the command of the addresses (21.12.2026).

    .venv/bin/python werkzeuge/lead-engine-emails.py home-emails --zone 30
    .venv/bin/python werkzeuge/lead-engine-emails.py mx --zone 30
    .venv/bin/python werkzeuge/lead-engine-emails.py learn
    .venv/bin/python werkzeuge/lead-engine-emails.py backtest
    .venv/bin/python werkzeuge/lead-engine-emails.py candidates --zone 30
    .venv/bin/python werkzeuge/lead-engine-emails.py verify --zone 30 \\
        --dry-run
    .venv/bin/python werkzeuge/lead-engine-emails.py dropcontact --zone 30 \\
        --dry-run

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A: built and tested on invented data).

home-emails  the addresses on the home pages kept since phase 5, read with
             phase 4's rules (V3; lead_engine/home_emails.py). Free;
             nobody is visited.
mx           asks DNS for the mail servers of the domains the guesses may be
             built on, and of the domains with evidence (lead_engine/
             mail_dns.py). Free; no mail server is asked.
learn        writes what the known addresses teach about the format of
             each domain (V3; lead_engine/email_learn.py). Free.
backtest     V11: every known address hidden in turn, and its place among
             the guesses counted. Free; reads only.
candidates   up to --max-candidates guesses for the heads of the ready
             firms that have no address (V1, V2, V4, V5; lead_engine/
             email_candidates.py), written unchecked. --rank-again ranks
             the unchecked guesses again with what was learned since.
verify       checks the addresses not checked yet, one head at a time; the
             first "valid" ends the head (V6, V7, V8; lead_engine/
             email_verify.py). Asks mail servers: only from the server
             rented for it (port 25, reverse DNS), with
             LEAD_ENGINE_REACHER_REAL_CHECKS on, --max-checks, and Dafina's
             word, every time. --dry-run counts.
recheck      the same for the addresses whose check is older than 90 days.
             --waiting-lists (phase 9): only the heads of the lists that
             wait for an upload, checked more than 80 days ago.
dropcontact  the heads the engine could not resolve, asked of Dropcontact
             through the old chain's register (V9; lead_engine/
             dropcontact_fallback.py). Costs credits: --max-credits and
             Dafina's word, every time; --dry-run counts. A batch paid for
             and not finished is fetched again first, free.
instantly-history
             reads what happened to the mails Instantly sent (V10;
             lead_engine/instantly_history.py). Reads only; the first
             reading with Dafina's word. --dry-run reads and counts, and
             writes nothing.

A run that writes first backs up the Lead Engine database and restores the
backup once as a proof, and checks before and after that nothing it must
leave alone changed. --minutes stops a run after that long; started again
it goes on. --again does once more what was done, as a new run: the proof
that it changes nothing.

No mail is sent by any of these. None of them starts a campaign.

The reports go to laeufe/lead-engine/phase6/, readable only by their owner.
Exit codes: 0 done, 2 not finished yet (start it again), 1 failed or
refused, or something the run must leave alone changed.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import os
import sys

import requests
from sqlalchemy import create_engine, exc
from sqlalchemy.pool import NullPool

from lead_engine import (backup, discover_command, discovery,
                         dropcontact_fallback, email_candidates, email_learn,
                         email_verify, home_emails, impressum_command,
                         instantly_history, mail_dns, profiles, settings)

PROFILES = discover_command.PROFILES
DONE, NOT_FINISHED, FAILED = (discover_command.DONE,
                              discover_command.NOT_FINISHED,
                              discover_command.FAILED)
PROJECT = discover_command.PROJECT
REPORTS = PROJECT / "laeufe" / "lead-engine" / "phase6"
ENV_FILE = PROJECT / ".env"
# How long verify waits for the mail servers that say "try again later"
# when --minutes is not given; started again, it goes on.
VERIFY_MINUTES = 60


class EmailsRefused(RuntimeError):
    """The command cannot run as asked."""


def write_report(report, *parts):
    return discover_command.write_report(report, *parts, folder=REPORTS)


def _engine():
    return create_engine(discover_command.database_url(), poolclass=NullPool)


def _seconds(asked, default=None):
    minutes = getattr(asked, "minutes", None) or default
    return None if minutes is None else minutes * 60


def key_of(name) -> str | None:
    """A key from the environment, else from the project's .env; never
    shown."""
    if os.environ.get(name):
        return os.environ[name]
    if not ENV_FILE.exists():
        return None
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        found, sep, value = line.strip().partition("=")
        if sep and found.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value or None
    return None


def _read(read):
    engine = _engine()
    try:
        with engine.begin() as connection:
            return read(connection)
    finally:
        engine.dispose()


def _in_one_transaction(name, key, write) -> dict:
    """A backup, then write(connection) in one transaction."""
    made = discover_command.backup_and_verify()
    engine = _engine()
    try:
        with engine.begin() as connection:
            found = write(connection)
    finally:
        engine.dispose()
    return {"source": name, "key": key, "status": "done", "backup": made,
            **found}


def _guarded(guard, write):
    """write(connection) between two counts of what it must leave alone;
    a change rolls everything back."""
    def run(connection):
        before = guard(connection)
        found = write(connection)
        after = guard(connection)
        changed = sorted(name for name in after.keys() | before.keys()
                         if after.get(name) != before.get(name))
        if changed:
            raise EmailsRefused(f"something this run must leave alone "
                                f"changed ({', '.join(changed)}); nothing "
                                f"was written")
        return {**found, "others": after, "others_unchanged": True}
    return run


def _run(asked, job, kind, guard, should_stop=None, seconds=None,
         wait=False) -> dict:
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=seconds if seconds is not None else _seconds(asked),
        kind=kind, again=asked.again, sources=(job.source,), guard=guard,
        should_stop=should_stop, wait=wait)
    report["params"] = job.params
    return report


def _planned(job, **more) -> dict:
    return {"source": job.source, "key": job.key, "dry_run": True,
            "steps": len(job.steps), "params": job.params, **more}


# ------------------------------------------------------- the free half

def _home(asked, scope, codes) -> dict:
    job = _read(lambda connection: home_emails.plan(connection, codes,
                                                    scope))
    if asked.dry_run:
        return _planned(job)
    home_emails.reset()
    return _run(asked, job, home_emails.KIND, home_emails.guard)


def _mx(asked, scope, codes) -> dict:
    job = _read(lambda connection: mail_dns.plan(
        connection, email_candidates.mx_domains(connection, codes,
                                                asked.only), scope))
    if asked.dry_run:
        return _planned(job)
    return _run(asked, job, mail_dns.KIND, mail_dns.guard)


def _order(base) -> list:
    return [{"format": email_learn.key(fmt), "share": round(base[fmt], 4)}
            for fmt in email_learn.order(base)[:12]]


def _learn(asked, scope, codes) -> dict:
    if asked.dry_run:
        def count(connection):
            found, numbers = email_learn.evidence(connection)
            return {"source": email_learn.SOURCE, "key": "all",
                    "dry_run": True,
                    "params": {**dict(numbers), "domains_with_evidence":
                               len({item.domain for item in found})},
                    "overall_order": _order(email_learn.overall(found))}
        return _read(count)
    return _in_one_transaction(email_learn.SOURCE, "all", _guarded(
        email_learn.guard, email_learn.learn))


def _backtest(asked, scope, codes) -> dict:
    found = _read(lambda connection: email_learn.backtest_of(
        connection, asked.max_guesses))
    return {"source": "email_backtest", "key": "all", "dry_run": True,
            **found}


def _candidates(asked, scope, codes) -> dict:
    job = _read(lambda connection: email_candidates.plan(
        connection, codes, asked.only, scope, asked.max_candidates,
        asked.rank_again))
    if asked.dry_run:
        return _planned(job)
    email_candidates.reset()
    return _run(asked, job, email_candidates.KIND, email_candidates.guard)


# ------------------------------------------------------------ the checks

def _settings():
    return settings.load()


def _verify(asked, scope, codes, recheck=False) -> dict:
    waiting = recheck and getattr(asked, "waiting_lists", False)
    if waiting:
        # Phase 9, V7: the heads of the lists that wait for an upload, ten
        # days before their check would be too old.
        scope = "waiting-lists" if scope == "all" else f"{scope}-waiting"
        job = _read(lambda connection: email_verify.plan(
            connection, codes, asked.only, scope, recheck,
            persons=email_verify.waiting_persons(connection),
            stale_days=email_verify.BEFORE_USE_DAYS))
    else:
        job = _read(lambda connection: email_verify.plan(
            connection, codes, asked.only, scope, recheck))
    if asked.dry_run:
        return _planned(job)
    if not asked.max_checks or asked.max_checks <= 0:
        raise EmailsRefused(
            "the checks ask mail servers: a run needs Dafina's word and a "
            "ceiling, --max-checks (--dry-run shows the numbers)")
    loaded = _settings()
    if not loaded.reacher_real_checks:
        raise EmailsRefused(
            f"real checks are off ({settings.PREFIX}REACHER_REAL_CHECKS): "
            f"they go on only on the server rented for them (port 25, "
            f"reverse DNS), with Dafina's word")
    email_verify.configure(loaded=loaded, max_checks=asked.max_checks)
    report = _run(asked, job, job.source, email_verify.guard,
                  email_verify.should_stop,
                  seconds=_seconds(asked, VERIFY_MINUTES), wait=True)
    report["max_checks"] = asked.max_checks
    report["stopped"] = email_verify.why_stopped()
    if "run_id" in report:
        report["found"] = _read(lambda connection: email_verify.run_numbers(
            connection, report["run_id"]))
    return report


def _recheck(asked, scope, codes) -> dict:
    return _verify(asked, scope, codes, recheck=True)


# ------------------------------------------------------- Dropcontact

def _dropcontact_client(key):
    from pipeline.sources.dropcontact import DropcontactSource
    return DropcontactSource(key)


def _dropcontact(asked, scope, codes) -> dict:
    if asked.dry_run:
        def count(connection):
            planned = dropcontact_fallback.plan(
                connection, PROJECT, codes, asked.only,
                max_credits=asked.max_credits)
            return {"source": dropcontact_fallback.SOURCE, "key": scope,
                    "dry_run": True,
                    "params": dropcontact_fallback.numbers_of(planned)}
        return _read(count)
    if asked.max_credits is None or asked.max_credits < 0:
        raise EmailsRefused(
            "Dropcontact costs credits: a run needs Dafina's word and a "
            "ceiling, --max-credits (--dry-run shows the numbers)")
    key = key_of("DROPCONTACT_API_KEY")
    if not key:
        raise EmailsRefused("no key for Dropcontact: DROPCONTACT_API_KEY "
                            "in .env")
    engine = _engine()
    try:
        report = dropcontact_fallback.go(
            engine, PROJECT, _dropcontact_client(key),
            make_backup=discover_command.backup_and_verify,
            max_credits=asked.max_credits, codes=codes, only=asked.only)
    except RuntimeError as error:
        if isinstance(error, (dropcontact_fallback.FallbackRefused,
                              EmailsRefused)):
            raise
        raise EmailsRefused(
            f"Dropcontact: {error} - a batch paid for is fetched again, "
            f"free, at the next start") from error
    finally:
        engine.dispose()
    report["key"] = scope
    return report


# --------------------------------------------------------- Instantly

def _instantly_reader(key):
    return instantly_history.Reader(key)


def _instantly(asked, scope, codes) -> dict:
    reader = _instantly_reader(key_of("INSTANTLY_API_KEY"))
    try:
        found = instantly_history.read(reader, asked.campaign)
    except requests.RequestException as error:
        raise EmailsRefused(f"Instantly is not reachable: "
                            f"{type(error).__name__}") from error
    key = "-".join(asked.campaign) if asked.campaign else "all"
    numbers = Counter(campaigns=len(found),
                      contacts=sum(len(leads) for _, leads in found))
    if asked.dry_run:
        for _, leads in found:
            for lead in leads:
                numbers.update(f"events: {event}" for event, _ in
                               instantly_history.events_of(lead))
        return {"source": instantly_history.SOURCE, "key": key,
                "dry_run": True, "params": dict(numbers)}
    run_key = f"instantly-{datetime.now():%Y%m%d-%H%M%S}"

    def write(connection):
        counted = Counter(numbers)
        for campaign, leads in found:
            counted.update(instantly_history.store(connection, campaign,
                                                   leads, run_key))
        return {"counts": dict(counted)}

    def noted(connection):
        # After the guard's second count: the note is the one row a read
        # adds outside send_event (phase 7, V7.6).
        found = _guarded(instantly_history.guard, write)(connection)
        instantly_history.note_read(connection, key, found["counts"])
        # What was delivered or bounced teaches the formats at once (phase
        # 8, V10): the next guesses go by it.
        learned = _guarded(email_learn.guard, email_learn.learn)(connection)
        found["learned"] = learned["counts"]
        # A campaign with contacts of the Lead Engine seen sending without
        # Dafina's word: said at once (phase 8, V4).
        from lead_engine import push_status
        found["warnings"] = push_status.warnings(connection)
        return found
    return _in_one_transaction(instantly_history.SOURCE, key, noted)


# -------------------------------------------------------------- printing

def _shown(numbers) -> dict:
    return {key: value for key, value in (numbers or {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            and value}


def _print(report, path):
    name = f"{report['source']} {report['key']}"
    if report.get("dry_run"):
        print(f"{name}: counted only, nothing written")
    elif report.get("already_done"):
        print(f"{name}: already done (discovery_run {report['run_id']}), "
              f"nothing to do")
    else:
        progress = report.get("progress") or {}
        extra = (f" (discovery_run {report['run_id']}; steps: "
                 f"{progress.get('done', 0)} done, "
                 f"{progress.get('pending', 0)} waiting, "
                 f"{progress.get('failed', 0)} failed)"
                 if "run_id" in report else "")
        print(f"{name}: {report.get('status')}{extra}")
    for title, numbers in (("planned", report.get("params")),
                           ("counted", report.get("counts")),
                           ("checks of this run", report.get("found")),
                           ("taken over from the register",
                            report.get("taken_over")),
                           ("paid batch", report.get("paid"))):
        shown = _shown(numbers)
        if shown:
            print(f"  {title}:")
            for key in sorted(shown):
                print(f"    {key}: {shown[key]}")
    for row in (report.get("overall_order") or [])[:5]:
        print(f"  format {row['format']}: {row['share']}")
    for scenario, numbers in (report.get("scenarios") or {}).items():
        print(f"  {scenario}: {numbers.get('addresses')} addresses, first "
              f"guess {numbers.get('first_guess_percent')} %, within 3 "
              f"{numbers.get('within_3_percent')} %, within 5 "
              f"{numbers.get('within_5_percent')} %")
    if report.get("stopped"):
        print(f"  stopped: {report['stopped']}")
    if report.get("note"):
        print(f"  {report['note']}")
    if report.get("credits_left") is not None:
        print(f"  Dropcontact credits left: {report['credits_left']}")
    if report.get("others") is not None or "others_unchanged" in report:
        print("  left alone, checked before and after: as it was"
              if report.get("others_unchanged") else
              "  WARNING: data this run must leave alone changed")
    for warning in report.get("warnings") or []:
        print(f"  WARNING: {warning}")
    if report.get("status") == "running":
        print("  not finished: start the same command again to go on")
    for error in report.get("errors") or []:
        print(f"  failed: {error}")
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    print(f"report: {path}")


def _exit(report) -> int:
    if report.get("dry_run") or report.get("already_done"):
        return DONE
    if report.get("others_unchanged") is False:
        return FAILED
    return {"done": DONE, "running": NOT_FINISHED}.get(report.get("status"),
                                                       FAILED)


# ----------------------------------------------------------- the command

_RUNS = {"home-emails": _home, "mx": _mx, "learn": _learn,
         "backtest": _backtest,
         "candidates": _candidates, "verify": _verify, "recheck": _recheck,
         "dropcontact": _dropcontact, "instantly-history": _instantly}


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 6: the addresses of the heads, in the Lead Engine "
                    "database. No mail is sent.")
    commands = top.add_subparsers(dest="command", required=True)

    def sub(name, text, zone=False, writes=True, steps=False, only=True):
        found = commands.add_parser(name, help=text)
        if zone:
            found.add_argument("--zone", action="append",
                               help="only the firms of this zone")
            found.add_argument("--profile", action="append",
                               choices=PROFILES,
                               help="the postcodes of these profiles' zones "
                                    "(default: all)")
        if zone and only:
            found.add_argument("--only", action="append",
                               choices=profiles.INDUSTRY,
                               help="only the firms ready for these "
                                    "profiles (default: all)")
        if writes:
            found.add_argument("--dry-run", action="store_true",
                               help="count only: no backup, nothing written")
        if steps:
            found.add_argument("--minutes", type=float,
                               help="stop after that long; started again, "
                                    "it goes on where it stopped")
            found.add_argument("--again", action="store_true",
                               help="do once more what was done, as a new "
                                    "run: shows that it changes nothing")
        return found

    sub("home-emails", "the addresses on the home pages kept (free; nobody "
                       "is visited)", zone=True, steps=True, only=False)
    sub("mx", "ask DNS for the mail servers (free)", zone=True, steps=True)
    sub("learn", "write the formats the known addresses show (free)")
    backtest = sub("backtest", "V11: how well the formats guess (free, "
                               "reads only)", writes=False)
    backtest.add_argument("--max-guesses", type=int,
                          default=email_learn.MAX_GUESSES)
    candidates = sub("candidates", "build the guesses of the heads without "
                                   "an address", zone=True, steps=True)
    candidates.add_argument("--max-candidates", type=int,
                            default=email_candidates.MAX_CANDIDATES)
    candidates.add_argument("--rank-again", action="store_true",
                            help="rank the unchecked guesses again with what "
                                 "was learned since")
    for name, text in (("verify", "check the addresses not checked yet "
                                  "(asks mail servers)"),
                       ("recheck", "check again the addresses checked more "
                                   "than 90 days ago (asks mail servers)")):
        verify = sub(name, text, zone=True, steps=True)
        verify.add_argument("--max-checks", type=int,
                            help="the most mail servers asked in this run, "
                                 "all its starts together; needed")
        if name == "recheck":
            verify.add_argument(
                "--waiting-lists", action="store_true",
                help="only the heads of the lists that wait for an upload, "
                     f"checked more than {email_verify.BEFORE_USE_DAYS} "
                     "days ago (phase 9)")
    dropcontact = sub("dropcontact", "ask Dropcontact about the heads the "
                                     "engine could not resolve (costs "
                                     "credits)", zone=True)
    dropcontact.add_argument("--max-credits", type=int,
                             help="the most heads asked in this run; needed")
    instantly = sub("instantly-history", "read what happened to the mails "
                                         "Instantly sent (reads only)")
    instantly.add_argument("--campaign", action="append",
                           help="only this campaign (its id); default: all")
    return top


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    refused = (discovery.DiscoveryRefused, backup.BackupError,
               settings.SettingsError, email_candidates.CandidatesRefused,
               email_verify.VerifyRefused,
               dropcontact_fallback.FallbackRefused,
               instantly_history.InstantlyRefused, EmailsRefused)
    try:
        from lead_engine.gap_report import GapReportRefused
        refused += (GapReportRefused,)
        for name in ("zone", "profile", "only"):
            if getattr(asked, name, None) is None:
                setattr(asked, name, None)
        scope, codes = impressum_command._codes(asked)
        report = _RUNS[asked.command](asked, scope, codes)
        path = write_report(report, report["source"], report["key"],
                            "dry-run" if report.get("dry_run") else "run")
        _print(report, path)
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
