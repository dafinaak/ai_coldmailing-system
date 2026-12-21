"""Phase 5, V3: firms merged on strong evidence, and taken apart again.

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026; the rule: AGENTS.md, "Identiteti i firmës", 15.12.2026.

A merge is automatic only on strong evidence:

- the register: the same number at the same court, both read from a sure
  Impressum - one that shows one firm (companies.NOT_ONE_FIRM) - and the
  kind of register fits both legal forms (HRB a GmbH, HRA a KG ...). A KG
  whose page gives only the HRB of its general partner, the GmbH, shares
  that number with every other KG of the same partner: there the kind does
  not fit the form, and the pair is only proposed.
- the domain: a firm without a domain whose own website is the domain of
  another firm. A domain only a source row of a firm shows is proposed.

The older firm (first_seen) stays the primary; the other gets merged_into,
and company_merge keeps the evidence. Nothing is moved: persons, e-mails,
rows and judgments stay at their firm; a merged firm counts as part of its
primary through chain(). The firm's own fields stay as they were (also
updated_at), so that undoing a merge gives back the database as it was;
company_merge keeps the merge, and the undoing, for good.

A pair a person rejected or a merge that was undone is never merged again
by the machine; a pair that is proposed waits for a person
(lead_engine/merge_proposals.py).
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import companies, discovery
from lead_engine.models import Base, Company

# Which legal forms a kind of register holds (Handelsregister A and B,
# Partnerschafts-, Genossenschafts-, Gesellschafts- and Vereinsregister).
FORMS_OF_REGISTER = {
    "HRB": frozenset({"GmbH", "gGmbH", "UG", "UG (haftungsbeschränkt)", "AG",
                      "KGaA", "GmbH & Co. KGaA", "SE"}),
    "HRA": frozenset({"KG", "OHG", "e.K.", "GmbH & Co. KG",
                      "UG (haftungsbeschränkt) & Co. KG", "AG & Co. KG",
                      "SE & Co. KG"}),
    "PR": frozenset({"PartG", "PartG mbB"}),
    "GnR": frozenset({"eG"}),
    "GsR": frozenset({"GbR"}),
    "VR": frozenset({"e.V."}),
}
REGISTER_RULE = ("the same register number at the same court, both read from "
                 "a sure Impressum, and the kind of register fits both legal "
                 "forms")
WEBSITE_RULE = ("the firm has no domain of its own, and its website is the "
                "domain of the other firm")
SOURCE_RULE = ("a source row of the firm shows a domain another firm has: "
               "only proposed")
NOT_FITTING = "the kind of register does not fit the legal form"
_LOCK = "SELECT pg_advisory_xact_lock(hashtext('lead_engine.merge'))"
_COURT_WORDS = frozenset({"amtsgericht", "amtsgerichts", "amtsgerichtes",
                          "registergericht", "ag"})


class MergeRefused(RuntimeError):
    """A merge or its undoing that may not be done; nothing was written."""


# ------------------------------------------------------------------- keys

def _fold(value) -> str:
    folded = (value or "").casefold()
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        folded = folded.replace(umlaut, written)
    return folded


def court_key(court) -> Optional[str]:
    """The court, the same however it is written: "Amtsgericht Hannover",
    "AG Hannover"; "Berlin (Charlottenburg)", "Berlin-Charlottenburg" and
    "Charlottenburg" are one court. None without a place."""
    words = set(re.findall(r"[a-z0-9]+", _fold(court))) - _COURT_WORDS
    if "charlottenburg" in words:
        words.add("berlin")
    return " ".join(sorted(words)) or None


def number_key(number) -> Optional[str]:
    """"HRB 12345 B" -> "HRB12345B": the number without its spaces."""
    found = re.sub(r"\s+", "", (number or "")).upper()
    return found or None


def register_kind(number) -> Optional[str]:
    found = re.match(r"\s*(HRB|HRA|GNR|GSR|PR|VR)", (number or "").upper())
    if not found:
        return None
    return {"GNR": "GnR", "GSR": "GsR"}.get(found.group(1), found.group(1))


def fits(number, legal_form) -> bool:
    return legal_form in FORMS_OF_REGISTER.get(register_kind(number), ())


# ------------------------------------------------------------------ chain

# Every firm and the active firm it counts as part of. Merging always goes
# into an active firm and undoing only takes a link away: no circle.
# CHAIN opens a query with it: the table chain(firma_uid, primary_uid).
CHAIN = """
WITH RECURSIVE chain(firma_uid, primary_uid) AS (
    SELECT firma_uid, firma_uid FROM company WHERE merged_into IS NULL
    UNION ALL
    SELECT c.firma_uid, chain.primary_uid
    FROM company c JOIN chain ON c.merged_into = chain.firma_uid)
