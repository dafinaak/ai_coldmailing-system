"""Phase 2: the old chain's data into the Lead Engine database (16.12.2026).

Plan: docs/lead-engine-faza2-plan-2026-12-16.md, way A, approved by Dafina
on 16.12.2026. What the reading of the real data changed in it is written
in docs/lead-engine-faza2-raport.md.

Where the old data is. Since 05.11.2026 the old chain no longer writes
daten/master.db and daten/stamm.db; it writes the Postgres of this Mac
(pipeline/firmen_speicher.py, pipeline/stamm_speicher.py). That database is
the most complete one - the server only receives what is new there
(pipeline/server_sync.py). So the import reads:

    stamm.firma_uid, stamm.alias    the identity of every firm
    kern.firma                      the old chain's row per firm
    kern.firma_quelle               what every source said about it
    kern.entscheider                the persons
    betrieb.sperrliste              the blocklist (it was sperrliste-global.yaml)
    historie.opt_out                who objected
    laeufe/ (files)                 the Dropcontact register, for the day of
                                    every check and the catch-all domains
    gesperrt-oliver.txt             the firms Oliver struck out

It reads them only with the read-only role, in one read-only transaction,
so all of them are seen at one moment. Nothing old is changed.

What it writes, and how a second run behaves:

    company         firma_uid and kennung as stamm gives them, never new
                    ones. A second run only fills fields that are empty -
                    a value another job wrote later stays (Oliver's rule).
    source_record   one record per row of kern.firma_quelle, and one record
                    "history" per firm with the old chain's whole row and
                    its persons, so nothing of the old data is lost.
    person          the heads of firms (lead_engine/roles.py); Prokurists,
                    the supervisory board and contact persons are not
                    stored (AGENTS.md, 26.11.2026 and 15.12.2026).
    email           one row per address. A personal address carries the
                    day of its real check from the register - never the day
                    of the import, or the 90-day rule would not see it
                    going stale. An address the register does not confirm
                    is "unchecked".
    domain_mail     the catch-all domains, with the day they were found.
    profile_result  every profile judgment under the profile of the folder
                    that made it; the newest one wins (AGENTS.md,
                    23.09.2026).
    suppression_list
                    the blocklist, the objections and Oliver's list.

Rows another job wrote are not overwritten. Everything is written in one
transaction, and the transaction is committed only after the check finds
every planned row in the database.

    .venv/bin/python werkzeuge/lead-engine-import-history.py --dry-run
                                    read and plan: the numbers, nothing written
    .venv/bin/python werkzeuge/lead-engine-import-history.py
                                    back up, import, check

A run, step by step:

1. the checksums of the files it reads (the register's files, Oliver's
   list, daten/master.db and daten/stamm.db) and a fingerprint of the old
   tables;
2. reading and planning - a dry run stops here;
3. a backup of the Lead Engine database, restored once as a proof;
4. a discovery_run row "history_import";
5. writing and the check, in one transaction;
6. the checksums and the fingerprint again: the old data is as it was.

The report (numbers only) goes to laeufe/lead-engine/phase2/ and into the
discovery_run row.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, exc, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from lead_engine import backup, clean, roles, settings

# The old chain writes the local time of this Mac without a zone.
BERLIN = ZoneInfo("Europe/Berlin")

PROJECT = Path(__file__).resolve().parent.parent
REPORTS = PROJECT / "laeufe" / "lead-engine" / "phase2"
OLIVER_FILE = Path("laeufe/leadquellen/plr-30-31/gesperrt-oliver.txt")
MASTER_DB = Path("daten/master.db")
STAMM_DB = Path("daten/stamm.db")

# The old chain is read with this role only: it may not write anything.
READ_URL = "POSTGRES_READ_URL"
READ_ROLE = "coldmail_read"
OLD_TABLES = (("stamm", "stamm.firma_uid"), ("aliases", "stamm.alias"),
              ("firms", "kern.firma"), ("sources", "kern.firma_quelle"),
              ("persons", "kern.entscheider"),
              ("blocklist", "betrieb.sperrliste"),
              ("opt_outs", "historie.opt_out"))

RUN_SOURCE = "history_import"   # discovery_run.source of every import
BATCH = 1000

HISTORY = "history"             # source, found_on, origin, method
PROFILE_VERSION = 1
# "Only yes may go into a campaign" (models.ProfileResult): the firm is not
# a provider of automation itself. The old chain's offers_automation_
# services is the other way round - its "yes" is a competitor.
AUTOMATION_PROFILE = "not_automation_provider"
AUTOMATION_RESULT = {"no": "yes", "yes": "no", "uncertain": "unsure"}
OLIVER_REASON = "Von Oliver gestrichen (30.07.2026)"
BLOCKLIST_SOURCE = "betrieb.sperrliste"
OPT_OUT_SOURCE = "historie.opt_out"
OLIVER_SOURCE = "gesperrt-oliver.txt"

COUNTRIES = {"": "DE", "de": "DE", "deutschland": "DE", "germany": "DE",
             "at": "AT", "österreich": "AT", "oesterreich": "AT",
             "austria": "AT", "ch": "CH", "schweiz": "CH",
             "switzerland": "CH"}

# "zona40-..." is one zone; "zonat40-45-..." a run for the zones 40 to 45.
_ZONE_FOLDER = re.compile(r"(?:zona\d+|zonat\d+-\d+)(-.*)$")
_EARLIEST = datetime.min.replace(tzinfo=timezone.utc)


class ImportRefused(RuntimeError):
    """The import stops before it writes anything wrong."""


@dataclass
class OldChain:
    """What the old chain holds, as rows of its tables."""
    firms: list
    stamm: list
    aliases: list
    sources: list
    persons: list
    blocklist: list
    opt_outs: list
    fingerprint: dict


@dataclass
class Plan:
    """The rows to write, table by table, and what the planning counted."""
    companies: list
    sources: list
    persons: list
    emails: list
    domains: list
    profiles: list
    suppressions: list
    report: dict


# ---------------------------------------------------------------- helpers

def local_time(value):
    """A moment with its zone; the old chain's times are Berlin time."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=BERLIN)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=BERLIN)
    try:
        moment = datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=BERLIN)


