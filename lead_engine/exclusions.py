"""Who is left out of a list, and where they go (phase 7, V7; 21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026. Applied to every search before it is shown and before every
export, so the page and the file count the same rows.

Nothing is dropped without a trace: a row that is moved goes to a sheet of
its own with its reason (the rule of 01.12.2026, "lëvizet, nuk fshihet").
In this order, the first that applies:

1. not listed at all, as today: the live blocklist - the list of /domains
   with the opt-outs, read with the function of the old chain and matched
   as there (a domain with everything below it, an address exactly) - and
   the Lead Engine's own suppression_list; an address that bounced or
   unsubscribed at Instantly;
2. "contacted": the address was sent to before - by Instantly
   (send_event), or in a campaign of the old chain that went out
   (pipeline/dedupe.py). No time limit: nobody gets the same offer twice;
3. "prozess": on a list for "unternehmensberater" (Beratung), a person who
   is on a Prozess list keeps that list (AGENTS.md, 01.12.2026);
4. "listed": the person is on another list already - an earlier export of
   the Lead Engine, or a FERTIG list of the old chain. The earlier exports
   of the same saved search do not count: a list written again keeps its
   people, with a note. Uploaded into a campaign of Instantly (phase 8)
   counts always, the same search too: till the mail goes, then it is
   "contacted".

The blocklist is read fresh for every list. When it cannot be read, no list
is written: an empty blocklist looks like "nobody is blocked", and under
that assumption mail goes out (pipeline/config.py says the same).
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import instantly_history, merge
from pipeline.sperrliste_pruefung import domain_von, gesperrte_domains, \
    ist_gesperrt

LIST_PATTERNS = ("*-Liste-Emails-Zona*-FERTIG-*.xlsx",
                 "*-Liste-Emails-Zonat-*.xlsx")
PROFILE_OF_PREFIX = {"IT": "it", "Prozess": "prozess",
                     "Beratung": "unternehmensberater"}
LIST_SHEET = "Versandfertig"
TITLES = frozenset({"dr", "prof", "dipl", "ing", "herr", "frau", "mag",
                    "med", "rer", "nat", "phil", "jur", "habil"})
DROPPED = ("blocklist", "bounced", "unsubscribed")


class ExclusionsRefused(RuntimeError):
    """What decides who is left out cannot be read: no list is written."""


@dataclass(frozen=True)
class ListEntry:
    """One row of a list of the old chain."""
    profile: Optional[str]
    address: str
    person: str
    domain: str
    file: str


@dataclass
class Context:
    """What the exclusions need from outside the Lead Engine, read once
    for one search or one export."""
    blocklist: list
    read_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc))
    contacted: frozenset = frozenset()
    lists: tuple = ()
    list_files: tuple = ()


def person_key(name) -> str:
    """A person's name for comparing lists: small letters, no titles, no
    punctuation."""
    words = re.sub(r"[^\w]+", " ", str(name or "").casefold()).split()
    return " ".join(word for word in words if word not in TITLES)


# ------------------------------------------------------- from outside

def live_blocklist(daten_dir) -> list:
    """The blocklist of /domains with the opt-outs - the one function the
    old chain reads it with; it fails loudly, never empty."""
    from pipeline.config import lade_globale_sperrlisten_eintraege
    return lade_globale_sperrlisten_eintraege(daten_dir)


def old_contacted(daten_dir) -> set:
    """The addresses of the old chain's campaigns that went out."""
    laeufe = Path(daten_dir) / "laeufe"
    # No run here (Windows, the tests): nothing to ask the old chain's
    # base about.
    if not (any(laeufe.glob("*/leads.json"))
            or any(laeufe.glob("*/*/leads.json"))):
        return set()
    from pipeline.dedupe import _bekannte_emails
    return _bekannte_emails(laeufe, alle_kampagnen_dir=laeufe)


