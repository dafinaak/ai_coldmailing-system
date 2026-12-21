"""Phase 5, V4: proposals to merge, and the person's yes or no.

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026; the rule: AGENTS.md, "Identiteti i firmës", 15.12.2026 - the
name and the postcode, and Splink, only propose; a person confirms.

- Name + postcode: two active firms with the same postcode and the same
  name without its legal form, in small letters, umlauts written out
  (ä = ae).
- Splink (with DuckDB): compares name, street, city and phone of the active
  firms with the same postcode or the same phone, and proposes the pairs
  with a match probability of at least PROPOSE_AT. Its weights are fixed
  (SPLINK_MODEL), not trained, so that the same firms always give the same
  proposals; they and PROPOSE_AT are a first guess, measured in zone 30
  (V9) before anybody relies on them.

A proposal waits in company_merge until a person confirms it (the merge is
then in force, decided by that person) or rejects it. A pair that has a row
there - proposed, rejected, merged or undone - is not proposed again. If
nobody looks at a proposal, nothing happens: a firm twice costs little, the
same e-mail is not sent twice.
"""
from __future__ import annotations

from collections import Counter
import logging
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import merge

PROPOSE_AT = 0.9
NAME_POSTCODE_RULE = ("the same postcode and the same name without its "
                      "legal form: only proposed")
SPLINK_RULE = (f"Splink: name, street, city and phone of firms with the same "
               f"postcode or phone, match probability at least {PROPOSE_AT}: "
               "only proposed")
# The weights of the comparisons: for each level, how often two records of
# one firm (m) and of two firms (u) are in it. First guess, 21.12.2026.
SPLINK_MODEL = {
    "version": "2026-12-21.1",
    "probability_two_random_records_match": 0.001,
    "name": {"thresholds": [0.95, 0.88],
             "m": [0.7, 0.15, 0.1, 0.05], "u": [0.0005, 0.001, 0.01, 0.9885]},
    "street": {"m": [0.8, 0.2], "u": [0.01, 0.99]},
    "city": {"m": [0.95, 0.05], "u": [0.3, 0.7]},
    "phone": {"m": [0.6, 0.4], "u": [0.0001, 0.9999]},
}
_FORM_WORDS = re.compile(
    r"\b(?:gmbh|ggmbh|mbh|ug|haftungsbeschraenkt|ag|kgaa|kg|ohg|gbr|ek|"
    r"e\s?k|ev|e\s?v|eg|se|partg|partnerschaftsgesellschaft|mbb|co|und co|"
    r"ltd|limited|inc|gesellschaft mit beschraenkter haftung)\b")


def _fold(value) -> str:
    folded = (value or "").casefold()
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        folded = folded.replace(umlaut, written)
    return folded


def name_key(name) -> Optional[str]:
    """"Müller IT-Service GmbH & Co. KG" -> "mueller it service"."""
    words = " ".join(re.findall(r"[a-z0-9]+", _fold(name)))
    words = _FORM_WORDS.sub(" ", words)
    return " ".join(words.split()) or None


def street_key(street) -> Optional[str]:
    """"Lindenstraße 5", "Lindenstr. 5" -> "lindenstr5"."""
    folded = re.sub(r"stra(?:ss)e\b|str\b\.?", "str", _fold(street))
    return re.sub(r"[^a-z0-9]", "", folded) or None


def city_key(city) -> Optional[str]:
    return " ".join(re.findall(r"[a-z0-9]+", _fold(city))) or None