def profile_of_folder(herkunft):
    """The profile whose search made a collection folder, or None.

    The rule of pipeline/lauf_ordner.py: a zone's folders of a profile
    start with "zona<N><ordner_teil>-" ("-prozess", "-ub"); the IT folders
    have no part of their own and are named after the city. A run for
    several zones at once is named "zonat<N>-<M>-..." (zonat40-45-nachtrag,
    29.09.2026: IT judgments of 55 firms).
    """
    from pipeline.zielgruppen import STANDARD, ZIELGRUPPEN

    kind, _, folder = str(herkunft or "").partition(":")
    found = _ZONE_FOLDER.match(folder) if kind == "sammlung" else None
    if not found:
        return None
    rest = found.group(1)
    for key, group in ZIELGRUPPEN.items():
        if group.ordner_teil and rest.startswith(group.ordner_teil + "-"):
            return key
    return STANDARD


def _strip(value):
    text = str(value if value is not None else "").strip()
    return text or None


def _words(value):
    text = " ".join(str(value if value is not None else "").split())
    return text or None


def _jsonable(value):
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    return value


def _without_sync(row) -> dict:
    """An old row as it is, minus the old chain's sync bookkeeping."""
    return _jsonable({key: item for key, item in row.items()
                      if key != "synced_at"})


def _felder(row) -> dict:
    felder = row.get("felder") or {}
    return json.loads(felder) if isinstance(felder, str) else felder


def _country(land):
    key = str(land or "").strip().casefold()
    if key not in COUNTRIES:
        raise ImportRefused(f"kern.firma has the country {land!r}, which "
                            "the import does not know; add it to COUNTRIES")
    return COUNTRIES[key]


def _only_counted(counter) -> dict:
    return {key: count for key, count in sorted(counter.items()) if count}


def _by_content(row):
    return (str(row.get("provider") or ""), str(row.get("herkunft") or ""),
            json.dumps(_felder(row), sort_keys=True, ensure_ascii=False,
                       default=str),
            str(row.get("collected_at") or ""), str(row.get("firma_uid")),
            row["id"])


# --------------------------------------------------------------- planning

def _check_identity(old: OldChain):
    if old.aliases:
        raise ImportRefused(
            f"stamm.alias holds {len(old.aliases)} merge(s) made by hand. "
            "Phase 2 does not carry merges over yet: the import has to "
            "learn them (company.merged_into and company_merge) first.")
    in_stamm = {row["firma_uid"] for row in old.stamm}
    in_kern = {row["firma_uid"] for row in old.firms}
    if in_stamm != in_kern:
        raise ImportRefused(
            "stamm and kern.firma do not hold the same firms: "
            f"{len(in_kern - in_stamm)} only in kern.firma, "
            f"{len(in_stamm - in_kern)} only in stamm")


def _companies(old: OldChain, times_by_uid, report):
    created = {row["firma_uid"]: local_time(row["angelegt_am"])
               for row in old.stamm}
    builds = [row.get("zuletzt_gebaut") for row in old.firms]
    newest_build = max((b for b in builds if b), default=None)
    counted = Counter()
    owner_of_domain = {}
    rows = []
    for firm in sorted(old.firms, key=lambda row: row["firma_uid"]):
        uid = firm["firma_uid"]
        raw_domain = _strip(firm.get("domain"))
        domain = clean.domain(raw_domain)
        if raw_domain and domain is None:
            counted["domain_dropped"] += 1
        elif raw_domain and domain != raw_domain:
            counted["domain_cleaned"] += 1
        if domain is not None:
            if domain in owner_of_domain:
                raise ImportRefused(
                    f"two firms have the domain {domain} "
                    f"({owner_of_domain[domain]} and {uid}). The import "
                    "merges nothing: a person decides (AGENTS.md, "
                    "15.12.2026).")
            owner_of_domain[domain] = uid
        if firm.get("zuletzt_gebaut") != newest_build:
            counted["older_builds"] += 1
        built = local_time(firm.get("zuletzt_gebaut")) or datetime.now(BERLIN)
        seen = times_by_uid.get(uid, [])
        first = [t for t in [created.get(uid), *seen] if t]
        rows.append({
            "firma_uid": uid,
            "kennung": firm["kennung"],
            "domain": domain,
            "trading_name": _words(firm.get("name")),
            "street": _words(firm.get("strasse")),
            "postcode": _strip(firm.get("plz")),
            "city": _words(firm.get("ort")),
            "country": _country(firm.get("land")),
            "phone": _words(firm.get("telefon")),
            "website": _strip(firm.get("website")),
            "first_seen": min(first) if first else built,
            "last_seen": max(seen) if seen else built,
        })
    report["companies"] = {
        "domain_cleaned": counted["domain_cleaned"],
        "domain_dropped": counted["domain_dropped"],
        "older_builds": counted["older_builds"]}
    return rows


def _source_records(old: OldChain, firms, persons_by_uid, report):
    rows = []
    for firm in sorted(old.firms, key=lambda row: row["firma_uid"]):
        uid = firm["firma_uid"]
        rows.append({
            "source": HISTORY, "source_id": uid, "firma_uid": uid,
            "domain": clean.domain(firm.get("domain")),
            "url": _strip(firm.get("website")),
            # Taken from one of the sources: as a source of its own it
            # would place the firm in a zone twice.
            "postcode": None,
            "fetched_at": local_time(firm.get("zuletzt_gebaut")),
            "raw": {"firma": _without_sync(firm),
                    "entscheider": [_without_sync(person) for person
                                    in persons_by_uid.get(uid, [])]}})
    seen = Counter()
    counted = Counter()
    # In the order of what the rows hold, not of their row numbers: those
    # move with every build, and a second entry of one folder has to keep
    # its "#2" (a new build must not swap two records).
    for row in sorted(old.sources, key=_by_content):
        if row["firma_uid"] not in firms:
            counted["without_firm"] += 1
            continue
        felder = _felder(row)
        # The kennung master_db._kennung() gives this entry: its own
        # domain, else its name. Row numbers move with every build.
        entry = str(felder.get("domain") or felder.get("name")
                    or row["firma_uid"]).lower()
        key = f"{row['herkunft']}|{entry}"
        seen[(row["provider"], key)] += 1
        if seen[(row["provider"], key)] > 1:
            counted["second_entries"] += 1
            key = f"{key}#{seen[(row['provider'], key)]}"
        counted[row["provider"]] += 1
        rows.append({
            "source": row["provider"], "source_id": key,
            "firma_uid": row["firma_uid"],
            "domain": clean.domain(felder.get("domain")),
            "url": _strip(felder.get("website")),
            "postcode": _strip(felder.get("plz")),
            "fetched_at": local_time(row.get("collected_at")),
            "raw": {"herkunft": row["herkunft"],
                    "collected_at": row.get("collected_at"),
                    "felder": felder}})
    report["sources"] = {
        "by_source": {source: count for source, count in sorted(
            counted.items()) if source not in ("second_entries",
                                               "without_firm")},
        "history": len(old.firms),
        "second_entries": counted["second_entries"],
        "without_firm": counted["without_firm"]}
    return rows