def old_lists(daten_dir) -> tuple:
    """(entries, files) of the FERTIG and decade lists of the old chain in
    the folder of the data: their sheet "Versandfertig", read only."""
    files = sorted({path for pattern in LIST_PATTERNS
                    for path in Path(daten_dir).glob(pattern)})
    entries = []
    for path in files:
        entries.extend(read_list(path))
    return entries, [path.name for path in files]


def read_list(path) -> list:
    from openpyxl import load_workbook
    profile = PROFILE_OF_PREFIX.get(Path(path).name.split("-Liste-")[0])
    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:
        raise ExclusionsRefused(
            f"the list {Path(path).name} cannot be read ({error}): who is "
            f"on it cannot be checked") from error
    try:
        sheet = (book[LIST_SHEET] if LIST_SHEET in book.sheetnames
                 else book.worksheets[0])
        rows = sheet.iter_rows(values_only=True)
        header = [str(cell or "").strip() for cell in next(rows, ())]
        where = {name: header.index(name) for name in
                 ("Person", "E-Mail", "Webseite") if name in header}
        if "E-Mail" not in where:
            raise ExclusionsRefused(
                f"the list {Path(path).name} has no column \"E-Mail\"")
        found = []
        for row in rows:
            def cell(name):
                at = where.get(name)
                return (str(row[at] or "").strip()
                        if at is not None and at < len(row) else "")
            address = cell("E-Mail").lower()
            person = person_key(cell("Person"))
            if not address and not person:
                continue
            found.append(ListEntry(profile, address, person,
                                   domain_von(cell("Webseite")),
                                   Path(path).name))
        return found
    finally:
        book.close()


def load_context(daten_dir, blocklist=None, contacted=None,
                 lists=None) -> Context:
    """Everything outside the Lead Engine the exclusions need, read now.
    The readers can be replaced (the tests give their own)."""
    try:
        entries = list((blocklist or live_blocklist)(daten_dir))
    except Exception as error:
        raise ExclusionsRefused(
            f"the blocklist cannot be read ({type(error).__name__}: "
            f"{error}); without it no list is written") from error
    try:
        sent = set((contacted or old_contacted)(daten_dir))
    except Exception as error:
        raise ExclusionsRefused(
            f"the campaigns of the old chain cannot be read "
            f"({type(error).__name__}: {error}); who was written to "
            f"cannot be checked") from error
    found, files = (lists or old_lists)(daten_dir)
    return Context(entries, contacted=frozenset(a.lower() for a in sent),
                   lists=tuple(found), list_files=tuple(files))


# ------------------------------------------------------ from the base

_ADDRESSES_OF = """
SELECT person_id, address FROM email
WHERE person_id = ANY(CAST(:persons AS bigint[]))
"""

_EVENTS = """
SELECT address, event, campaign_id, campaign_name, occurred_at
FROM send_event
WHERE address = ANY(CAST(:addresses AS text[]))
  AND event IN ('sent', 'bounced', 'unsubscribed')
ORDER BY occurred_at, id
"""

_SUPPRESSED = "SELECT kind, value FROM suppression_list"

_BLOCKED_FIRMS = merge.CHAIN + """
SELECT DISTINCT ch.primary_uid FROM chain ch
WHERE ch.firma_uid = ANY(CAST(:uids AS text[]))
"""

_PUSHED = """
SELECT r.address, r.person_id, r.id, p.campaign_id, p.campaign_name,
       p.started_at, e.profile
FROM instantly_push_row r
JOIN instantly_push p ON p.id = r.push_id
JOIN export_review v ON v.id = p.review_id
JOIN export e ON e.id = v.export_id
WHERE r.outcome = 'uploaded'
  AND (r.address = ANY(CAST(:addresses AS text[]))
       OR r.person_id = ANY(CAST(:persons AS bigint[])))
ORDER BY p.started_at, r.id
"""

_EARLIER = """
SELECT r.address, r.person_id, e.id, e.name, e.profile, e.search_id,
       e.created_at
FROM export_row r JOIN export e ON e.id = r.export_id
WHERE r.sheet = 'send'
  AND (r.address = ANY(CAST(:addresses AS text[]))
       OR r.person_id = ANY(CAST(:persons AS bigint[])))
ORDER BY e.created_at, e.id
"""