"""
_CHAIN = CHAIN + "SELECT firma_uid, primary_uid FROM chain"


def chain(connection) -> dict:
    """{firma_uid: the active firm it is part of} - itself when active."""
    return dict(connection.execute(text(_CHAIN)).all())


def _firms(connection) -> dict:
    return {row.firma_uid: row._asdict() for row in connection.execute(text(
        "SELECT firma_uid, kennung, domain, legal_name, trading_name, "
        "legal_form, postcode, city, website, first_seen, merged_into "
        "FROM company"))}


def _decided(connection) -> dict:
    """{frozenset(pair): {statuses}} of every merge and proposal there is."""
    found = defaultdict(set)
    for row in connection.execute(text(
            "SELECT primary_uid, merged_uid, status FROM company_merge")):
        found[frozenset((row.primary_uid, row.merged_uid))].add(row.status)
    return found


# ------------------------------------------------------------- evidence

# The newest Impressum of every firm's domain (as pages.newest) and the
# rules' reading of it.
_REGISTERS = """
WITH newest AS (
    SELECT DISTINCT ON (domain) id, domain, url, content_digest, fetched_at
    FROM page
    WHERE kind IN ('impressum', 'kontakt')
      AND domain IN (SELECT domain FROM company WHERE domain IS NOT NULL)
    ORDER BY domain, kind = 'impressum' DESC, fetched_at DESC, id DESC)
SELECT c.firma_uid, c.domain, n.id AS page_id, n.url, n.fetched_at,
       r.id AS record_id, r.raw->'reading' AS reading
FROM company c
JOIN newest n ON n.domain = c.domain
JOIN source_record r ON r.source = 'impressum'
     AND r.source_id = n.url || '#' || n.content_digest
ORDER BY c.firma_uid
"""


def _value(found) -> Optional[str]:
    return found.get("value") if isinstance(found, dict) else found


def registers(connection) -> list[dict]:
    """The register every firm's sure Impressum gives."""
    found = []
    for row in connection.execute(text(_REGISTERS)):
        reading = row.reading or {}
        if set(reading.get("unsure") or []) & companies.NOT_ONE_FIRM:
            continue
        court = _value(reading.get("register_court"))
        number = _value(reading.get("register_number"))
        if not (court_key(court) and number_key(number)):
            continue
        found.append({
            "firma_uid": row.firma_uid, "domain": row.domain,
            "legal_name": _value(reading.get("legal_name")),
            "legal_form": reading.get("legal_form"),
            "register_court": court, "register_number": number,
            "court_key": court_key(court), "number_key": number_key(number),
            "fits": fits(number, reading.get("legal_form")),
            "page_id": row.page_id, "url": row.url,
            "fetched_at": row.fetched_at.isoformat(),
            "impressum_record": row.record_id})
    return found


_WEBSITES = """
SELECT x.firma_uid, x.website FROM company x
WHERE x.domain IS NULL AND x.website IS NOT NULL
ORDER BY x.firma_uid
"""

_SOURCE_DOMAINS = """
SELECT s.firma_uid, h.firma_uid AS holder, s.domain,
       array_agg(s.source || ':' || s.source_id ORDER BY s.source,
                 s.source_id) AS rows
FROM source_record s
JOIN company h ON h.domain = s.domain
WHERE s.firma_uid IS NOT NULL AND s.firma_uid <> h.firma_uid
GROUP BY s.firma_uid, h.firma_uid, s.domain
ORDER BY s.firma_uid, h.firma_uid
"""