def _persons(old: OldChain, firms, report):
    """The persons to store, and every personal address with its owner."""
    planned = {}
    candidates = defaultdict(list)       # address -> [(uid, key, row)]
    counted = Counter()
    left_out = Counter()
    for row in sorted(old.persons, key=lambda row: row["id"]):
        uid = row["firma_uid"]
        if uid not in firms:
            counted["without_firm"] += 1
            continue
        group = roles.role_group(row.get("rolle"))
        if not roles.stored(group):
            left_out[group] += 1
            if _strip(row.get("email")):
                counted["left_out_addresses"] += 1
            continue
        full_name = _words(row.get("name"))
        key = clean.name_key(full_name)
        if not key:
            counted["without_name"] += 1
            continue
        if (uid, key) in planned:
            counted["same_person_twice"] += 1
        else:
            built = (local_time(firms[uid].get("zuletzt_gebaut"))
                     or datetime.now(BERLIN))
            planned[(uid, key)] = {
                "firma_uid": uid, "full_name": full_name, "name_key": key,
                "first_name": _words(row.get("vorname")),
                "last_name": _words(row.get("nachname")),
                "title": clean.title(full_name),
                "role": _words(row.get("rolle")) or "",
                "role_group": group, "found_on": HISTORY,
                "first_seen": built, "last_seen": built}
        if _strip(row.get("email")):
            address = clean.address(row.get("email"))
            if address is None:
                counted["not_an_address"] += 1
            elif (uid, key) not in {(u, k) for u, k, _ in candidates[address]}:
                candidates[address].append((uid, key, row))
    report["persons"] = {
        "left_out": _only_counted(left_out),
        "left_out_addresses": counted["left_out_addresses"],
        "same_person_twice": counted["same_person_twice"],
        "without_name": counted["without_name"],
        "without_firm": counted["without_firm"],
        "by_group": _only_counted(Counter(
            p["role_group"] for p in planned.values()))}
    return list(planned.values()), candidates, counted["not_an_address"]


def _firm_domain(firm):
    return clean.domain(firm.get("domain"))


def _choose(owners, host, domain_of_owner):
    """The owner whose domain is the address's, else the first."""
    by_domain = [owner for owner in owners if domain_of_owner(owner) == host]
    return (by_domain or owners)[0], bool(by_domain)


def _personal_emails(candidates, firms, register, counted, unchecked):
    rows = []
    for address, owners in candidates.items():
        host = address.split("@", 1)[1]
        (uid, key, row), by_domain = _choose(
            owners, host, lambda owner: _firm_domain(firms[owner[0]]))
        if len(owners) > 1:
            counted["personal_shared"] += 1
            counted["personal_shared_by_domain"] += by_domain
        firm = firms[uid]
        answer = register.answer(row.get("vorname"), row.get("nachname"),
                                 firm.get("website") or firm.get("domain"))
        confirmed = (answer is not None and answer.get("email")
                     and clean.address(answer["email"]) == address)
        if confirmed:
            counted["personal_valid"] += 1
        elif answer is None:
            unchecked["not_in_register"] += 1
        elif not answer.get("email"):
            unchecked["register_without_result"] += 1
        else:
            unchecked["register_other_address"] += 1
        rows.append({
            "address": address, "kind": "personal", "firma_uid": uid,
            "person": (uid, key), "origin": "dropcontact",
            "method": answer.get("qualification") if confirmed else None,
            "status": "valid" if confirmed else "unchecked",
            "checked_by": "dropcontact" if confirmed else None,
            "last_check": local_time(answer["date"]) if confirmed else None})
    return rows


def _general_emails(old: OldChain, firms, personal, counted):
    candidates = defaultdict(list)       # address -> [uid]
    for firm in sorted(old.firms, key=lambda row: row["firma_uid"]):
        if not _strip(firm.get("email_allgemein")):
            continue
        counted["general_fields"] += 1
        found = clean.addresses(firm.get("email_allgemein"))
        if not found:
            counted["general_not_an_address"] += 1
            continue
        if len(found) > 1:
            counted["general_fields_with_more"] += 1
        for address in found:
            if address in personal:
                counted["general_also_personal"] += 1
            elif firm["firma_uid"] not in candidates[address]:
                candidates[address].append(firm["firma_uid"])
    rows = []
    for address, owners in candidates.items():
        uid, by_domain = _choose(owners, address.split("@", 1)[1],
                                 lambda owner: _firm_domain(firms[owner]))
        if len(owners) > 1:
            counted["general_shared"] += 1
            counted["general_shared_by_domain"] += by_domain
        rows.append({
            "address": address, "kind": "generic", "firma_uid": uid,
            "person": None, "origin": HISTORY, "method": None,
            "status": "unchecked", "checked_by": None, "last_check": None})
    return rows


def _domains(register, report):
    newest = {}
    not_a_domain = 0
    for domain, entry in register.catch_all_domains().items():
        cleaned = clean.domain(domain)
        if cleaned is None:
            not_a_domain += 1
        elif cleaned not in newest or entry["date"] > newest[cleaned]:
            newest[cleaned] = entry["date"]
    report["domains"] = {"catch_all": len(newest),
                         "not_a_domain": not_a_domain}
    return [{"domain": domain, "catch_all": True,
             "last_probe": local_time(day)}
            for domain, day in sorted(newest.items())]