@dataclass
class Known:
    """What the base says about the people of one search."""
    # person id: every address of theirs - a person who unsubscribed or
    # was written to under one address is not written to under another.
    addresses: dict
    # address: event: the events, oldest first.
    events: dict
    # kind: values; "firms": the active firms a blocked firm is part of.
    suppressed: dict
    # Earlier exports' rows of the sheet "send", by address and by person.
    by_address: dict
    by_person: dict
    # Uploads into Instantly (phase 8), by address and by person.
    pushed_by_address: dict = field(default_factory=dict)
    pushed_by_person: dict = field(default_factory=dict)


def known(connection, rows) -> Known:
    persons = sorted({row.person_id for row in rows})
    addresses = defaultdict(set)
    for person, value in connection.execute(text(_ADDRESSES_OF),
                                            {"persons": persons}):
        addresses[person].add(value)
    for row in rows:
        if row.address:
            addresses[row.person_id].add(row.address)
    every = sorted({value for found in addresses.values()
                    for value in found})
    events = defaultdict(lambda: defaultdict(list))
    for event in connection.execute(text(_EVENTS), {"addresses": every}):
        events[event.address][event.event].append(event)
    suppressed = defaultdict(set)
    for kind, value in connection.execute(text(_SUPPRESSED)):
        suppressed[kind].add(value)
    if suppressed["company"]:
        suppressed["firms"] = set(connection.scalars(text(_BLOCKED_FIRMS), {
            "uids": sorted(suppressed["company"])}))
    by_address, by_person = defaultdict(list), defaultdict(list)
    for row in connection.execute(text(_EARLIER), {"addresses": every,
                                                   "persons": persons}):
        if row.address:
            by_address[row.address].append(row)
        if row.person_id is not None:
            by_person[row.person_id].append(row)
    pushed_by_address, pushed_by_person = defaultdict(list), defaultdict(list)
    for row in connection.execute(text(_PUSHED), {"addresses": every,
                                                  "persons": persons}):
        pushed_by_address[row.address].append(row)
        if row.person_id is not None:
            pushed_by_person[row.person_id].append(row)
    return Known(addresses, events, suppressed, by_address, by_person,
                 pushed_by_address, pushed_by_person)


# ------------------------------------------------------------- apply

def _day(moment) -> str:
    return f"{moment:%d.%m.%Y}" if moment else ""


def _iso(moment) -> Optional[str]:
    return moment.isoformat() if moment else None


def _unique(groups, key) -> list:
    seen, found = set(), []
    for group in groups:
        for item in group:
            if key(item) not in seen:
                seen.add(key(item))
                found.append(item)
    return found


