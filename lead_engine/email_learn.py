"""Phase 6, V3 and V11: what the known addresses teach about the formats of
their domains (21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A).

A piece of evidence is one personal address of a named person whose format
can be read (lead_engine/email_format.detect). Where it comes from, the
strongest first:

    delivered    sent through Instantly, and no bounce after 7 days (V10)
    verified     built by us and found "valid" by a check (V6)
    dropcontact  checked by Dropcontact ("valid"): the old chain's answers
                 (phase 2) and the fallback's (V9)
    history      an address of the old chain that is "valid"
    published    written on the firm's own pages (Impressum, home page)

Not evidence: an address that is invalid, bounced or catch-all; one
Instantly saw bounce; one nobody confirmed (a guess of ours not yet checked,
an unchecked Dropcontact address); one on a free mail domain (gmail.com
...); one whose format cannot be read (counted). One address is one vote.

The order of the formats:

- overall: every piece of evidence, plus the order phase 0 measured on
  2.515 addresses (docs/lead-engine-faza0-raport.md, 0.3) weighing as
  PRIOR_WEIGHT addresses - a database with little evidence still has an
  order, one with much follows its own;
- per domain: P(format) = (seen at the domain + S x overall share) /
  (evidence at the domain + S), S = DOMAIN_WEIGHT - a domain's own examples
  pull the order to them, the overall order fills in the rest;
- per provider: counted and shown; it enters the order only when the
  backtest shows that it helps (V11) - at phase 0 it did not.

learn() writes, for every domain with evidence, its most likely format, how
likely it is, and the evidence itself (address, source, date) into
domain_mail; a domain whose evidence is gone loses its learned format.

backtest() is V11: every known address hidden in turn, its format learned
from the others, and the place of the real address among the guesses
counted - free, and nothing is asked or written.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, email_format, impressum_rules, mail_provider
from lead_engine.models import Base

SOURCE = "email_learn"
SOURCES = ("delivered", "verified", "dropcontact", "history", "published")
DELIVERED_AFTER_DAYS = 7     # V10 [supozim]: a bounce comes long before
PRIOR_WEIGHT = 10
DOMAIN_WEIGHT = 2
MAX_EXAMPLES = 20            # pieces of evidence kept per domain
MAX_GUESSES = 5

_PHASE0 = {
    ("first.last", "joined/std", "joined/std"): 969,
    ("f.last", "joined/std", "joined/std"): 415,
    ("last", "joined/std", "joined/std"): 393,
    ("first", "joined/std", "joined/std"): 253,
    ("fl", "joined/std", "joined/std"): 239,
    ("flast", "joined/std", "joined/std"): 198,
    ("firstlast", "joined/std", "joined/std"): 29,
}
# Phase 0, test 0.3 (15.12.2026): the share of each format, [provuar].
PHASE0 = {fmt: count / sum(_PHASE0.values())
          for fmt, count in _PHASE0.items()}


def key(fmt) -> str:
    """A format as it is stored: "first.last joined/std joined/std"."""
    return " ".join(fmt)


def fmt_of(stored: str) -> tuple:
    return tuple(stored.split(" "))


_INITIAL = re.compile(r"^[^\W\d_]\.?$")


def clean_name(name) -> str:
    """A name as the formats use it, without its middle initials ("Hans P."
    is "Hans"): no firm writes them into an address. Titles are dropped by
    email_format itself."""
    return " ".join(word for word in (name or "").split()
                    if not _INITIAL.match(word))


def domain_of(address: str) -> str:
    return address.rpartition("@")[2]


# ------------------------------------------------------------ evidence

@dataclass(frozen=True)
class Evidence:
    email_id: int
    address: str
    local: str
    domain: str
    first: str
    last: str
    source: str
    when: Optional[datetime]
    fmt: Optional[tuple]          # None: no known format fits
    firma_uid: Optional[str]


_EVIDENCE = """
SELECT e.id, e.address, e.origin, e.status, e.last_check, e.created_at,
       e.firma_uid, p.first_name, p.last_name,
       EXISTS (SELECT 1 FROM send_event b WHERE b.address = e.address
               AND b.event = 'bounced') AS bounced,
       (SELECT min(s.occurred_at) FROM send_event s
        WHERE s.address = e.address AND s.event = 'sent') AS first_sent