def _profiles(old: OldChain, firms, report):
    newest = {}                          # (uid, profile) -> judgment
    counted = Counter()
    for row in old.sources:
        if row["firma_uid"] not in firms:
            continue
        felder = _felder(row)
        fits = felder.get("profil_passt")
        if not isinstance(fits, bool):
            continue
        counted["judgments"] += 1
        profile = profile_of_folder(row.get("herkunft"))
        if profile is None:
            counted["judgments_without_profile"] += 1
            continue
        moment = local_time(row.get("collected_at"))
        judgment = {
            "order": (moment or _EARLIEST, row.get("herkunft") or ""),
            "firma_uid": row["firma_uid"], "profile": profile,
            "profile_version": PROFILE_VERSION,
            "result": "yes" if fits else "no", "method": HISTORY,
            "reason": (_words(felder.get("profil_grund"))
                       or _words(felder.get("profil_typ"))),
            "checked_at": moment}
        key = (row["firma_uid"], profile)
        if key not in newest or judgment["order"] > newest[key]["order"]:
            newest[key] = judgment
    rows = []
    for judgment in newest.values():
        judgment.pop("order")
        if judgment["checked_at"] is None:
            judgment["checked_at"] = local_time(
                firms[judgment["firma_uid"]].get("zuletzt_gebaut"))
        rows.append(judgment)
    for firm in firms.values():
        result = AUTOMATION_RESULT.get(firm.get("offers_automation_services"))
        if result is None:
            continue
        rows.append({
            "firma_uid": firm["firma_uid"], "profile": AUTOMATION_PROFILE,
            "profile_version": PROFILE_VERSION, "result": result,
            "method": HISTORY,
            "reason": _words(firm.get("automation_check_reason")),
            "checked_at": (local_time(firm.get("automation_checked_at"))
                           or local_time(firm.get("zuletzt_gebaut")))})
    rows.sort(key=lambda row: (row["firma_uid"], row["profile"]))

    # The old column it_profil held whichever profile's judgment came
    # last in the order of the folder names - not only IT.
    planned_it = {uid: judgment["result"] for (uid, profile), judgment
                  in newest.items() if profile == "it"}
    compared = Counter()
    for uid, firm in firms.items():
        old_value = firm.get("it_profil")
        old_value = old_value if old_value in ("yes", "no") else None
        new_value = planned_it.get(uid)
        if old_value and new_value:
            compared["same" if old_value == new_value else "different"] += 1
        elif old_value:
            compared["only_old"] += 1
        elif new_value:
            compared["only_new"] += 1
    by_firm = Counter(uid for uid, profile in newest)
    rows_by_profile = defaultdict(Counter)
    for row in rows:
        rows_by_profile[row["profile"]][row["result"]] += 1
    report["profiles"] = {
        "rows": {profile: dict(sorted(results.items()))
                 for profile, results in sorted(rows_by_profile.items())},
        "judgments": counted["judgments"],
        "judgments_without_profile": counted["judgments_without_profile"],
        "firms_in_more_than_one_profile": sum(
            1 for count in by_firm.values() if count > 1),
        "old_it_profil": {key: compared[key] for key in
                          ("same", "different", "only_old", "only_new")}}
    return rows


def _suppression_value(kind, value):
    """Cleaned like the rest - but a blocked entry is never dropped for
    the way it is written: then it stays as it came, in small letters."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    if kind == "domain":
        if text.startswith("*."):
            rest = clean.domain(text[2:])
            return f"*.{rest}" if rest else text
        return clean.domain(text) or text
    if kind == "email":
        return clean.address(text) or text
    return text


def _suppressions(old: OldChain, oliver, report):
    rows = {}

    def add(kind, value, reason, source):
        value = _suppression_value(kind, value)
        if value and (kind, value, source) not in rows:
            rows[(kind, value, source)] = {"kind": kind, "value": value,
                                           "reason": reason,
                                           "source": source}

    for row in sorted(old.blocklist, key=lambda row: row["id"]):
        reason = (_words(row.get("grund")) or _words(row.get("kommentar"))
                  or "Sperrliste")
        add("domain", row.get("domain"), reason, BLOCKLIST_SOURCE)
        add("email", row.get("email"), reason, BLOCKLIST_SOURCE)
    for row in sorted(old.opt_outs, key=lambda row: row["id"]):
        reason = f"opt-out {row.get('datum')}"
        if _words(row.get("weg")):
            reason += f" ({_words(row.get('weg'))})"
        add("email", row.get("email"), reason, OPT_OUT_SOURCE)
        add("company", row.get("firma_uid"), reason, OPT_OUT_SOURCE)
        # The old chain blocks the objecting firm's kennung as a domain
        # (pipeline/config.py, _opt_outs_aus_historie).
        if clean.domain(row.get("kennung")):
            add("domain", row.get("kennung"), reason, OPT_OUT_SOURCE)
    for domain in oliver:
        add("domain", domain, OLIVER_REASON, OLIVER_SOURCE)
    counted = defaultdict(Counter)
    for kind, _, source in rows:
        counted[source][kind] += 1
    report["suppressions"] = {source: dict(sorted(kinds.items()))
                              for source, kinds in sorted(counted.items())}
    return list(rows.values())


def plan(old: OldChain, register, oliver=(), *, master_uids=None) -> Plan:
    """Every row the import will write, and what the planning counted.

    register: the Dropcontact register (pipeline.dropcontact_register).
    oliver: the domains of gesperrt-oliver.txt.
    master_uids: the firma_uids of daten/master.db, to count how many of
    the firms Dafina approved the import for are missing (none should).
    """
    _check_identity(old)
    report = {"old": {
        "firms": len(old.firms), "stamm": len(old.stamm),
        "aliases": len(old.aliases), "sources": len(old.sources),
        "persons": len(old.persons), "blocklist": len(old.blocklist),
        "opt_outs": len(old.opt_outs)}}
    firms = {row["firma_uid"]: row for row in old.firms}
    times_by_uid = defaultdict(list)
    for row in old.sources:
        moment = local_time(row.get("collected_at"))
        if moment and row["firma_uid"] in firms:
            times_by_uid[row["firma_uid"]].append(moment)
    persons_by_uid = defaultdict(list)
    for row in sorted(old.persons, key=lambda row: row["id"]):
        persons_by_uid[row["firma_uid"]].append(row)

    companies = _companies(old, times_by_uid, report)
    sources = _source_records(old, firms, persons_by_uid, report)
    persons, candidates, not_an_address = _persons(old, firms, report)
    counted = Counter(personal_not_an_address=not_an_address)
    unchecked = Counter()
    personal = _personal_emails(candidates, firms, register, counted,
                                unchecked)
    general = _general_emails(old, firms, {row["address"] for row in personal},
                              counted)
    report["emails"] = {
        "personal": len(personal),
        "personal_valid": counted["personal_valid"],
        "personal_unchecked": _only_counted(unchecked),
        "personal_shared": counted["personal_shared"],
        "personal_shared_by_domain": counted["personal_shared_by_domain"],
        "personal_not_an_address": counted["personal_not_an_address"],
        "general": len(general),
        "general_fields": counted["general_fields"],
        "general_fields_with_more": counted["general_fields_with_more"],
        "general_not_an_address": counted["general_not_an_address"],
        "general_also_personal": counted["general_also_personal"],
        "general_shared": counted["general_shared"],
        "general_shared_by_domain": counted["general_shared_by_domain"]}
    domains = _domains(register, report)
    profiles = _profiles(old, firms, report)
    suppressions = _suppressions(old, oliver, report)
    report["master_db"] = None if master_uids is None else {
        "firms": len(master_uids),
        "missing": len(set(master_uids) - set(firms))}
    emails = personal + general
    report["planned"] = {
        "companies": len(companies), "sources": len(sources),
        "persons": len(persons), "emails": len(emails),
        "domains": len(domains), "profiles": len(profiles),
        "suppressions": len(suppressions)}
    return Plan(companies=companies, sources=sources, persons=persons,
                emails=emails, domains=domains, profiles=profiles,
                suppressions=suppressions, report=report)


# -------------------------------------------------------------- the files

def register_files(project_dir) -> list:
    """The files load_register() reads (pipeline/dropcontact_register.py),
    found the way it finds them."""
    laeufe = Path(project_dir) / "laeufe"
    found = set()
    for folder in (laeufe / "leadquellen").glob("*-dropcontact-*"):
        if folder.is_dir():
            found.update(folder.glob("request-id*.json"))
            found.update((folder / "paid-not-sendable.json",
                          folder / "ergebnisse.json"))
    found.update(laeufe.glob("**/zwischenstand.json"))
    found.update(path for path in laeufe.glob("*/*/leads.json")
                 if path.parent.parent.name != "leadquellen")
    return sorted(path for path in found if path.is_file())


def source_files(project_dir) -> list:
    """Every file the import reads."""
    project_dir = Path(project_dir)
    return [*register_files(project_dir), project_dir / OLIVER_FILE,
            project_dir / MASTER_DB, project_dir / STAMM_DB]


def fingerprint_files(paths) -> dict:
    """{path: the sha256 of its bytes, or "missing"}."""
    found = {}
    for path in map(Path, paths):
        if not path.is_file():
            found[str(path)] = "missing"
            continue
        digest = hashlib.sha256()
        with open(path, "rb") as source:
            for block in iter(lambda: source.read(1 << 20), b""):
                digest.update(block)
        found[str(path)] = digest.hexdigest()
    return found


def read_oliver(path) -> list:
    """The domains of gesperrt-oliver.txt: one per line, comments with #."""
    path = Path(path)
    if not path.is_file():
        raise ImportRefused(
            f"{path} is missing. The firms Oliver struck out may never be "
            "written to, so the import does not go on without his list.")
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip().lower()
        if entry and entry not in found:
            found.append(entry)
    return found


