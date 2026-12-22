"""Phase 5: the command of the firms and the profiles (21.12.2026).

    .venv/bin/python werkzeuge/lead-engine-companies.py profiles
    .venv/bin/python werkzeuge/lead-engine-companies.py create --zone 30
    .venv/bin/python werkzeuge/lead-engine-companies.py merge --dry-run
    .venv/bin/python werkzeuge/lead-engine-companies.py proposals --dry-run
    .venv/bin/python werkzeuge/lead-engine-companies.py home --zone 30
    .venv/bin/python werkzeuge/lead-engine-companies.py measure --zone 30
    .venv/bin/python werkzeuge/lead-engine-companies.py classify --zone 30 \\
        --dry-run

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

profiles   writes the profiles' version 1 (the old chain's, V5) into the
           table industry_profile; a version written is never changed.
create     the OSM and Overture candidates whose newest Impressum shows one
           firm for sure become firms (V1, V2; lead_engine/companies.py).
merge      firms merged on strong evidence - the register, the domain - and
           the pairs whose register does not fit the legal form proposed
           (V3; lead_engine/merge.py). --dry-run lists them firm by firm.
proposals  pairs proposed by name + postcode and by Splink (V4;
           lead_engine/merge_proposals.py); nothing is merged.
waiting    the proposals that wait for a person (reads only).
confirm    a person says yes to a proposal: --by who.
reject     a person says no: the pair is never proposed again.
undo       a merge taken back: --by who, --reason why.
home       the home pages of the firms waiting for a judgment, and of the
           firms the old chain judged - measure and compare read those -
           from the archive (V6, V9; lead_engine/home_pages.py); with --live
           the websites of the firms waiting for a judgment the archive has
           none of, visited themselves - only with Dafina's word, every
           time; without --zone it needs --all.
measure    the threshold of the first stage, measured on the old chain's
           judgments (V7, V9): free, the sentence model runs here; reads
           only.
threshold  sets a measured threshold at a profile's current version.
compare    V9: a sample of firms the old chain judged (200: half "yes",
           half "no") judged again by the AI; nothing is written to the
           judgments. Costs money: --budget-usd and Dafina's word.
classify   the firms waiting for a judgment (V7, V8; lead_engine/
           classify.py): the hard rules and the first stage free, the AI for
           the rest. Costs money: --budget-usd and Dafina's word, every
           time; --dry-run counts and estimates. Without --zone it needs
           --all. --free-only (phase 9): the free stages only, no AI and no
           budget; what they leave waits for the AI.

A run that writes first backs up the Lead Engine database and restores the
backup once as a proof, and checks before and after that nothing it must
leave alone changed. --dry-run only counts: no backup, nothing written.
--minutes stops a run after that long; started again it goes on. --again
does once more what was done, as a new run: the proof that it changes
nothing.

Nothing is sent. Only home --live visits websites, and only compare and
classify pay (the AI's questions): each only with Dafina's word.

The reports go to laeufe/lead-engine/phase5/, readable only by their owner.
Exit codes: 0 done, 2 not finished yet (start it again), 1 failed or
refused, or something the run must leave alone changed.
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import create_engine, exc
from sqlalchemy.pool import NullPool

from lead_engine import (backup, classify, classify_ai, companies,
                         discover_command, discovery, home_pages,
                         impressum_command, impressum_fetch, live_crawl,
                         merge, merge_proposals, profiles, settings)

PROFILES = discover_command.PROFILES
DONE, NOT_FINISHED, FAILED = (discover_command.DONE,
                              discover_command.NOT_FINISHED,
                              discover_command.FAILED)
REPORTS = discover_command.PROJECT / "laeufe" / "lead-engine" / "phase5"


def write_report(report, *parts):
    return discover_command.write_report(report, *parts, folder=REPORTS)


def _engine():
    return create_engine(discover_command.database_url(), poolclass=NullPool)


def _seconds(asked):
    minutes = getattr(asked, "minutes", None)
    return None if minutes is None else minutes * 60


def _run(asked, job, kind, guard, should_stop=None, prepare=None) -> dict:
    report = discovery.run_job(
        discover_command.database_url(), job,
        make_backup=discover_command.backup_and_verify,
        seconds=_seconds(asked), kind=kind, again=asked.again,
        sources=(job.source,), guard=guard, should_stop=should_stop,
        prepare=prepare)
    report["params"] = job.params
    return report


def _planned(job, **more) -> dict:
    return {"source": job.source, "key": job.key, "dry_run": True,
            "steps": len(job.steps), "params": job.params, **more}


def _in_one_transaction(name, write) -> dict:
    """A backup, then write(connection) in one transaction."""
    made = discover_command.backup_and_verify()
    engine = _engine()
    try:
        with engine.begin() as connection:
            found = write(connection)
    finally:
        engine.dispose()
    return {"source": name, "key": "run", "status": "done", "backup": made,
            **found}


def _read(read) -> dict:
    engine = _engine()
    try:
        with engine.begin() as connection:
            return read(connection)
    finally:
        engine.dispose()


# -------------------------------------------------------------- profiles

def _profiles(asked, scope, codes) -> dict:
    stored = _read(profiles.current)
    missing = sorted(f"{key} v{version}" for key, version in profiles.DEFINED
                     if (key, version) not in {
                         (p.key, p.version) for p in stored.values()})
    if asked.dry_run:
        return {"source": "profiles", "key": "all", "dry_run": True,
                "to_write": missing}
    report = _in_one_transaction("profiles", lambda connection: {
        "counts": profiles.ensure(connection)})
    report["current"] = {key: {"version": p.version, "name": p.name,
                               "threshold": p.embedding_threshold}
                         for key, p in _read(profiles.current).items()}
    return report


def _threshold(asked, scope, codes) -> dict:
    current = _read(profiles.current)
    if asked.key not in current:
        raise profiles.ProfileRefused(f"no profile {asked.key!r} in the "
                                      "database; run profiles first")
    version = current[asked.key].version
    return _in_one_transaction("threshold", lambda connection: {
        "counts": {"set": 1},
        "set": profiles.set_threshold(
            connection, asked.key, version, asked.model, asked.value,
            asked.note) or {"key": asked.key, "version": version,
                            "model": asked.model, "threshold": asked.value,
                            "note": asked.note}})


# ---------------------------------------------------------------- create

def _create(asked, scope, codes) -> dict:
    job = _read(lambda connection: companies.plan(connection, codes, scope))
    if asked.dry_run:
        return _planned(job)
    companies.reset()
    return _run(asked, job, companies.KIND, companies.guard)


# ----------------------------------------------------------------- merge

def _shown_actions(actions):
    return [action for action in actions if action["action"] != "one_firm"]


def _merge(asked, scope, codes) -> dict:
    if asked.dry_run:
        actions = _read(merge.plan)
        return {"source": "merge", "key": "all", "dry_run": True,
                "counts": merge.counts(actions),
                "actions": _shown_actions(actions)}

    def write(connection):
        actions = merge.plan(connection)
        return {"counts": merge.apply(connection, actions),
                "actions": _shown_actions(actions)}
    return _in_one_transaction("merge", write)


def _proposals(asked, scope, codes) -> dict:
    splink = not asked.no_splink
    if asked.dry_run:
        actions = _read(lambda c: merge_proposals.plan(c, splink))
        return {"source": "proposals", "key": "all", "dry_run": True,
                "counts": merge.counts(actions), "actions": actions}

    def write(connection):
        actions = merge_proposals.plan(connection, splink)
        return {"counts": merge_proposals.apply(connection, actions),
                "actions": actions}
    return _in_one_transaction("proposals", write)


def _waiting(asked, scope, codes) -> dict:
    found = _read(merge_proposals.waiting)
    return {"source": "waiting", "key": "all", "dry_run": True,
            "counts": {"waiting": len(found)}, "proposals": found}


def _decide(asked, scope, codes) -> dict:
    if asked.command == "confirm":
        def write(connection):
            return {"decided": merge_proposals.confirm(connection, asked.id,
                                                       asked.by)}
    elif asked.command == "reject":
        def write(connection):
            return {"decided": merge_proposals.reject(connection, asked.id,
                                                      asked.by)}
    else:
        def write(connection):
            return {"decided": merge.undo(connection, asked.id, asked.by,
                                          asked.reason)}
    return _in_one_transaction(asked.command, write)


# ------------------------------------------------------------------ home

def _home(asked, scope, codes) -> dict:
    if asked.live:
        if codes is None and not asked.all:
            raise impressum_command.LiveRefused(
                "a visit of the websites of every zone needs --all; the "
                "first visit is one zone (--zone 30), with Dafina's word")
        engine = _engine()
        try:
            with engine.begin() as connection:
                job = home_pages.plan_live(connection, codes, scope)
                noted = home_pages.waiting(connection, [
                    domain for _, payload in job.steps
                    for domain in payload["domains"]])
        finally:
            engine.dispose()
        if asked.dry_run:
            return _planned(job, crawl_job=noted)
        missing = live_crawl.renderer_ready()
        if missing:
            raise impressum_command.LiveRefused(missing)
        live_crawl.reset()
        report = _run(asked, job, home_pages.LIVE, home_pages.live_guard,
                      live_crawl.offline, home_pages.prepare_live)
        report["offline"] = live_crawl.offline()
        return report
    job, without = _read(lambda connection: home_pages.plan_archive(
        connection, codes, scope))
    if asked.dry_run:
        return _planned(job, without_archive_page=without)
    impressum_fetch.reset()
    report = _run(asked, job, home_pages.ARCHIVE, home_pages.archive_guard,
                  impressum_fetch.refused)
    report["archive_refused"] = impressum_fetch.refused()
    report["without_archive_page"] = without
    return report


# ------------------------------------------------------------ the AI runs

def _needs_budget(asked, estimate):
    if asked.budget_usd is None or asked.budget_usd <= 0:
        raise classify.ClassifyRefused(
            f"the AI costs money: a run needs Dafina's word and a budget, "
            f"--budget-usd (this one is estimated at most {estimate} USD; "
            f"--dry-run shows the numbers)")
    missing = classify_ai.ready()
    if missing:
        raise classify.ClassifyRefused(missing)


def _after_ai(report, asked):
    report["budget_usd"] = asked.budget_usd
    report["spent_usd"] = round(classify_ai.spent(), 6)
    report["ai_stopped"] = classify_ai.why_stopped()
    report["ai_fatal"] = classify_ai.fatal()
    return report


def _classify(asked, scope, codes) -> dict:
    if codes is None and not asked.all:
        raise classify.ClassifyRefused(
            "judging the firms of every zone needs --all; the first run is "
            "one zone (--zone 30), with Dafina's word")
    job = _read(lambda connection: classify.plan(
        connection, codes, asked.only, scope, free_only=asked.free_only))
    if asked.dry_run:
        return _planned(job)
    if not asked.free_only:
        _needs_budget(asked, job.params["estimated_usd_at_most"])
    if any(threshold for _, _, threshold in
           job.params["versions_and_thresholds"].values()):
        try:
            import sentence_transformers  # noqa: F401
        except ImportError as error:
            raise classify.ClassifyRefused(
                "a threshold is set, so the first stage needs "
                "sentence-transformers: install "
                "requirements-lead-engine-ml.txt") from error
    classify.reset()
    if asked.free_only:
        # Nothing here asks the AI (phase 9, V2): the steps stop before it.
        classify_ai.reset(0.0)
        report = _run(asked, job, classify.KIND, classify.guard)
        report["free_only"] = True
        return report
    classify_ai.reset(asked.budget_usd)
    report = _run(asked, job, classify.KIND, classify.guard,
                  classify_ai.should_stop, classify_ai.preparer(classify.KIND))
    return _after_ai(report, asked)


def _compare(asked, scope, codes) -> dict:
    job = _read(lambda connection: classify.compare_plan(
        connection, codes, asked.only or profiles.INDUSTRY, asked.size,
        scope))
    if asked.dry_run:
        return _planned(job)
    _needs_budget(asked, job.params["estimated_usd_at_most"])
    classify_ai.reset(asked.budget_usd)
    report = _run(asked, job, classify.COMPARE, classify.compare_guard,
                  classify_ai.should_stop,
                  classify_ai.preparer(classify.COMPARE))
    pairs = _read(lambda connection: classify.compared(
        connection, report["run_id"]))
    asked_pairs = [pair for pair in pairs if pair.get("asked")]
    agree = sum(pair["agree"] for pair in asked_pairs)
    report["agreement_percent"] = (round(100 * agree / len(asked_pairs), 1)
                                   if asked_pairs else None)
    report["differences"] = [pair for pair in asked_pairs
                             if not pair["agree"]]
    return _after_ai(report, asked)


def _measure(asked, scope, codes) -> dict:
    found = _read(lambda connection: classify.measure(
        connection, codes, asked.only or profiles.INDUSTRY, asked.model))
    return {"source": "measure", "key": scope, "dry_run": True,
            "profiles": found}


# -------------------------------------------------------------- printing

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
                           ("counted", report.get("counts"))):
        shown = {key: value for key, value in (numbers or {}).items()
                 if isinstance(value, (int, float))
                 and not isinstance(value, bool) and value}
        if shown:
            print(f"  {title}:")
            for key in sorted(shown):
                value = shown[key]
                print(f"    {key:<50} " + (f"{value:>12,.4f}"
                                           if isinstance(value, float)
                                           else f"{value:>12,}"))
    for action in (report.get("actions") or [])[:40]:
        if action["action"] in ("merge", "propose", "held_back"):
            first, second = action["primary"], action["merged"]
            print(f"  {action['action']} ({action['kind']}): "
                  f"{second['firma_uid']} {second['legal_name'] or second['trading_name']}"
                  f" -> {first['firma_uid']} "
                  f"{first['legal_name'] or first['trading_name']}")
    if len(report.get("actions") or []) > 40:
        print(f"  ... {len(report['actions']) - 40} more in the report")
    for key, found in (report.get("profiles") or {}).items():
        print(f"  {key}: {found.get('yes')} old yes, {found.get('no')} old "
              f"no with a page; threshold {found.get('threshold')}"
              + (f" ({found['why_none']})" if found.get("why_none") else
                 f" - {found.get('no_below')} of the no below it, "
                 f"{found.get('yes_below')} of the yes"))
    if report.get("decided"):
        print(f"  {report['decided']}")
    if report.get("agreement_percent") is not None:
        print(f"  the AI judges as the old chain at "
              f"{report['agreement_percent']} % of the pairs (V9: 90 % "
              f"needed); the differences are in the report")
    if "spent_usd" in report:
        print(f"  spent: {report['spent_usd']:.4f} USD of a budget of "
              f"{report['budget_usd']} USD")
    if report.get("ai_stopped"):
        print(f"  stopped: {report['ai_stopped']}")
    if report.get("others") is not None:
        print("  left alone, checked before and after: "
              f"{len(report['others'])} parts as they were"
              if report.get("others_unchanged") else
              "  WARNING: data this run must leave alone changed")
    if report.get("archive_refused"):
        print("  the archive refused three times in a row: start the same "
              "command again later, it goes on where it stopped")
    elif report.get("offline"):
        print("  no website answered: is this machine online?")
    elif report.get("status") == "running":
        print("  not finished: start the same command again to go on")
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
    return {"done": DONE, "running": NOT_FINISHED}.get(report.get("status"),
                                                       FAILED)


# ----------------------------------------------------------- the command

_RUNS = {"profiles": _profiles, "threshold": _threshold, "create": _create,
         "merge": _merge, "proposals": _proposals, "waiting": _waiting,
         "confirm": _decide, "reject": _decide, "undo": _decide,
         "home": _home, "measure": _measure, "compare": _compare,
         "classify": _classify}


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 5: the firms, their merges, their home pages and "
                    "their profiles, in the Lead Engine database.")
    commands = top.add_subparsers(dest="command", required=True)

    def sub(name, text, zone=False, writes=True, steps=False):
        found = commands.add_parser(name, help=text)
        if zone:
            found.add_argument("--zone", action="append",
                               help="only the firms of this zone")
            found.add_argument("--profile", action="append",
                               choices=PROFILES,
                               help="the postcodes of these profiles' zones "
                                    "(default: all)")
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

    sub("profiles", "write the profiles' version 1 (the old chain's)")
    threshold = sub("threshold", "set a measured threshold", writes=False)
    threshold.add_argument("key", choices=profiles.INDUSTRY)
    threshold.add_argument("--value", type=float, required=True)
    threshold.add_argument("--model", default=classify.DEFAULT_MODEL)
    threshold.add_argument("--note", required=True,
                           help="where and how it was measured")
    sub("create", "candidates with a sure Impressum become firms",
        zone=True, steps=True)
    sub("merge", "merge firms on strong evidence (register, domain)")
    proposals = sub("proposals", "propose pairs by name + postcode and "
                                 "Splink")
    proposals.add_argument("--no-splink", action="store_true",
                           help="name + postcode only")
    sub("waiting", "the proposals that wait for a person", writes=False)
    for name, text in (("confirm", "a person says yes to a proposal"),
                       ("reject", "a person says no to a proposal"),
                       ("undo", "take a merge back")):
        decide = sub(name, text, writes=False)
        decide.add_argument("id", type=int)
        decide.add_argument("--by", required=True, help="who decides")
        if name == "undo":
            decide.add_argument("--reason", required=True)
    home = sub("home", "the home pages of the firms waiting for a judgment, "
                       "and of the firms the old chain judged (for measure "
                       "and compare)", zone=True, steps=True)
    home.add_argument("--live", action="store_true",
                      help="visit the websites of the firms waiting for a "
                           "judgment the archive has no home page of (only "
                           "with Dafina's word)")
    home.add_argument("--all", action="store_true",
                      help="every zone's websites: without --zone, needed "
                           "with --live")
    measure = sub("measure", "measure the first stage's threshold (free)",
                  zone=True, writes=False)
    measure.add_argument("--only", action="append",
                         choices=profiles.INDUSTRY)
    measure.add_argument("--model", default=classify.DEFAULT_MODEL)
    compare = sub("compare", "the AI judges a sample of old judgments again "
                             "(costs money)", zone=True, steps=True)
    compare.add_argument("--only", action="append",
                         choices=profiles.INDUSTRY)
    compare.add_argument("--size", type=int, default=classify.SAMPLE)
    compare.add_argument("--budget-usd", type=float)
    classify_run = sub("classify", "judge the firms waiting for a judgment "
                                   "(the AI costs money)",
                       zone=True, steps=True)
    classify_run.add_argument("--only", action="append",
                              choices=profiles.INDUSTRY,
                              help="judge only these profiles")
    classify_run.add_argument("--all", action="store_true",
                              help="every zone's firms: without --zone, "
                                   "needed")
    classify_run.add_argument("--budget-usd", type=float,
                              help="the most this run may spend, in USD, "
                                   "all its starts together; needed")
    classify_run.add_argument("--free-only", action="store_true",
                              help="the hard rules and the first stage "
                                   "only, no AI and no budget: what is left "
                                   "waits (the monthly refresh, phase 9)")
    return top


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    refused = (discovery.DiscoveryRefused, backup.BackupError,
               settings.SettingsError, impressum_command.LiveRefused,
               classify.ClassifyRefused, merge.MergeRefused,
               profiles.ProfileRefused)
    try:
        from lead_engine.gap_report import GapReportRefused
        refused += (GapReportRefused,)
        if getattr(asked, "zone", None) is None:
            asked.zone = None
        if not hasattr(asked, "profile"):
            asked.profile = None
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