def evidence(connection) -> list[dict]:
    """Every pair the evidence shows: (kind, strong, uids, evidence)."""
    found = []
    groups = defaultdict(list)
    for register in registers(connection):
        groups[(register["court_key"], register["number_key"])].append(
            register)
    for (court, number), members in sorted(groups.items()):
        if len({m["firma_uid"] for m in members}) < 2:
            continue
        # The firms whose form fits are one firm; one whose form does not
        # fit (a KG with its partner's HRB) is only proposed to them.
        fitting = [m for m in members if m["fits"]]
        if len({m["firma_uid"] for m in fitting}) >= 2:
            found.append({
                "kind": "register", "strong": True,
                "uids": sorted({m["firma_uid"] for m in fitting}),
                "evidence": {"rule": REGISTER_RULE, "court_key": court,
                             "number_key": number, "readings": fitting}})
        if len(fitting) < len(members):
            found.append({
                "kind": "register", "strong": False,
                "uids": sorted({m["firma_uid"] for m in members}),
                "evidence": {"rule": NOT_FITTING, "court_key": court,
                             "number_key": number, "readings": members}})
    holders = dict(connection.execute(text(
        "SELECT domain, firma_uid FROM company WHERE domain IS NOT NULL")
    ).all())
    for row in connection.execute(text(_WEBSITES)):
        domain = discovery.website_domain(row.website)
        holder = holders.get(domain)
        if holder is None or holder == row.firma_uid:
            continue
        found.append({
            "kind": "domain", "strong": True,
            "uids": [row.firma_uid, holder],
            "evidence": {"rule": WEBSITE_RULE, "domain": domain,
                         "website": row.website, "holder": holder}})
    for row in connection.execute(text(_SOURCE_DOMAINS)):
        found.append({
            "kind": "domain", "strong": False,
            "uids": [row.firma_uid, row.holder],
            "evidence": {"rule": SOURCE_RULE, "domain": row.domain,
                         "holder": row.holder, "rows": row.rows[:20],
                         "row_count": len(row.rows)}})
    return found


# ------------------------------------------------------------------- plan

def _older(firms, uids):
    return sorted(uids, key=lambda uid: (firms[uid]["first_seen"], uid))


def _shown(firm) -> dict:
    return {name: firm[name] for name in (
        "firma_uid", "legal_name", "trading_name", "domain", "postcode",
        "city")}


def plan(connection) -> list[dict]:
    """What a merge run would do, firm by firm, in order: "merge" (strong
    evidence), "propose", "held_back" (a person rejected or undid this
    pair) or "one_firm" (already one firm)."""
    firms = _firms(connection)
    tops = chain(connection)
    decided = _decided(connection)
    actions = []
    for pair in evidence(connection):
        members = _older(firms, {tops[uid] for uid in pair["uids"]})
        if len(members) < 2:
            actions.append({"action": "one_firm", "kind": pair["kind"],
                            "uids": pair["uids"],
                            "evidence": pair["evidence"]})
            continue
        primary, others = members[0], members[1:]
        for other in others:
            # The pair as it stands after the merges planned before it.
            first, second = _older(firms, {tops[primary], tops[other]})
            if first == second:
                action = "one_firm"
            elif decided.get(frozenset((first, second)), set()) & {
                    "rejected", "undone"}:
                action = "held_back"
            elif not pair["strong"]:
                action = ("waiting" if decided.get(frozenset((first, second)))
                          else "propose")
            else:
                action = "merge"
                for uid, top in tops.items():
                    if top == second:
                        tops[uid] = first
            actions.append({
                "action": action, "kind": pair["kind"],
                "primary": _shown(firms[first]),
                "merged": _shown(firms[second]),
                "first_seen": {first: firms[first]["first_seen"].isoformat(),
                               second: firms[second]["first_seen"]
                               .isoformat()},
                "evidence": pair["evidence"]})
    return actions


def counts(actions) -> dict:
    return dict(Counter(f"{a['action']}_{a['kind']}" for a in actions))


# ------------------------------------------------------------------ write

def _write_merge(connection, primary, merged, kind, found, by="auto",
                 status="merged") -> int:
    merge_id = connection.scalar(text(
        "INSERT INTO company_merge (primary_uid, merged_uid, status, "
        "evidence_kind, evidence, decided_by, decided_at) VALUES "
        "(:primary, :merged, :status, :kind, CAST(:evidence AS jsonb), :by, "
        "CASE WHEN :status = 'proposed' THEN NULL ELSE now() END) "
        "RETURNING id"), {
            "primary": primary, "merged": merged, "status": status,
            "kind": kind, "by": by,
            "evidence": json.dumps(found, ensure_ascii=False, default=str)})
    if status == "merged":
        changed = connection.execute(text(
            "UPDATE company SET merged_into = :primary "
            "WHERE firma_uid = :merged AND merged_into IS NULL"),
            {"primary": primary, "merged": merged}).rowcount
        if changed != 1:
            raise MergeRefused(f"{merged} is no longer an active firm")
    return merge_id