FROM email e JOIN person p ON p.id = e.person_id
WHERE e.kind = 'personal'
  AND e.status NOT IN ('invalid', 'bounced', 'catch_all')
  AND (CAST(:domains AS text[]) IS NULL
       OR split_part(e.address, '@', 2) = ANY(CAST(:domains AS text[])))
ORDER BY e.id
"""

_VALID_FROM = {"generated": "verified", "dropcontact": "dropcontact",
               "history": "history", "published": "published"}


def _source(row, now) -> Optional[str]:
    if row.bounced:
        return None
    if (row.first_sent is not None
            and row.first_sent <= now - timedelta(days=DELIVERED_AFTER_DAYS)):
        return "delivered"
    if row.status == "valid":
        return _VALID_FROM.get(row.origin)
    if row.origin == "published":
        return "published"
    return None


def evidence(connection, domains=None) -> tuple[list[Evidence], Counter]:
    """The evidence in the database (of these domains only, when given),
    and the numbers of what was taken and left out."""
    now = connection.scalar(text("SELECT now()"))
    found, numbers = [], Counter()
    listed = sorted(domains) if domains is not None else None
    for row in connection.execute(text(_EVIDENCE), {"domains": listed}):
        source = _source(row, now)
        if source is None:
            numbers["not_confirmed"] += 1
            continue
        local, _, domain = row.address.rpartition("@")
        if mail_provider.is_free_mail(domain):
            numbers["free_mail"] += 1
            continue
        first, last = clean_name(row.first_name), clean_name(row.last_name)
        if not first or not last:
            numbers["without_name"] += 1
            continue
        fmt = email_format.detect(first, last, local)
        numbers[f"source: {source}"] += 1
        numbers["readable" if fmt else "unreadable"] += 1
        when = row.first_sent if source == "delivered" else (
            row.last_check or row.created_at)
        found.append(Evidence(row.id, row.address, local, domain, first,
                              last, source, when, fmt, row.firma_uid))
    return found, numbers


# ------------------------------------------------------------- orders

def shares(counts: Counter) -> dict:
    """The share of each format: the counted ones, and phase 0's order
    weighing as PRIOR_WEIGHT addresses."""
    counted = {fmt: n for fmt, n in counts.items() if fmt and n > 0}
    total = sum(counted.values()) + PRIOR_WEIGHT
    found = {fmt: PRIOR_WEIGHT * share / total
             for fmt, share in PHASE0.items()}
    for fmt, n in counted.items():
        found[fmt] = found.get(fmt, 0.0) + n / total
    return found


def overall(found) -> dict:
    return shares(Counter(e.fmt for e in found if e.fmt))


def domain_probabilities(domain_counts: Counter, overall_shares: dict) -> dict:
    """P(format) for one domain: its own evidence, filled up by the
    overall order."""
    counted = {fmt: n for fmt, n in (domain_counts or {}).items()
               if fmt and n > 0}
    seen = sum(counted.values())
    if not seen:
        return dict(overall_shares)
    found = {fmt: DOMAIN_WEIGHT * share / (seen + DOMAIN_WEIGHT)
             for fmt, share in overall_shares.items()}
    for fmt, n in counted.items():
        found[fmt] = found.get(fmt, 0.0) + n / (seen + DOMAIN_WEIGHT)
    return found


def order(probabilities: dict) -> list[tuple]:
    return sorted(probabilities, key=lambda fmt: (-probabilities[fmt],
                                                  key(fmt)))


# ------------------------------------------------------------- guesses

@dataclass(frozen=True)
class Guess:
    local: str
    probability: float
    fmt: tuple
    from_domain: bool             # the format was seen at this domain


_LOCAL = re.compile(r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$")


def guesses(first, last, probabilities: dict, domain_counts=None
            ) -> list[Guess]:
    """Every local part the formats give for this name, the likeliest first;
    formats that write the same local part add up. Left out (V4): a short
    umlaut ("u" for "ü") the domain has not shown, and a local part that
    reads like a firm's mailbox (the initials of Ingo Tamm are "it")."""
    domain_counts = domain_counts or Counter()
    first, last = clean_name(first), clean_name(last)
    total, best = defaultdict(float), {}
    for fmt, probability in probabilities.items():
        if probability <= 0 or len(fmt) != 3:
            continue
        pattern, first_label, last_label = fmt
        if pattern not in email_format.PATTERNS:
            continue
        if (("/short" in first_label or "/short" in last_label)
                and domain_counts.get(fmt, 0) <= 0):
            continue
        spelled_first = email_format.spell(first, first_label)
        spelled_last = email_format.spell(last, last_label)
        if not spelled_first or not spelled_last:
            continue
        local = email_format.render(pattern, spelled_first, spelled_last)
        if (not _LOCAL.match(local) or ".." in local or len(local) > 64
                or impressum_rules.is_generic(local)):
            continue
        total[local] += probability
        if local not in best or probability > best[local][0]:
            best[local] = (probability, fmt)
    ranked = sorted(total, key=lambda local: (-total[local],
                                              -best[local][0], local))
    return [Guess(local, round(total[local], 6), best[local][1],
                  domain_counts.get(best[local][1], 0) > 0)
            for local in ranked]