def read_master_uids(path):
    """The firma_uids of daten/master.db, or None without the file.

    Opened read-only: the file stays byte for byte as it is.
    """
    path = Path(path)
    if not path.is_file():
        return None
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro",
                                 uri=True)
    try:
        return [uid for (uid,) in connection.execute(
            "SELECT firma_uid FROM companies") if uid]
    finally:
        connection.close()


# ------------------------------------------------------ reading the old chain

def _from_env_file(path, key):
    if path is None or not Path(path).is_file():
        return None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and name.strip() == key:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value or None
    return None


def old_chain_url(environ=None, env_file=settings.ENV_FILE):
    """The address of the old chain's Postgres, for its read-only role.

    Only POSTGRES_READ_URL is taken - from the environment, else from .env.
    The other addresses there may write; they are never used here.
    """
    environ = os.environ if environ is None else environ
    value = environ.get(READ_URL) or _from_env_file(env_file, READ_URL)
    if not value:
        raise ImportRefused(f"{READ_URL} is missing: the old chain is only "
                            f"read with its role {READ_ROLE}")
    url = make_url(value)
    if url.username != READ_ROLE:
        raise ImportRefused(f"{READ_URL} has to name the role {READ_ROLE}, "
                            f"which may only read; it names "
                            f"{url.username!r}")
    return url.set(drivername="postgresql+psycopg")


def _fingerprint(connection) -> dict:
    """Rows and a checksum of every old table: any change shows."""
    found = {}
    for _, table in OLD_TABLES:
        count, digest = connection.execute(text(
            "SELECT count(*), md5(coalesce(string_agg(md5(t::text), '' "
            f"ORDER BY md5(t::text)), '')) FROM {table} t")).one()
        found[table] = {"rows": count, "md5": digest}
    return found


def _reading(url, work):
    """One read-only transaction that sees one moment of the old data."""
    engine = create_engine(url, poolclass=NullPool, connect_args={
        "connect_timeout": 5,
        "options": "-c default_transaction_read_only=on"})
    try:
        with engine.connect().execution_options(
                isolation_level="REPEATABLE READ",
                postgresql_readonly=True) as connection, connection.begin():
            return work(connection)
    finally:
        engine.dispose()


def read_old(url) -> OldChain:
    """The old chain's tables, all of them at one moment."""
    def work(connection):
        fingerprint = _fingerprint(connection)
        return OldChain(fingerprint=fingerprint, **{
            name: [dict(row._mapping) for row
                   in connection.execute(text(f"SELECT * FROM {table}"))]
            for name, table in OLD_TABLES})
    return _reading(url, work)


def old_fingerprint(url) -> dict:
    return _reading(url, _fingerprint)


# ---------------------------------------------------------------- writing

# A company only gets what it does not have yet: a value another job wrote
# later stays.
_FILLED = ("domain", "trading_name", "street", "postcode", "city", "phone",
           "website")

_COMPANIES = f"""
INSERT INTO company AS c (firma_uid, kennung, {", ".join(_FILLED)}, country,
                          first_seen, last_seen)
SELECT firma_uid, kennung, {", ".join(_FILLED)}, country, first_seen,
       last_seen
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    firma_uid text, kennung text, {", ".join(f"{c} text" for c in _FILLED)},
    country text, first_seen timestamptz, last_seen timestamptz)
ON CONFLICT (firma_uid) DO UPDATE SET
    {", ".join(f"{c} = COALESCE(c.{c}, EXCLUDED.{c})" for c in _FILLED)},
    first_seen = LEAST(c.first_seen, EXCLUDED.first_seen),
    last_seen = GREATEST(c.last_seen, EXCLUDED.last_seen),
    updated_at = now()
WHERE {" OR ".join(f"(c.{c} IS NULL AND EXCLUDED.{c} IS NOT NULL)"
                   for c in _FILLED)}
   OR EXCLUDED.first_seen < c.first_seen
   OR EXCLUDED.last_seen > c.last_seen
RETURNING (xmax = 0)
"""

