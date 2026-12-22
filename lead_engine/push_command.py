"""Phase 8: the command of the reviewed lists and the uploads to Instantly
(22.12.2026).

    .venv/bin/python werkzeuge/lead-engine-instantly.py review \\
        --export 12 --by Dafina
    .venv/bin/python werkzeuge/lead-engine-instantly.py push \\
        --review 3 --campaign <id> --by Dafina --dry-run
    .venv/bin/python werkzeuge/lead-engine-instantly.py push \\
        --review 3 --campaign <id> --by Dafina
    .venv/bin/python werkzeuge/lead-engine-instantly.py samples \\
        --push 4 --reference laeufe/<run>/kampagne-referenz.json
    .venv/bin/python werkzeuge/lead-engine-instantly.py send-approval \\
        --campaign <id> --by Dafina --note "Text und Testmail geprüft"
    .venv/bin/python werkzeuge/lead-engine-instantly.py status

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026. Every step at the real Instantly needs Dafina's word.

review         approves the Excel file of an export after a person has
               looked at it (V2; lead_engine/review.py): the rows of its
               sheet "Versandfertig", with the Anrede left in them. --file:
               the file's name in laeufe/lead-engine/exports/ (default: the
               export's). Writes the approval only.
push           uploads an approved list into a campaign a person made in
               Instantly (V3, V5-V7; lead_engine/instantly_push.py). First
               the blocklist is read, then Instantly's history is read and
               stored (backup first) - when either cannot be read, nothing
               goes; then every row is decided
               again; then the batches go. Only into a Draft or a Paused
               campaign; it starts nothing. --dry-run: reads Instantly
               (history and campaign) and shows what would go, writes
               nothing. Run again after a stop, it is taken up where it
               stopped.
samples        five sample mails of an upload (V12;
               lead_engine/push_samples.py): the campaign's text read from
               Instantly, filled with what went with five of its contacts;
               with --reference, the old chain's text guard too. Reads
               only; the real test mail goes with the existing tool.
send-approval  writes down Dafina's word that a campaign may start (V4) -
               it starts nothing; Dafina starts the campaign in Instantly.
               --withdraw takes the word back.
status         the uploads, what became of their contacts, the campaigns,
               Dafina's word, the limits of our engine, and the warnings.
               Reads only.

No command here starts, pauses, makes or deletes a campaign: the code
cannot (AGENTS.md, 17.08.2026).

The reports go to laeufe/lead-engine/phase8/, readable only by their owner.
Exit codes: 0 done, 1 failed or refused, 2 an upload stopped half way (run
it again when the reason is gone).
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys
from types import SimpleNamespace

import requests
from sqlalchemy import create_engine, exc, text
from sqlalchemy.pool import NullPool

from lead_engine import (backup, dashboard, discover_command, emails_command,
                         exclusions, export, instantly_history,
                         instantly_push, push_samples, push_status, review,
                         settings)

DONE, NOT_FINISHED, FAILED = (discover_command.DONE,
                              discover_command.NOT_FINISHED,
                              discover_command.FAILED)
PROJECT = discover_command.PROJECT
REPORTS = PROJECT / "laeufe" / "lead-engine" / "phase8"


class PushCommandRefused(RuntimeError):
    """The command cannot run as asked."""


def write_report(report, *parts):
    return discover_command.write_report(report, *parts, folder=REPORTS)


def _engine():
    return create_engine(discover_command.database_url(), poolclass=NullPool)


def _readers():
    """What the exclusions read outside the Lead Engine; the tests give
    their own."""
    return {}


def _writer(key):
    return instantly_push.Writer(key)


def _key() -> str:
    key = emails_command.key_of("INSTANTLY_API_KEY")
    if not key:
        raise PushCommandRefused("no key for Instantly: INSTANTLY_API_KEY "
                                 "in .env")
    return key


# ------------------------------------------------------------------ runs

def _review(asked) -> dict:
    engine = _engine()
    try:
        with engine.begin() as connection:
            found = review.approve(connection, asked.export, PROJECT,
                                   asked.file, asked.by)
    finally:
        engine.dispose()
    return {"source": "review", "key": f"export-{asked.export}",
            "review_id": found["review"], "file": found["file"],
            "digest": found["digest"], "counts": found["counts"]}


def _history(dry_run) -> dict:
    """Instantly's history, read now (V5): stored, with a backup first;
    counted only in a dry run. When it cannot be read, nothing goes."""
    try:
        return emails_command._instantly(
            SimpleNamespace(campaign=None, dry_run=dry_run), "all", None)
    except emails_command.EmailsRefused as error:
        raise PushCommandRefused(f"Instantly's history cannot be read "
                                 f"({error}): nothing goes") from error


def _lines(decisions) -> list:
    return [{"line": d.candidate.line, "address": d.candidate.address,
             "person": d.candidate.person, "anrede": d.candidate.anrede,
             "engine": d.candidate.engine, "outcome": d.outcome,
             "reason": d.reason} for d in decisions]


def _reasons(lines) -> dict:
    counted = Counter(f"{line['outcome']}: {line['reason'].split(' (')[0]}"
                      for line in lines if line["outcome"] != "go")
    return dict(counted.most_common())


def _push(asked) -> dict:
    key = _key()
    # The blocklist first: when it cannot be read, Instantly is not even
    # asked.
    context = exclusions.load_context(PROJECT, **_readers())
    history = _history(asked.dry_run)
    writer = _writer(key)
    engine = _engine()
    try:
        if asked.dry_run:
            found = instantly_push.plan(engine, writer, asked.review,
                                        asked.campaign, PROJECT, context)
            lines = _lines(found["decisions"])
            return {"source": "push", "key": f"review-{asked.review}",
                    "dry_run": True, "campaign": found["campaign"],
                    "takes_contacts": found["takes_contacts"],
                    "taken_up_again": found["taken_up_again"],
                    "counts": found["counts"], "engine": found["engine"],
                    "reasons": _reasons(lines), "rows": lines,
                    "history": history.get("params"),
                    "warnings": history.get("warnings") or []}
        found = instantly_push.push(engine, writer, asked.review,
                                    asked.campaign, asked.by, PROJECT,
                                    context)
        with dashboard.reading(engine) as connection:
            lines = [dict(row._mapping) for row in connection.execute(text(
                "SELECT r.address, r.outcome, r.reason, r.engine, r.batch, "
                "r.lead_id FROM instantly_push_row r WHERE r.push_id = "
                ":push ORDER BY r.id"), {"push": found["push"]})]
            warnings = push_status.warnings(connection)
    finally:
        engine.dispose()
    return {"source": "push", "key": f"review-{asked.review}",
            "push_id": found["push"], "status": found["status"],
            "error": found["error"], "campaign": found["campaign"],
            "taken_up_again": found["taken_up_again"],
            "gate": found["gate"], "counts": found["counts"]["rows"],
            "instantly": found["counts"]["instantly"],
            "engine": found["engine"],
            "reasons": _reasons([{**line, "reason": line["reason"] or ""}
                                 for line in lines
                                 if line["outcome"] != "uploaded"]),
            "rows": lines, "backup": history.get("backup"),
            "history": history.get("counts"), "warnings": warnings}


def _samples(asked) -> dict:
    reference = None
    if asked.reference:
        import json
        from pathlib import Path
        try:
            reference = json.loads(Path(asked.reference).read_text(
                encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PushCommandRefused(f"the reference {asked.reference} "
                                     f"cannot be read ({error})") from error
    engine = _engine()
    try:
        with dashboard.reading(engine) as connection:
            campaign_id = connection.scalar(text(
                "SELECT campaign_id FROM instantly_push WHERE id = :push"),
                {"push": asked.push})
        if campaign_id is None:
            raise PushCommandRefused(f"no upload {asked.push}")
        campaign = _writer(_key()).campaign(campaign_id)
        with dashboard.reading(engine) as connection:
            found = push_samples.samples(connection, campaign, asked.push)
    finally:
        engine.dispose()
    if not found["samples"]:
        raise PushCommandRefused(f"upload {asked.push} has no contact "
                                 f"Instantly took")
    return {"source": "samples", "key": f"push-{asked.push}",
            "campaign": {"id": str(campaign.get("id")),
                         "name": campaign.get("name"),
                         "status": campaign.get("status"),
                         "status_word": instantly_push.status_word(
                             campaign.get("status"))},
            "steps": found["steps"], "samples": found["samples"],
            "unfilled": found["unfilled"],
            "differences": (push_samples.differences(reference, campaign)
                            if reference is not None else None)}


def _send_approval(asked) -> dict:
    engine = _engine()
    try:
        with engine.begin() as connection:
            if asked.withdraw:
                withdrawn = push_status.withdraw_send(connection,
                                                      asked.campaign,
                                                      asked.by)
                if not withdrawn:
                    raise PushCommandRefused(
                        f"no word standing for the campaign "
                        f"{asked.campaign}: nothing withdrawn")
                return {"source": "send-approval",
                        "key": f"{asked.campaign}-withdrawn",
                        "withdrawn": withdrawn}
            found = push_status.approve_send(connection, asked.campaign,
                                             asked.by, asked.note)
    finally:
        engine.dispose()
    return {"source": "send-approval", "key": asked.campaign,
            "approval_id": found["approval"],
            "approved_by": found["approved_by"],
            "approved_at": found["approved_at"].isoformat(),
            "note": "written down only: the campaign is started by Dafina "
                    "in Instantly"}


def _status(asked) -> dict:
    engine = _engine()
    try:
        with dashboard.reading(engine) as connection:
            pushes = push_status.results(connection)
            campaigns = push_status.campaigns(connection)
            warnings = push_status.warnings(connection)
            limit = push_status.engine_limit(connection)
            read_at = instantly_history.last_read(connection)
    finally:
        engine.dispose()
    return {"source": "status", "key": "uploads", "pushes": pushes,
            "campaigns": campaigns, "warnings": warnings, "engine": limit,
            "instantly_read_at": read_at}


_RUNS = {"review": _review, "push": _push, "samples": _samples,
         "send-approval": _send_approval, "status": _status}


# ----------------------------------------------------------- the command

def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 8: reviewed lists into campaigns of Instantly "
                    "that a person made. Starts no campaign.")
    commands = top.add_subparsers(dest="command", required=True)

    reviewed = commands.add_parser(
        "review", help="approve the reviewed Excel file of an export")
    reviewed.add_argument("--export", type=int, required=True,
                          help="the export's id")
    reviewed.add_argument("--file", help="the file's name in "
                                         "laeufe/lead-engine/exports/ "
                                         "(default: the export's)")
    reviewed.add_argument("--by", required=True, help="who approves it")

    pushed = commands.add_parser(
        "push", help="upload an approved list into a Draft or Paused "
                     "campaign (starts nothing)")
    pushed.add_argument("--review", type=int, required=True,
                        help="the approval's id")
    pushed.add_argument("--campaign", required=True,
                        help="the campaign's id in Instantly")
    pushed.add_argument("--by", required=True, help="who asks for it")
    pushed.add_argument("--dry-run", action="store_true",
                        help="read Instantly and show what would go; "
                             "write nothing")

    sampled = commands.add_parser(
        "samples", help="five sample mails of an upload (reads only)")
    sampled.add_argument("--push", type=int, required=True,
                         help="the upload's id")
    sampled.add_argument("--reference",
                         help="the approved text (kampagne-referenz.json): "
                              "every change since is named")

    approval = commands.add_parser(
        "send-approval", help="write down Dafina's word that a campaign "
                              "may start (starts nothing)")
    approval.add_argument("--campaign", required=True)
    approval.add_argument("--by", required=True)
    approval.add_argument("--note")
    approval.add_argument("--withdraw", action="store_true",
                          help="take the word back")

    commands.add_parser("status", help="the uploads and the campaigns "
                                       "(reads only)")
    return top


def _day(moment) -> str:
    return f"{moment:%d.%m.%Y %H:%M}" if moment else "-"


def _print(report, path) -> None:
    print(f"{report['source']} {report['key']}"
          f"{': counted only, nothing written' if report.get('dry_run') else ''}")
    for warning in report.get("warnings") or ():
        print(f"  WARNING: {warning}")
    campaign = report.get("campaign")
    if campaign:
        print(f"  campaign: {campaign['name']} ({campaign['id']}), "
              f"{campaign['status_word']}")
        if report.get("dry_run") and not report.get("takes_contacts"):
            print("  this campaign takes no contacts now: only a Draft or a "
                  "Paused one does")
    if report.get("taken_up_again"):
        print(f"  taken up again: upload {report['taken_up_again']}")
    if report.get("status"):
        print(f"  upload {report.get('push_id')}: {report['status']}"
              f"{' - ' + report['error'] if report.get('error') else ''}")
    for title, numbers in (("counted", report.get("counts")),
                           ("Instantly said", report.get("instantly")),
                           ("why not", report.get("reasons"))):
        shown = {key: value for key, value in (numbers or {}).items()
                 if value}
        if shown:
            print(f"  {title}:")
            for key, value in shown.items():
                print(f"    {key}: {value}")
    state = report.get("engine")
    if state and state.get("hold"):
        print(f"  addresses of our engine held: {state['hold']}")
    elif state and state.get("cap") is not None:
        print(f"  addresses of our engine: at most {state['cap']} more in "
              f"this upload")
    for push in report.get("pushes") or ():
        rate = push["engine_bounce_rate"]
        print(f"  upload {push['id']}: {push['export_name']} -> "
              f"{push['campaign_name'] or push['campaign_id']}, "
              f"{push['status']}, {_day(push['started_at'])}, "
              f"{push['rows'].get('uploaded', 0)} uploaded, "
              f"{push['events']['sent']} sent, "
              f"{push['events']['bounced']} bounced"
              f"{f', engine bounces {rate:.1%}' if rate is not None else ''}")
    for found in report.get("campaigns") or ():
        word = found["approval"]
        print(f"  campaign {found['name'] or found['campaign_id']}: "
              f"{found['status_word']} (seen {_day(found['status_seen_at'])})"
              f", {found['uploaded']} contacts of the Lead Engine, "
              + (f"approved by {word['approved_by']} "
                 f"{_day(word['approved_at'])}" if word
                 else "no send approval"))
    for sample in report.get("samples") or ():
        print(f"  --- {sample['address']} ({sample['anrede']})")
        for mail in sample["mails"]:
            print(f"  step {mail['step']}: {mail['subject']}")
            for line in mail["body"].splitlines():
                print(f"    {line}")
    if report.get("unfilled"):
        print(f"  WARNING: variables left empty: "
              f"{', '.join(report['unfilled'])}")
    if report.get("differences") is not None:
        if report["differences"]:
            print("  WARNING: the text changed since it was approved:")
            for line in report["differences"]:
                print(f"    - {line}")
        else:
            print("  the text is the one approved")
    if report.get("source") == "status":
        print(f"  Instantly last read: {_day(report.get('instantly_read_at'))}")
    if report.get("note"):
        print(f"  {report['note']}")
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    print(f"report: {path}")


def _exit(report) -> int:
    if report.get("source") == "push" and not report.get("dry_run"):
        return {"done": DONE, "stopped": NOT_FINISHED,
                "failed": NOT_FINISHED}.get(report.get("status"), FAILED)
    return DONE


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    refused = (PushCommandRefused, review.ReviewRefused,
               instantly_push.PushRefused,
               instantly_history.InstantlyRefused,
               push_status.ApprovalRefused, exclusions.ExclusionsRefused,
               export.ExportRefused, settings.SettingsError,
               backup.BackupError, emails_command.EmailsRefused)
    try:
        report = _RUNS[asked.command](asked)
        path = write_report(report, report["source"], report["key"],
                            "dry-run" if report.get("dry_run") else "run")
        _print(report, path)
        return _exit(report)
    except refused as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    except requests.RequestException as error:
        print(f"failed: Instantly is not reachable "
              f"({type(error).__name__})", file=sys.stderr)
        return FAILED
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: the Lead Engine database is not reachable "
              f"({reason}); start it with werkzeuge/lead-engine-stack.sh "
              f"up db", file=sys.stderr)
        return FAILED


if __name__ == "__main__":
    sys.exit(main())