def _guarded(connection) -> dict:
    """Everything a merge run or an undoing must leave as it is: every
    table but company_merge and the link of the firms (merged_into)."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("company", "company_merge")}
    columns = [c.name for c in Company.__table__.columns
               if c.name != "merged_into"]
    parts["company"] = f"(SELECT {', '.join(columns)} FROM company)"
    return discovery.checksum(connection, parts)


def _links(connection) -> dict:
    return dict(connection.execute(text(
        "SELECT firma_uid, merged_into FROM company "
        "WHERE merged_into IS NOT NULL")).all())


def _merges(connection) -> dict:
    return {row.id: row._asdict() for row in connection.execute(text(
        "SELECT * FROM company_merge"))}


def apply(connection, actions=None) -> dict:
    """Write what plan() shows, in one transaction: the merges and the
    proposals. Checks before and after that nothing else changed: no field
    of a firm, no link there was, no merge there was; else MergeRefused,
    and the caller's transaction is rolled back."""
    connection.execute(text(_LOCK))
    actions = plan(connection) if actions is None else actions
    before, links, merges = (_guarded(connection), _links(connection),
                             _merges(connection))
    written = Counter()
    merged = {}
    for action in actions:
        if action["action"] not in ("merge", "propose"):
            written[f"{action['action']}_{action['kind']}"] += 1
            continue
        primary = action["primary"]["firma_uid"]
        other = action["merged"]["firma_uid"]
        status = "merged" if action["action"] == "merge" else "proposed"
        found = {**action["evidence"], "merged_by": "auto",
                 "first_seen": action["first_seen"]}
        merge_id = _write_merge(connection, primary, other, action["kind"],
                                found, status=status)
        action["merge_id"] = merge_id
        written[f"{action['action']}_{action['kind']}"] += 1
        if status == "merged":
            merged[other] = primary
    after_links = _links(connection)
    problems = []
    if _guarded(connection) != before:
        problems.append("a firm's own fields or another table changed")
    if after_links != {**links, **merged}:
        problems.append("a link there was changed")
    after_merges = _merges(connection)
    if any(after_merges.get(merge_id) != row
           for merge_id, row in merges.items()):
        problems.append("a merge there was changed")
    if problems:
        raise MergeRefused("; ".join(problems) + " - nothing is written")
    return dict(written)


def undo(connection, merge_id, by, reason) -> dict:
    """Take one merge back: the merged firm is active again, as it was; the
    merge stays in company_merge as undone, with who and why."""
    if not (by or "").strip() or not (reason or "").strip():
        raise MergeRefused("undoing a merge needs who does it and why")
    connection.execute(text(_LOCK))
    row = connection.execute(text(
        "SELECT * FROM company_merge WHERE id = :id FOR UPDATE"),
        {"id": merge_id}).first()
    if row is None:
        raise MergeRefused(f"there is no merge {merge_id}")
    if row.status != "merged":
        raise MergeRefused(f"merge {merge_id} is {row.status}, not in force")
    firm = connection.execute(text(
        "SELECT merged_into, domain FROM company WHERE firma_uid = :uid "
        "FOR UPDATE"), {"uid": row.merged_uid}).one()
    if firm.merged_into != row.primary_uid:
        raise MergeRefused(f"{row.merged_uid} is not merged into "
                           f"{row.primary_uid} any more")
    if firm.domain and connection.scalar(text(
            "SELECT count(*) FROM company WHERE domain = :domain "
            "AND merged_into IS NULL"), {"domain": firm.domain}):
        raise MergeRefused(f"another active firm has {firm.domain} now")
    before, links = _guarded(connection), _links(connection)
    connection.execute(text(
        "UPDATE company SET merged_into = NULL WHERE firma_uid = :uid"),
        {"uid": row.merged_uid})
    connection.execute(text(
        "UPDATE company_merge SET status = 'undone', undone_at = now(), "
        "undone_reason = :reason, decided_by = :by WHERE id = :id"),
        {"id": merge_id, "reason": reason.strip(), "by": by.strip()})
    expected = {uid: top for uid, top in links.items()
                if uid != row.merged_uid}
    if _guarded(connection) != before or _links(connection) != expected:
        raise MergeRefused("undoing changed more than the merge - nothing "
                           "is written")
    return {"merge_id": merge_id, "primary": row.primary_uid,
            "active_again": row.merged_uid}