# A record an import wrote follows the old chain; any other stays.
_SOURCES = """
INSERT INTO source_record AS s (source, source_id, firma_uid, domain, url,
                                postcode, fetched_at, raw, discovery_run_id)
SELECT source, source_id, firma_uid, domain, url, postcode, fetched_at, raw,
       CAST(:run AS bigint)
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    source text, source_id text, firma_uid text, domain text, url text,
    postcode text, fetched_at timestamptz, raw jsonb)
ON CONFLICT (source, source_id) DO UPDATE SET
    firma_uid = EXCLUDED.firma_uid, domain = EXCLUDED.domain,
    url = EXCLUDED.url, postcode = EXCLUDED.postcode,
    fetched_at = EXCLUDED.fetched_at, raw = EXCLUDED.raw
WHERE s.discovery_run_id IN (SELECT id FROM discovery_run
                             WHERE source = :run_source)
  AND (s.firma_uid, s.domain, s.url, s.postcode, s.fetched_at, s.raw)
      IS DISTINCT FROM (EXCLUDED.firma_uid, EXCLUDED.domain, EXCLUDED.url,
                        EXCLUDED.postcode, EXCLUDED.fetched_at, EXCLUDED.raw)
RETURNING (xmax = 0)
"""

# Persons and addresses point at the history record of their firm.
_PERSONS = """
INSERT INTO person AS p (firma_uid, full_name, name_key, first_name,
                         last_name, title, role, role_group, found_on,
                         source_record_id, first_seen, last_seen)
SELECT r.firma_uid, r.full_name, r.name_key, r.first_name, r.last_name,
       r.title, r.role, r.role_group, r.found_on, s.id, r.first_seen,
       r.last_seen
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    firma_uid text, full_name text, name_key text, first_name text,
    last_name text, title text, role text, role_group text, found_on text,
    first_seen timestamptz, last_seen timestamptz)
LEFT JOIN source_record s ON s.source = 'history'
                         AND s.source_id = r.firma_uid
ON CONFLICT (firma_uid, name_key) DO UPDATE SET
    full_name = EXCLUDED.full_name, first_name = EXCLUDED.first_name,
    last_name = EXCLUDED.last_name, title = EXCLUDED.title,
    role = EXCLUDED.role, role_group = EXCLUDED.role_group,
    source_record_id = EXCLUDED.source_record_id,
    first_seen = LEAST(p.first_seen, EXCLUDED.first_seen),
    last_seen = GREATEST(p.last_seen, EXCLUDED.last_seen),
    updated_at = now()
WHERE p.found_on = 'history'
  AND ((p.full_name, p.first_name, p.last_name, p.title, p.role,
        p.role_group, p.source_record_id)
       IS DISTINCT FROM (EXCLUDED.full_name, EXCLUDED.first_name,
                         EXCLUDED.last_name, EXCLUDED.title, EXCLUDED.role,
                         EXCLUDED.role_group, EXCLUDED.source_record_id)
       OR EXCLUDED.first_seen < p.first_seen
       OR EXCLUDED.last_seen > p.last_seen)
RETURNING (xmax = 0)
"""

# An address the import wrote follows the old chain - but an older check
# never replaces a newer one, whoever made it.
_EMAILS = """
INSERT INTO email AS e (address, person_id, firma_uid, kind, origin, method,
                        status, checked_by, last_check, source_record_id)
SELECT r.address, p.id, r.firma_uid, r.kind, r.origin, r.method, r.status,
       r.checked_by, r.last_check, s.id
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    address text, person_uid text, person_key text, firma_uid text,
    kind text, origin text, method text, status text, checked_by text,
    last_check timestamptz)
LEFT JOIN person p ON p.firma_uid = r.person_uid
                  AND p.name_key = r.person_key
LEFT JOIN source_record s ON s.source = 'history'
                         AND s.source_id = r.firma_uid
ON CONFLICT (address) DO UPDATE SET
    person_id = EXCLUDED.person_id, firma_uid = EXCLUDED.firma_uid,
    kind = EXCLUDED.kind, origin = EXCLUDED.origin,
    method = EXCLUDED.method, status = EXCLUDED.status,
    checked_by = EXCLUDED.checked_by, last_check = EXCLUDED.last_check,
    source_record_id = EXCLUDED.source_record_id, updated_at = now()
WHERE EXISTS (SELECT 1 FROM source_record h
              WHERE h.id = e.source_record_id AND h.source = 'history')
  AND (e.last_check IS NULL OR EXCLUDED.last_check >= e.last_check)
  AND (e.person_id, e.firma_uid, e.kind, e.origin, e.method, e.status,
       e.checked_by, e.last_check, e.source_record_id)
      IS DISTINCT FROM (EXCLUDED.person_id, EXCLUDED.firma_uid,
                        EXCLUDED.kind, EXCLUDED.origin, EXCLUDED.method,
                        EXCLUDED.status, EXCLUDED.checked_by,
                        EXCLUDED.last_check, EXCLUDED.source_record_id)
RETURNING (xmax = 0)
"""

# What is known about a domain's mail: the newer finding wins.
_DOMAINS = """
INSERT INTO domain_mail AS d (domain, catch_all, last_probe)
SELECT domain, catch_all, last_probe
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    domain text, catch_all boolean, last_probe timestamptz)
ON CONFLICT (domain) DO UPDATE SET
    catch_all = EXCLUDED.catch_all, last_probe = EXCLUDED.last_probe,
    updated_at = now()
WHERE d.last_probe IS NULL OR EXCLUDED.last_probe > d.last_probe
RETURNING (xmax = 0)
"""