def every_local(first, last, probabilities: dict) -> set[str]:
    """Every local part this name can get, likely or not - for the rule
    that a guess two heads of one firm would share is nobody's (V4)."""
    return {guess.local for guess in guesses(
        first, last, {fmt: 1.0 for fmt in probabilities},
        Counter({fmt: 1 for fmt in probabilities}))}


def method(guess: Guess) -> str:
    pattern, first_label, last_label = guess.fmt
    return (f"{pattern} ({first_label}, {last_label}), "
            f"{'domain' if guess.from_domain else 'overall'}")


# --------------------------------------------------------------- learn

_UPSERT = """
INSERT INTO domain_mail AS d (domain, learned_format, format_confidence,
                              format_evidence)
VALUES (:domain, :learned, :confidence, CAST(:evidence AS jsonb))
ON CONFLICT (domain) DO UPDATE SET
    learned_format = EXCLUDED.learned_format,
    format_confidence = EXCLUDED.format_confidence,
    format_evidence = EXCLUDED.format_evidence, updated_at = now()
WHERE d.learned_format IS DISTINCT FROM EXCLUDED.learned_format
   OR d.format_confidence IS DISTINCT FROM EXCLUDED.format_confidence
   OR d.format_evidence IS DISTINCT FROM EXCLUDED.format_evidence
"""

_FORGET = """
UPDATE domain_mail SET learned_format = NULL, format_confidence = NULL,
       format_evidence = '{}'::jsonb, updated_at = now()
WHERE (learned_format IS NOT NULL OR format_evidence <> '{}'::jsonb)
  AND domain <> ALL(CAST(:domains AS text[]))
"""


def _when(value) -> Optional[str]:
    return None if value is None else value.date().isoformat()


def learned(items, base) -> Optional[dict]:
    """What one domain's evidence says: its likeliest format, how likely,
    and the evidence. None when none of it can be read."""
    counts = Counter(e.fmt for e in items if e.fmt)
    if not counts:
        return None
    probabilities = domain_probabilities(counts, base)
    top = max(counts, key=lambda fmt: (probabilities[fmt], counts[fmt],
                                       key(fmt)))
    newest = sorted(items, key=lambda e: (e.when is None, e.when),
                    reverse=True)
    return {
        "learned": key(top),
        "confidence": round(probabilities[top], 4),
        "evidence": {
            "counts": {key(fmt): n for fmt, n in sorted(
                counts.items(), key=lambda pair: (-pair[1], key(pair[0])))},
            "unreadable": sum(1 for e in items if not e.fmt),
            "examples": [{"address": e.address, "source": e.source,
                          "date": _when(e.when),
                          "format": key(e.fmt) if e.fmt else None}
                         for e in newest[:MAX_EXAMPLES]],
            "domain_weight": DOMAIN_WEIGHT,
        },
    }


