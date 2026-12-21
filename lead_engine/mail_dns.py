"""Who receives the mail of a domain: its mail server (MX), asked of DNS
(phase 6, step 2, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A). The only outside call of the engine's free half: DNS
is asked for the MX records of a domain. No mail server is asked, and no
mail is sent.

What a lookup writes into domain_mail, per domain:

    mx_host        the mail server mail goes to first (lowest preference);
                   empty when the domain has none
    provider       lead_engine/mail_provider.provider_of(mx_host), "no MX"
                   when there is none
    mx_checked_at  when DNS answered

Nothing else of the row is touched: catch_all, last_probe and the learned
format belong to other steps.

- A domain DNS does not answer for (a timeout, a broken name server) is
  left as it was and counted; it is asked again next time.
- "This domain does not exist" (NXDOMAIN) and "no MX records" are answers:
  the domain has no mail server. So is the null MX of RFC 7505 (one record,
  ".": "this domain takes no mail").
- A domain without MX that has an address record may still take mail (the
  "implicit MX" of RFC 5321). [rekomandim] It counts as no mail server here:
  such servers are rare among firms and often refuse checks; the report
  shows how many there are.
- An answer stands for MX_DAYS; an older one is asked again.

As a job (KIND "email_mx"), STEP domains a step, so a run that is cut off
goes on where it stopped; asking DNS again is harmless.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
from itertools import batched
import json
from typing import Callable, Optional

from sqlalchemy import text

from lead_engine import discovery, jobs, mail_provider
from lead_engine.models import Base

SOURCE = KIND = "email_mx"
STEP = 200
THREADS = 8
MX_DAYS = 30                 # [supozim] mail servers change seldom
TIMEOUT_SECONDS = 5.0


def mx_records(domain: str, *, timeout=TIMEOUT_SECONDS):
    """[(preference, host)] sorted; [] when the domain has no mail server;
    None when DNS did not answer. Asks DNS - never a mail server."""
    import dns.exception
    import dns.resolver

    resolver = dns.resolver.Resolver()
    try:
        answer = resolver.resolve(domain, "MX", lifetime=timeout)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.resolver.NoNameservers, dns.exception.Timeout,
            dns.resolver.YXDOMAIN, dns.resolver.LifetimeTimeout):
        return None
    except dns.exception.DNSException:
        return None
    return sorted((int(record.preference),
                   str(record.exchange).rstrip(".").casefold())
                  for record in answer)


def best_host(records) -> Optional[str]:
    """The host mail goes to first; None for no records or the null MX."""
    hosts = [host for _, host in sorted(records or [])]
    if not hosts or hosts == [""] or hosts == ["."]:
        return None
    return next((host for host in hosts if host and host != "."), None)


_STORE = """
INSERT INTO domain_mail AS d (domain, mx_host, provider, mx_checked_at)
VALUES (:domain, :host, :provider, clock_timestamp())
ON CONFLICT (domain) DO UPDATE SET
    mx_host = EXCLUDED.mx_host, provider = EXCLUDED.provider,
    mx_checked_at = EXCLUDED.mx_checked_at, updated_at = now()
"""

_DUE = f"""
SELECT x.domain FROM unnest(CAST(:domains AS text[])) AS x(domain)
LEFT JOIN domain_mail d ON d.domain = x.domain
WHERE d.mx_checked_at IS NULL
   OR d.mx_checked_at < now() - interval '{MX_DAYS} days'
ORDER BY x.domain
"""


def due(connection, domains) -> list[str]:
    """Of these domains, the ones DNS has to be asked about: never asked,
    or longer ago than MX_DAYS."""
    wanted = sorted({d for d in domains if d})
    if not wanted:
        return []
    return list(connection.scalars(text(_DUE), {"domains": wanted}))


def store(connection, domain: str, records) -> str:
    """Write DNS's answer for one domain; returns its provider."""
    host = best_host(records)
    provider = mail_provider.provider_of(host)
    connection.execute(text(_STORE), {"domain": domain, "host": host,
                                      "provider": provider})
    return provider


def look_up(connection, domains, lookup: Callable = mx_records,
            threads=THREADS) -> Counter:
    """Ask DNS about these domains (a few at a time) and store what it
    answers. Returns the numbers."""
    domains = list(domains)
    numbers = Counter(domains=len(domains))
    with ThreadPoolExecutor(max_workers=threads) as pool:
        answers = list(pool.map(lookup, domains))
    for domain, records in zip(domains, answers):
        if records is None:
            numbers["dns_failed"] += 1
            continue
        provider = store(connection, domain, records)
        numbers["with_mx" if best_host(records) else "without_mx"] += 1
        numbers[f"provider: {provider}"] += 1
    return numbers


# ------------------------------------------------------------- the job

_lookup = {"function": mx_records}


def use(lookup: Callable) -> None:
    """The function the steps ask DNS with: mx_records, or an invented one
    in the tests."""
    _lookup["function"] = lookup


def plan(connection, domains, scope="all") -> discovery.Job:
    """A job of the domains whose mail server is not known, or not lately."""
    asked = sorted({d for d in domains if d})
    free = {d for d in asked if mail_provider.is_free_mail(d)}
    wanted = due(connection, [d for d in asked if d not in free])
    steps = [(f"domains-{number:05d}", {"domains": list(part)})
             for number, part in enumerate(batched(wanted, STEP), 1)]
    digest = hashlib.sha1(json.dumps(wanted).encode()).hexdigest()[:12]
    params = {"scope": scope, "domains": len(asked),
              "free_mail_left_out": len(free), "to_ask": len(wanted),
              "known_lately": len(asked) - len(free) - len(wanted)}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params)


@jobs.handler(KIND)
def mx_step(session, item) -> dict:
    return dict(look_up(session.connection(), item.payload["domains"],
                        _lookup["function"]))


def guard(connection) -> dict:
    """What an MX run must leave as it is: of domain_mail everything but
    the mail server, its provider and the day of the lookup (rows it adds
    are its own); every other table but its steps and its own runs."""
    own = ("domain_mail", "job_item", "discovery_run")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    columns = [c.name for c in Base.metadata.tables["domain_mail"].columns
               if c.name not in ("mx_host", "provider", "mx_checked_at",
                                 "updated_at")]
    # A row the run adds has nothing but the domain and the run's columns:
    # only rows with more than that were there before.
    parts["domain_mail"] = (
        f"(SELECT {', '.join(columns)} FROM domain_mail WHERE "
        f"catch_all IS NOT NULL OR learned_format IS NOT NULL OR "
        f"last_probe IS NOT NULL OR format_evidence <> '{{}}'::jsonb)")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)