# A judgment the import wrote follows the old chain while it is the
# newest; a judgment of another method stays.
_PROFILES = """
INSERT INTO profile_result AS pr (firma_uid, profile, profile_version,
                                  result, method, reason, checked_at)
SELECT firma_uid, profile, profile_version, result, method, reason,
       checked_at
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    firma_uid text, profile text, profile_version integer, result text,
    method text, reason text, checked_at timestamptz)
ON CONFLICT (firma_uid, profile, profile_version) DO UPDATE SET
    result = EXCLUDED.result, reason = EXCLUDED.reason,
    checked_at = EXCLUDED.checked_at
WHERE pr.method = 'history'
  AND EXCLUDED.checked_at >= pr.checked_at
  AND (pr.result, pr.reason, pr.checked_at)
      IS DISTINCT FROM (EXCLUDED.result, EXCLUDED.reason,
                        EXCLUDED.checked_at)
RETURNING (xmax = 0)
"""

# Who is not written to: added, never changed or taken away by an import.
_SUPPRESSIONS = """
INSERT INTO suppression_list (kind, value, reason, source)
SELECT kind, value, reason, source
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
    kind text, value text, reason text, source text)
ON CONFLICT (kind, value, source) DO NOTHING
RETURNING true
"""

# The tables of the Lead Engine, and what makes one of their rows itself.
_TABLES = {
    "companies": ("company", ("firma_uid",)),
    "sources": ("source_record", ("source", "source_id")),
    "persons": ("person", ("firma_uid", "name_key")),
    "emails": ("email", ("address",)),
    "domains": ("domain_mail", ("domain",)),
    "profiles": ("profile_result", ("firma_uid", "profile",
                                    "profile_version")),
    "suppressions": ("suppression_list", ("kind", "value", "source")),
}

# Planned firms that another company stands in the way of. Nothing is
# merged: a person decides.
_IN_THE_WAY = """
WITH planned AS (
    SELECT * FROM unnest(CAST(:uids AS text[]), CAST(:kennungen AS text[]),
                         CAST(:domains AS text[]))
           AS p(firma_uid, kennung, domain))
SELECT
    (SELECT array_agg(p.firma_uid ORDER BY p.firma_uid)
     FROM planned p
     JOIN company c ON c.kennung = p.kennung
                   AND c.firma_uid <> p.firma_uid),
    (SELECT array_agg(p.firma_uid ORDER BY p.firma_uid)
     FROM planned p
     JOIN company c ON c.firma_uid = p.firma_uid
                   AND c.kennung <> p.kennung),
    (SELECT array_agg(p.firma_uid ORDER BY p.firma_uid)
     FROM planned p
     JOIN company holder ON holder.domain = p.domain
                        AND holder.merged_into IS NULL
                        AND holder.firma_uid <> p.firma_uid
     LEFT JOIN company own ON own.firma_uid = p.firma_uid
     WHERE own.firma_uid IS NULL
        OR (own.domain IS NULL AND own.merged_into IS NULL))
"""
_WHY_IN_THE_WAY = ("their kennung belongs to another company",
                   "the company with their firma_uid has another kennung",
                   "their domain belongs to another company")


def _keys(plan: Plan) -> dict:
    """What makes every planned row itself, table by table, as text."""
    rows = {"companies": plan.companies, "sources": plan.sources,
            "persons": plan.persons, "emails": plan.emails,
            "domains": plan.domains, "profiles": plan.profiles,
            "suppressions": plan.suppressions}
    return {name: [tuple(str(row[column]) for column in _TABLES[name][1])
                   for row in rows[name]]
            for name in _TABLES}


def _refuse_doubles(plan: Plan):
    keys = _keys(plan)
    keys["kennungen"] = [row["kennung"] for row in plan.companies]
    twice = {name: len(listed) - len(set(listed))
             for name, listed in keys.items()}
    twice = {name: count for name, count in twice.items() if count}
    if twice:
        raise ImportRefused(
            "the plan holds keys twice (" + ", ".join(
                f"{count} of {name}" for name, count in twice.items())
            + "); nothing is written")


def _refuse_what_stands_in_the_way(connection, plan: Plan):
    found = connection.execute(text(_IN_THE_WAY), {
        "uids": [row["firma_uid"] for row in plan.companies],
        "kennungen": [row["kennung"] for row in plan.companies],
        "domains": [row["domain"] for row in plan.companies]}).one()
    problems = [f"{len(uids)} firm(s): {why} (e.g. {', '.join(uids[:5])})"
                for uids, why in zip(found, _WHY_IN_THE_WAY) if uids]
    if problems:
        raise ImportRefused(
            "firms of the old chain stand in the way of companies in the "
            "Lead Engine database - " + "; ".join(problems) + ". The import "
            "merges nothing: a person decides (AGENTS.md, 15.12.2026).")


def _as_json(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} cannot be written as JSON")


def _upsert(connection, statement, rows, columns, **params) -> dict:
    inserted = updated = 0
    for start in range(0, len(rows), BATCH):
        batch = [{column: row.get(column) for column in columns}
                 for row in rows[start:start + BATCH]]
        result = connection.execute(text(statement), {
            "rows": json.dumps(batch, ensure_ascii=False, default=_as_json),
            **params})
        for (new,) in result:
            inserted += bool(new)
            updated += not new
    return {"inserted": inserted, "updated": updated,
            "untouched": len(rows) - inserted - updated}


def write(connection, plan: Plan, run_id) -> dict:
    """Write the plan in the caller's transaction; the caller commits.

    Returns per table how many rows were new, updated, and left as they
    were. Refuses before writing when the plan holds a key twice, or when
    a company of the database stands in the way of a planned firm.
    """
    _refuse_doubles(plan)
    _refuse_what_stands_in_the_way(connection, plan)
    emails = [{**row, "person_uid": (row["person"] or (None, None))[0],
               "person_key": (row["person"] or (None, None))[1]}
              for row in plan.emails]
    return {
        "companies": _upsert(connection, _COMPANIES, plan.companies, (
            "firma_uid", "kennung", *_FILLED, "country", "first_seen",
            "last_seen")),
        "sources": _upsert(connection, _SOURCES, plan.sources, (
            "source", "source_id", "firma_uid", "domain", "url", "postcode",
            "fetched_at", "raw"), run=run_id, run_source=RUN_SOURCE),
        "persons": _upsert(connection, _PERSONS, plan.persons, (
            "firma_uid", "full_name", "name_key", "first_name", "last_name",
            "title", "role", "role_group", "found_on", "first_seen",
            "last_seen")),
        "emails": _upsert(connection, _EMAILS, emails, (
            "address", "person_uid", "person_key", "firma_uid", "kind",
            "origin", "method", "status", "checked_by", "last_check")),
        "domains": _upsert(connection, _DOMAINS, plan.domains, (
            "domain", "catch_all", "last_probe")),
        "profiles": _upsert(connection, _PROFILES, plan.profiles, (
            "firma_uid", "profile", "profile_version", "result", "method",
            "reason", "checked_at")),
        "suppressions": _upsert(connection, _SUPPRESSIONS, plan.suppressions,
                                ("kind", "value", "reason", "source")),
    }