def phone_key(phone) -> Optional[str]:
    """The number as dialled inside Germany, digits only: "+49 511 12 34"
    and "0511/1234" are "05111234"; None when too short to tell firms."""
    raw = (phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0049"):
        digits = "0" + digits[4:]
    elif raw.startswith("+49") or (digits.startswith("49")
                                   and not raw.startswith("0")
                                   and len(digits) > 10):
        digits = "0" + digits[2:]
    return digits if len(digits) >= 6 else None


# ------------------------------------------------------------------ firms

_ACTIVE = """
SELECT firma_uid, legal_name, trading_name, street, postcode, city, phone,
       domain, first_seen
FROM company WHERE merged_into IS NULL ORDER BY firma_uid
"""


def active_firms(connection) -> dict:
    return {row.firma_uid: row._asdict()
            for row in connection.execute(text(_ACTIVE))}


def name_postcode_pairs(firms) -> list[dict]:
    """Pairs with the same postcode and the same name (legal or trading)."""
    keys = {}
    for uid, firm in firms.items():
        if not firm["postcode"]:
            continue
        for name in {name_key(firm["legal_name"]),
                     name_key(firm["trading_name"])} - {None}:
            keys.setdefault((firm["postcode"], name), set()).add(uid)
    found = {}
    for (postcode, name), uids in sorted(keys.items()):
        uids = sorted(uids)
        for position, one in enumerate(uids):
            for other in uids[position + 1:]:
                found.setdefault((one, other), {
                    "kind": "name_postcode", "uids": [one, other],
                    "evidence": {"rule": NAME_POSTCODE_RULE,
                                 "postcode": postcode, "name_key": name}})
    return list(found.values())


def _splink_rows(firms):
    rows = []
    for uid, firm in firms.items():
        rows.append((uid, name_key(firm["trading_name"] or firm["legal_name"]),
                     street_key(firm["street"]), firm["postcode"] or None,
                     city_key(firm["city"]), phone_key(firm["phone"])))
    return rows


def splink_pairs(firms, at=PROPOSE_AT) -> list[dict]:
    """The pairs Splink gives at least the probability at."""
    import duckdb
    from splink import DuckDBAPI, Linker, SettingsCreator, block_on
    import splink.comparison_library as cl

    rows = [row for row in _splink_rows(firms) if row[3] or row[5]]
    if len(rows) < 2:
        return []
    model = SPLINK_MODEL
    database = duckdb.connect()
    try:
        database.execute(
            "CREATE TABLE firms (unique_id VARCHAR, name VARCHAR, street "
            "VARCHAR, postcode VARCHAR, city VARCHAR, phone VARCHAR)")
        database.executemany("INSERT INTO firms VALUES (?, ?, ?, ?, ?, ?)",
                             rows)
        settings = SettingsCreator(
            link_type="dedupe_only",
            comparisons=[
                cl.JaroWinklerAtThresholds(
                    "name", model["name"]["thresholds"]).configure(
                    m_probabilities=model["name"]["m"],
                    u_probabilities=model["name"]["u"]),
                *(cl.ExactMatch(column).configure(
                    m_probabilities=model[column]["m"],
                    u_probabilities=model[column]["u"])
                  for column in ("street", "city", "phone"))],
            blocking_rules_to_generate_predictions=[block_on("postcode"),
                                                    block_on("phone")],
            probability_two_random_records_match=model[
                "probability_two_random_records_match"])
        api = DuckDBAPI(connection=database)
        linker = Linker(api.register("firms"), settings,
                        log_level=logging.WARNING)
        scored = linker.inference.predict(threshold_match_probability=at,
                                          warning_mode="never")
        found = []
        for row in sorted(scored.as_record_list(), key=lambda r: (
                -r["match_probability"], r["unique_id_l"], r["unique_id_r"])):
            one, other = sorted((row["unique_id_l"], row["unique_id_r"]))
            found.append({
                "kind": "splink", "uids": [one, other],
                "evidence": {
                    "rule": SPLINK_RULE, "model": model["version"],
                    "match_probability": round(row["match_probability"], 6),
                    "match_weight": round(row["match_weight"], 3),
                    "compared": {column: [row.get(f"{column}_l"),
                                          row.get(f"{column}_r")]
                                 for column in ("name", "street", "postcode",
                                                "city", "phone")}}})
        return found
    finally:
        database.close()


# ------------------------------------------------------------------- plan

def plan(connection, with_splink=True) -> list[dict]:
    """The proposals a run would write: "propose", or "known" when the pair
    has a row in company_merge already (proposed, rejected, merged,
    undone)."""
    firms = active_firms(connection)
    decided = merge._decided(connection)
    pairs = name_postcode_pairs(firms)
    if with_splink:
        seen = {tuple(pair["uids"]) for pair in pairs}
        pairs += [pair for pair in splink_pairs(firms)
                  if tuple(pair["uids"]) not in seen]
    actions = []
    for pair in pairs:
        first, second = merge._older(firms, pair["uids"])
        known = decided.get(frozenset((first, second)))
        actions.append({
            "action": "known" if known else "propose", "kind": pair["kind"],
            "known_as": sorted(known or ()),
            "primary": merge._shown(firms[first]),
            "merged": merge._shown(firms[second]),
            "first_seen": {first: firms[first]["first_seen"].isoformat(),
                           second: firms[second]["first_seen"].isoformat()},
            "evidence": pair["evidence"]})
    return actions


def apply(connection, actions=None, with_splink=True) -> dict:
    """Write the proposals, in one transaction; nothing else may change."""
    connection.execute(text(merge._LOCK))
    actions = plan(connection, with_splink) if actions is None else actions
    before, links, merges = (merge._guarded(connection),
                             merge._links(connection),
                             merge._merges(connection))
    written = Counter()
    for action in actions:
        written[f"{action['action']}_{action['kind']}"] += 1
        if action["action"] != "propose":
            continue
        action["merge_id"] = merge._write_merge(
            connection, action["primary"]["firma_uid"],
            action["merged"]["firma_uid"], action["kind"],
            {**action["evidence"], "first_seen": action["first_seen"]},
            status="proposed")
    after = merge._merges(connection)
    if (merge._guarded(connection) != before
            or merge._links(connection) != links
            or any(after.get(key) != row for key, row in merges.items())):
        raise merge.MergeRefused("writing the proposals changed more than "
                                 "the proposals - nothing is written")
    return dict(written)


# --------------------------------------------------------- yes and no

def _proposal(connection, merge_id, by):
    if not (by or "").strip() or by.strip() == "auto":
        raise merge.MergeRefused("a person decides a proposal: give who")
    connection.execute(text(merge._LOCK))
    row = connection.execute(text(
        "SELECT * FROM company_merge WHERE id = :id FOR UPDATE"),
        {"id": merge_id}).first()
    if row is None:
        raise merge.MergeRefused(f"there is no proposal {merge_id}")
    if row.status != "proposed":
        raise merge.MergeRefused(f"{merge_id} is {row.status}, not a "
                                 "proposal that waits")
    return row


def confirm(connection, merge_id, by) -> dict:
    """A person says yes: the younger firm is merged into the older one,
    decided by that person. Both have to be active still."""
    row = _proposal(connection, merge_id, by)
    active = set(connection.scalars(text(
        "SELECT firma_uid FROM company WHERE firma_uid IN (:one, :other) "
        "AND merged_into IS NULL"),
        {"one": row.primary_uid, "other": row.merged_uid}))
    if active != {row.primary_uid, row.merged_uid}:
        raise merge.MergeRefused(
            "one of the two firms was merged since the proposal - nothing "
            "is done; the next proposals run shows the pair as it is now")
    before, links = merge._guarded(connection), merge._links(connection)
    connection.execute(text(
        "UPDATE company SET merged_into = :primary WHERE firma_uid = :merged "
        "AND merged_into IS NULL"),
        {"primary": row.primary_uid, "merged": row.merged_uid})
    connection.execute(text(
        "UPDATE company_merge SET status = 'merged', decided_by = :by, "
        "decided_at = now() WHERE id = :id"),
        {"id": merge_id, "by": by.strip()})
    if (merge._guarded(connection) != before or merge._links(connection)
            != {**links, row.merged_uid: row.primary_uid}):
        raise merge.MergeRefused("confirming changed more than the merge - "
                                 "nothing is written")
    return {"merge_id": merge_id, "primary": row.primary_uid,
            "merged": row.merged_uid, "decided_by": by.strip()}


def reject(connection, merge_id, by) -> dict:
    """A person says no: the pair is never proposed again."""
    row = _proposal(connection, merge_id, by)
    connection.execute(text(
        "UPDATE company_merge SET status = 'rejected', decided_by = :by, "
        "decided_at = now() WHERE id = :id"),
        {"id": merge_id, "by": by.strip()})
    return {"merge_id": merge_id, "primary": row.primary_uid,
            "merged": row.merged_uid, "decided_by": by.strip()}


def waiting(connection) -> list[dict]:
    """The proposals that wait for a person, the newest first."""
    return [row._asdict() for row in connection.execute(text(
        "SELECT m.id, m.evidence_kind, m.evidence, m.created_at, "
        "m.primary_uid, p.legal_name AS primary_legal_name, "
        "p.trading_name AS primary_trading_name, p.domain AS primary_domain, "
        "m.merged_uid, o.legal_name AS merged_legal_name, "
        "o.trading_name AS merged_trading_name, o.domain AS merged_domain "
        "FROM company_merge m JOIN company p ON p.firma_uid = m.primary_uid "
        "JOIN company o ON o.firma_uid = m.merged_uid "
        "WHERE m.status = 'proposed' ORDER BY m.created_at DESC, m.id DESC"))]