def learn(connection) -> dict:
    """Write what the evidence says about each domain; returns the numbers
    and the overall order."""
    found, numbers = evidence(connection)
    base = overall(found)
    per_domain = defaultdict(list)
    for item in found:
        per_domain[item.domain].append(item)
    kept = []
    for domain in sorted(per_domain):
        result = learned(per_domain[domain], base)
        if result is None:
            numbers["domains_unreadable"] += 1
            continue
        kept.append(domain)
        changed = connection.execute(text(_UPSERT), {
            "domain": domain, "learned": result["learned"],
            "confidence": result["confidence"],
            "evidence": json.dumps(result["evidence"], sort_keys=True)})
        numbers["domains_learned"] += 1
        numbers["domains_changed"] += changed.rowcount
        numbers["domains_with_more_than_one"] += (
            sum(result["evidence"]["counts"].values()) > 1)
    numbers["domains_forgotten"] = connection.execute(
        text(_FORGET), {"domains": kept}).rowcount
    return {"counts": dict(numbers),
            "overall_order": [{"format": key(fmt),
                               "share": round(base[fmt], 4)}
                              for fmt in order(base)[:12]]}


def providers_of(connection, domains) -> dict:
    """{domain: provider} as DNS gave it (lead_engine/mail_dns.py)."""
    return dict(connection.execute(text(
        "SELECT domain, provider FROM domain_mail WHERE provider IS NOT NULL "
        "AND domain = ANY(CAST(:domains AS text[]))"),
        {"domains": sorted(set(domains))}).all())


def provider_orders(found, providers: dict, top=5) -> dict:
    """The formats seen most at each provider, for the report."""
    counts = defaultdict(Counter)
    for item in found:
        if item.fmt and providers.get(item.domain):
            counts[providers[item.domain]][item.fmt] += 1
    result = {}
    for provider, counted in sorted(counts.items()):
        total = sum(counted.values())
        result[provider] = {
            "evidence": total,
            "formats": [{"format": key(fmt), "share": round(n / total, 4)}
                        for fmt, n in counted.most_common(top)]}
    return result