def check(connection, plan: Plan) -> None:
    """Every planned row is in the database, or ImportRefused."""
    missing = {}
    for name, keys in _keys(plan).items():
        if not keys:
            continue
        table, columns = _TABLES[name]
        parts = range(len(columns))
        count = connection.scalar(text(
            "SELECT count(*) FROM unnest("
            + ", ".join(f"CAST(:k{i} AS text[])" for i in parts)
            + ") AS k(" + ", ".join(f"k{i}" for i in parts) + ") "
            f"WHERE NOT EXISTS (SELECT 1 FROM {table} t WHERE "
            + " AND ".join(f"t.{column}::text = k.k{i}"
                           for i, column in enumerate(columns)) + ")"),
            {f"k{i}": list(values) for i, values in enumerate(zip(*keys))})
        if count:
            missing[name] = count
    if missing:
        raise ImportRefused(
            "check: planned rows are missing in the database (" + ", ".join(
                f"{count} of {name}" for name, count in missing.items())
            + ")")


# ---------------------------------------------------------------- the run

def backup_and_verify() -> dict:
    """The backup before an import (lead_engine/backup.py), restored once
    into a database of its own to prove that it comes back."""
    dump = backup.create()
    return {"dump": str(dump), **backup.verify(dump)}


def _unchanged(old_url, fingerprint, files, files_before) -> dict:
    """Is the old data still as the import found it?"""
    return {"old_chain": old_fingerprint(old_url) == fingerprint,
            "files": fingerprint_files(files) == files_before}


def _finish(engine, run_id, status, report, error=None):
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE discovery_run SET status = :status, "
            "counts = CAST(:counts AS jsonb), errors = CAST(:errors AS jsonb),"
            " completed_at = now() WHERE id = :id"), {
                "status": status, "id": run_id,
                "counts": json.dumps(report, default=str),
                "errors": json.dumps([] if error is None else
                                     [f"{type(error).__name__}: {error}"])})


def run(*, old_url=None, target_url=None, project_dir=PROJECT,
        dry_run=False, make_backup=None) -> dict:
    """Read, plan, and - unless it is a dry run - back up, write, check.

    old_url: the old chain's Postgres (default: POSTGRES_READ_URL).
    target_url: the Lead Engine database (default: its settings).
    make_backup: called once before anything is written; an import without
    it is refused (AGENTS.md: a backup before every import).
    Returns the report: numbers only.
    """
    from pipeline.dropcontact_register import load_register

    if not dry_run and make_backup is None:
        raise ImportRefused("a backup is made before every import "
                            "(AGENTS.md); run() needs make_backup")
    project_dir = Path(project_dir)
    old_url = old_chain_url() if old_url is None else old_url
    if target_url is None:
        target_url = settings.database_url(settings.load())
    files = source_files(project_dir)
    files_before = fingerprint_files(files)
    old = read_old(old_url)
    planned = plan(old, load_register(project_dir),
                   read_oliver(project_dir / OLIVER_FILE),
                   master_uids=read_master_uids(project_dir / MASTER_DB))
    report = {"dry_run": dry_run, **planned.report,
              "old_fingerprint": old.fingerprint, "files_read": len(files)}
    if dry_run:
        report["unchanged"] = _unchanged(old_url, old.fingerprint, files,
                                         files_before)
        return report

    report["backup"] = make_backup()
    engine = create_engine(target_url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            report["run_id"] = connection.scalar(text(
                "INSERT INTO discovery_run (source, params) "
                "VALUES (:source, CAST(:params AS jsonb)) RETURNING id"), {
                    "source": RUN_SOURCE,
                    "params": json.dumps({"old": report["old"],
                                          "backup": report["backup"]},
                                         default=str)})
        try:
            with engine.begin() as connection:
                report["written"] = write(connection, planned,
                                          report["run_id"])
                check(connection, planned)
        except BaseException as error:
            report.pop("written", None)         # rolled back
            with suppress(Exception):
                _finish(engine, report["run_id"], "failed", report, error)
            raise
        try:
            report["unchanged"] = _unchanged(old_url, old.fingerprint, files,
                                             files_before)
        except Exception as error:
            # The import is in and checked; only this proof is missing.
            report["unchanged"] = {"error": f"{type(error).__name__}: "
                                            f"{error}"}
        _finish(engine, report["run_id"], "done", report)
    finally:
        engine.dispose()
    return report


# ------------------------------------------------------------ the command

def _write_private(path, report):
    """A file only its owner may read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                           0o600), "w", encoding="utf-8") as target:
        json.dump(report, target, indent=2, ensure_ascii=False, default=str)
        target.write("\n")


def _print_summary(report, path):
    if report.get("dry_run"):
        print("dry run: read and planned, nothing written")
    else:
        print(f"imported (discovery_run {report.get('run_id')})")
    written = report.get("written") or {}
    for table, count in (report.get("planned") or {}).items():
        line = f"  {table:<13} {count:>7} planned"
        if table in written:
            done = written[table]
            line += (f", {done['inserted']} new, {done['updated']} updated, "
                     f"{done['untouched']} left as they were")
        print(line)
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    if "unchanged" in report:
        print(f"  old data still as it was: {report['unchanged']}")
    print(f"report: {path}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 2: the old chain's data into the Lead Engine "
                    "database.")
    parser.add_argument("--dry-run", action="store_true",
                        help="read and plan only: no backup, nothing written")
    asked = parser.parse_args(argv)
    try:
        report = run(dry_run=asked.dry_run,
                     make_backup=None if asked.dry_run else backup_and_verify)
    except (ImportRefused, backup.BackupError,
            settings.SettingsError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: a database is not reachable ({reason})",
              file=sys.stderr)
        return 1
    stamp = datetime.now(BERLIN).strftime("%Y%m%d-%H%M%S")
    path = (Path(REPORTS)
            / f"{'dry-run' if asked.dry_run else 'import'}-{stamp}.json")
    _write_private(path, report)
    _print_summary(report, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