def apply(connection, result, context: Context, profile=None,
          search_id=None, own_export=None) -> None:
    """Moves or drops the rows of a search result (lead_engine/search.py)
    by V7, and counts what it did. own_export: the export whose rows these
    are (phase 8: checked again before an upload) - being on it is not
    being on another list."""
    base = known(connection, result.rows)
    domains = gesperrte_domains(context.blocklist) | base.suppressed["domain"]
    blocked = ({str(entry.get("email") or "").strip().lower()
                for entry in context.blocklist if entry.get("email")}
               | base.suppressed["email"])
    lists_by_address, lists_by_person = defaultdict(list), defaultdict(list)
    for entry in context.lists:
        if entry.address:
            lists_by_address[entry.address].append(entry)
        if entry.person and entry.domain:
            lists_by_person[(entry.person, entry.domain)].append(entry)

    kept, dropped = [], []
    for row in result.rows:
        mine = base.addresses.get(row.person_id, set()) | (
            {row.address} if row.address else set())
        reason = _dropped(row, mine, domains, blocked, base)
        if reason:
            row.sheet, row.reason = "dropped", reason
            dropped.append(row)
            result.counts[f"dropped_{reason.split(':')[0]}"] += 1
            continue
        earlier = [e for e in _unique(
            [base.by_person.get(row.person_id, ()),
             *(base.by_address.get(value, ()) for value in sorted(mine))],
            key=lambda e: e.id) if own_export is None or e.id != own_export]
        same = [e for e in earlier
                if search_id is not None and e.search_id == search_id]
        others = [e for e in earlier if e not in same]
        on_lists = _unique(
            [*(lists_by_address.get(value, ()) for value in sorted(mine)),
             lists_by_person.get((person_key(row.person),
                                  domain_von(row.website or row.domain)),
                                 ())],
            key=lambda entry: entry)
        pushed = _unique(
            [base.pushed_by_person.get(row.person_id, ()),
             *(base.pushed_by_address.get(value, ()) for value in
               sorted(mine))], key=lambda p: p.id)
        moved = _moved(row, mine, base, context, profile, others, on_lists,
                       pushed)
        if moved:
            row.sheet, row.reason = moved
        elif same:
            row.hints.append(
                f"Schon im Export Nr. {same[-1].id} derselben Suche "
                f"({_day(same[-1].created_at)})")
        kept.append(row)
    result.rows = kept
    result.dropped = dropped
    for row in kept:
        result.counts[f"sheet_{row.sheet}"] += 1
    result.freshness = {
        "blocklist_entries": len(context.blocklist),
        "blocklist_read_at": context.read_at.isoformat(),
        "old_lists": len(context.list_files),
        "old_campaign_addresses": len(context.contacted),
        "instantly_read_at": _iso(instantly_history.last_read(connection)),
    }


def _dropped(row, mine, domains, blocked, base) -> Optional[str]:
    if mine & blocked:
        return "blocklist: address"
    website = row.website or row.domain
    if website and ist_gesperrt(website, domains):
        return "blocklist: domain"
    if row.address and ist_gesperrt(row.address.rpartition("@")[2],
                                    domains):
        return "blocklist: domain of the address"
    if row.firma_uid in base.suppressed.get("firms", ()):
        return "blocklist: firm"
    if any(base.events.get(value, {}).get("unsubscribed") for value in mine):
        return "unsubscribed"
    if base.events.get(row.address, {}).get("bounced"):
        return "bounced"
    return None


def _moved(row, mine, base, context, profile, others, on_lists,
           pushed=()):
    sent = sorted((event for value in mine
                   for event in base.events.get(value, {}).get("sent", ())),
                  key=lambda event: event.occurred_at)
    if sent:
        last = sent[-1]
        return "contacted", (f"Instantly: "
                             f"{last.campaign_name or last.campaign_id}, "
                             f"{_day(last.occurred_at)} ({last.address})")
    old = sorted(mine & context.contacted)
    if old:
        return "contacted", f"Frühere Kampagne ({old[0]})"
    lists = ([(p.profile, f"Instantly: hochgeladen in "
                          f"{p.campaign_name or p.campaign_id} "
                          f"({_day(p.started_at)})") for p in pushed]
             + [(e.profile, f"Export {e.name} ({_day(e.created_at)})")
                for e in others]
             + [(entry.profile, f"Liste {entry.file}") for entry in on_lists])
    if profile == "unternehmensberater":
        prozess = [where for kind, where in lists if kind == "prozess"]
        if prozess:
            return "prozess", f"Prozess: {prozess[0]}"
    if profile == "prozess":
        # The Prozess list keeps the person (AGENTS.md, 01.12.2026); the
        # Beratung list is the one to give them up.
        beratung = [where for kind, where in lists
                    if kind == "unternehmensberater"]
        if beratung:
            row.hints.append(f"Auch auf einer Beratung-Liste ({beratung[0]}):"
                             f" dort nach \"Prozess - hequr\" verschieben")
        lists = [(kind, where) for kind, where in lists
                 if kind != "unternehmensberater"]
    if lists:
        return "listed", lists[0][1]
    return None