def guard(connection) -> dict:
    """What a learn run must leave as it is: of domain_mail everything but
    the learned format, its confidence and its evidence; every other
    table."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name != "domain_mail"}
    columns = [c.name for c in Base.metadata.tables["domain_mail"].columns
               if c.name not in ("learned_format", "format_confidence",
                                 "format_evidence", "updated_at",
                                 "created_at")]
    # A row learn adds has nothing but its domain and what it learned.
    parts["domain_mail"] = (
        f"(SELECT {', '.join(columns)} FROM domain_mail WHERE "
        f"mx_checked_at IS NOT NULL OR catch_all IS NOT NULL OR "
        f"last_probe IS NOT NULL)")
    return discovery.checksum(connection, parts)


# ------------------------------------------------------------ backtest

def _tally(numbers: Counter, rank) -> None:
    numbers["addresses"] += 1
    numbers["first_guess"] += rank == 1
    numbers["within_3"] += rank is not None and rank <= 3
    numbers["within_5"] += rank is not None and rank <= 5
    numbers["not_found"] += rank is None


def _rank(item: Evidence, probabilities, domain_counts=None,
          max_guesses=MAX_GUESSES):
    found = [guess.local for guess in guesses(item.first, item.last,
                                              probabilities, domain_counts)]
    found = found[:max_guesses]
    return found.index(item.local) + 1 if item.local in found else None


def _percent(numbers: Counter) -> dict:
    n = numbers["addresses"]
    shown = dict(numbers)
    for name in ("first_guess", "within_3", "within_5", "not_found"):
        shown[f"{name}_percent"] = (round(100 * numbers[name] / n, 1)
                                    if n else None)
    return shown


def backtest(found, providers=None, websites=None,
             max_guesses=MAX_GUESSES) -> dict:
    """V11: every readable address hidden in turn; the place of the real
    address among the guesses learned from all the others.

    overall        the overall order only, as for a firm we know nothing of
                   (phase 0's test 0.3 measured this one)
    domain_known   the addresses whose domain has other evidence: with it,
                   and, to compare, without it (overall_same_addresses)
    provider       the addresses at a named provider: the order of that
                   provider alone, and the overall order on the same ones
    website        the guesses built on the firm's website domain: a miss
                   wherever the mail lives on another domain (phase 0: one
                   person in ten)
    """
    readable = [item for item in found if item.fmt]
    counts = Counter(item.fmt for item in readable)
    per_domain, per_provider = defaultdict(Counter), defaultdict(Counter)
    for item in readable:
        per_domain[item.domain][item.fmt] += 1
        provider = (providers or {}).get(item.domain)
        if provider:
            per_provider[provider][item.fmt] += 1
    tallies = defaultdict(Counter)
    by_source = defaultdict(Counter)
    by_provider = defaultdict(Counter)
    for item in readable:
        others = counts.copy()
        others[item.fmt] -= 1
        base = shares(others)
        rank = _rank(item, base, max_guesses=max_guesses)
        _tally(tallies["overall"], rank)
        _tally(by_source[item.source], rank)
        provider = (providers or {}).get(item.domain)
        if provider:
            _tally(by_provider[provider], rank)
        same = per_domain[item.domain].copy()
        same[item.fmt] -= 1
        if sum(n for n in same.values() if n > 0):
            _tally(tallies["domain_known"], _rank(
                item, domain_probabilities(same, base), same, max_guesses))
            _tally(tallies["domain_known: overall_same_addresses"], rank)
        if provider in mail_provider.BIG:
            alone = per_provider[provider].copy()
            alone[item.fmt] -= 1
            _tally(tallies["provider"], _rank(item, shares(alone),
                                              max_guesses=max_guesses))
            _tally(tallies["provider: overall_same_addresses"], rank)
        if websites is not None:
            site = websites.get(item.firma_uid)
            if site:
                _tally(tallies["website"],
                       rank if site == item.domain else None)
                tallies["website"]["mail_elsewhere"] += site != item.domain
    return {
        "evidence": len(found), "readable": len(readable),
        "max_guesses": max_guesses,
        "scenarios": {name: _percent(numbers)
                      for name, numbers in sorted(tallies.items())},
        "by_source": {name: _percent(numbers)
                      for name, numbers in sorted(by_source.items())},
        "by_provider": {name: _percent(numbers)
                        for name, numbers in sorted(by_provider.items())},
        "phase0": {"website_domain": {"first_guess_percent": 33.4,
                                      "within_3_percent": 61.8,
                                      "within_5_percent": 78.8},
                   "mail_domain": {"first_guess_percent": 36.8,
                                   "within_3_percent": 68.4,
                                   "within_5_percent": 87.3}},
    }


_WEBSITES = """
SELECT firma_uid, domain FROM company WHERE domain IS NOT NULL
  AND firma_uid = ANY(CAST(:uids AS text[]))
"""


def backtest_of(connection, max_guesses=MAX_GUESSES) -> dict:
    """The backtest on the database's evidence; reads only."""
    found, numbers = evidence(connection)
    providers = providers_of(connection, {item.domain for item in found})
    uids = sorted({item.firma_uid for item in found if item.firma_uid})
    websites = dict(connection.execute(text(_WEBSITES), {"uids": uids}).all())
    result = backtest(found, providers, websites, max_guesses)
    result["counts"] = dict(numbers)
    result["providers_known"] = len(providers)
    result["provider_orders"] = provider_orders(found, providers)
    return result
