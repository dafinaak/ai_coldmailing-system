"""What the pages of phase 7 keep: saved searches, the exclusions added by
hand, and the record of the exports (V9, V12; 21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026. These are the only things a page writes (V12), besides the
record of an export (lead_engine/export.py):

- a saved search is a name and its filters. It is never deleted, only put
  aside: its exports point at it;
- an exclusion added by hand goes to the Lead Engine's own list, source
  "manual", with its reason and who added it. Only those can be taken out
  here; the other lists have their own place (the global list of domains
  at /domains, the opt-outs, the history).
"""
import json

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from lead_engine import merge, search
from pipeline.sperrliste_pruefung import domain_von

MANUAL = "manual"
KINDS = ("email", "domain", "company")
NAME_LENGTH = 120


class Refused(ValueError):
    """Not written: the reason says why."""


# ----------------------------------------------------------- searches

_SEARCHES = """
SELECT s.id, s.name, s.filters, s.created_by, s.created_at, s.archived_at,
       count(e.id) AS exports, max(e.created_at) AS last_export
FROM search s LEFT JOIN export e ON e.search_id = s.id
WHERE (s.archived_at IS NULL) = :active
GROUP BY s.id ORDER BY s.created_at DESC, s.id DESC
"""


def _name(name) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        raise Refused("a search needs a name")
    if len(name) > NAME_LENGTH:
        raise Refused(f"a name of at most {NAME_LENGTH} characters")
    return name


def save(connection, name, filters: search.Filters, created_by=None) -> int:
    """A new saved search; a name is used once."""
    name = _name(name)
    try:
        with connection.begin_nested():
            return connection.scalar(text(
                "INSERT INTO search (name, filters, created_by) VALUES "
                "(:name, CAST(:filters AS jsonb), :by) RETURNING id"), {
                    "name": name, "by": created_by,
                    "filters": json.dumps(filters.to_json(),
                                          ensure_ascii=False)})
    except IntegrityError:
        raise Refused(f"a search called {name!r} exists already") from None


def searches(connection, archived=False) -> list:
    return [row._asdict() for row in connection.execute(
        text(_SEARCHES), {"active": not archived})]


def one(connection, search_id):
    row = connection.execute(text(
        "SELECT id, name, filters, created_by, created_at, archived_at "
        "FROM search WHERE id = :id"), {"id": search_id}).one_or_none()
    return row._asdict() if row else None


def archive(connection, search_id, back=False) -> None:
    """Put aside (back=True: taken back); never deleted."""
    done = connection.execute(text(
        "UPDATE search SET archived_at = CASE WHEN :back THEN NULL "
        "ELSE now() END, updated_at = now() WHERE id = :id"),
        {"id": search_id, "back": back})
    if not done.rowcount:
        raise Refused("no such search")


# ------------------------------------------------------------ exports

_EXPORTS = """
SELECT e.id, e.name, e.profile, e.created_by, e.created_at, e.file_name,
       e.format, e.counts, e.search_id, s.name AS search_name
FROM export e LEFT JOIN search s ON s.id = e.search_id
WHERE (CAST(:search AS bigint) IS NULL OR e.search_id = :search)
ORDER BY e.created_at DESC, e.id DESC LIMIT :limit
"""


def exports(connection, search_id=None, limit=200) -> list:
    return [row._asdict() for row in connection.execute(
        text(_EXPORTS), {"search": search_id, "limit": limit})]


def an_export(connection, export_id):
    row = connection.execute(text(
        "SELECT id, name, profile, file_name, format, created_at "
        "FROM export WHERE id = :id"), {"id": export_id}).one_or_none()
    return row._asdict() if row else None


# --------------------------------------------------------- exclusions

def exclusions(connection) -> list:
    """Every entry of the Lead Engine's list, with where it came from."""
    return [row._asdict() for row in connection.execute(text(
        "SELECT id, kind, value, reason, source, added_at, added_by "
        "FROM suppression_list ORDER BY added_at DESC, id DESC"))]


def clean_value(connection, kind, value) -> str:
    raw = str(value or "").strip()
    if kind == "email":
        address = raw.lower()
        if address.count("@") != 1 or address.startswith("@") or \
                "." not in address.rpartition("@")[2] or " " in address:
            raise Refused(f"not an address: {raw!r}")
        return address
    if kind == "domain":
        domain = domain_von(raw).lstrip("*.")
        if "." not in domain or "@" in domain or " " in domain:
            raise Refused(f"not a domain: {raw!r}")
        return domain
    if kind == "company":
        primary = connection.scalar(text(
            merge.CHAIN + "SELECT primary_uid FROM chain "
                          "WHERE firma_uid = :uid"), {"uid": raw.lower()})
        if primary is None:
            raise Refused(f"no firm with the id {raw!r}")
        return primary
    raise Refused(f"unknown kind: {kind!r}; one of {', '.join(KINDS)}")


def add_exclusion(connection, kind, value, reason, added_by) -> int:
    reason = " ".join(str(reason or "").split())
    if not reason:
        raise Refused("say why")
    if not added_by:
        raise Refused("who adds it?")
    value = clean_value(connection, kind, value)
    found = connection.scalar(text(
        "INSERT INTO suppression_list (kind, value, reason, source, "
        "added_by) VALUES (:kind, :value, :reason, :source, :by) "
        "ON CONFLICT (kind, value, source) DO NOTHING RETURNING id"), {
            "kind": kind, "value": value, "reason": reason,
            "source": MANUAL, "by": added_by})
    if found is None:
        raise Refused(f"{value} is on the list already")
    return found


def remove_exclusion(connection, entry_id) -> dict:
    """Takes out an entry added by hand; the other lists are not changed
    here."""
    row = connection.execute(text(
        "SELECT id, kind, value, source FROM suppression_list "
        "WHERE id = :id"), {"id": entry_id}).one_or_none()
    if row is None:
        raise Refused("no such entry")
    if row.source != MANUAL:
        raise Refused(f"this entry comes from {row.source}: it is changed "
                      f"there, not here")
    connection.execute(text("DELETE FROM suppression_list WHERE id = :id"),
                       {"id": entry_id})
    return row._asdict()
