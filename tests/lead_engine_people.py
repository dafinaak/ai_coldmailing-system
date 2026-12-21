"""Invented firms, heads and addresses for the tests of phase 6
(21.12.2026).

Every name, domain and address here is made up. The domains end in
".example" (RFC 2606): no such domain can exist, so nothing built from them
can reach anybody.

Use, in a test module:

    from tests.lead_engine_db import (  # noqa: F401
        empty_the_tables, migrated_database)
    from tests.lead_engine_people import (engine, sql, firm, ready, head,
                                          address, domain, blocked)
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import profiles
from tests.lead_engine_db import empty_the_tables

NOW = datetime.now(timezone.utc)


def days_ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def uid_of(name: str) -> str:
    return "f-" + hashlib.sha1(name.encode()).hexdigest()[:12]


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


def url_of(engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def one(engine, query, **values):
    with engine.begin() as connection:
        return connection.execute(sa.text(query), values).scalar()


def firm(engine, name, domain=None, postcode="30159", merged_into=None):
    """A firm; returns its firma_uid."""
    uid = uid_of(name)
    sql(engine, "INSERT INTO company (firma_uid, kennung, domain, "
                "trading_name, postcode, merged_into) VALUES (:uid, "
                ":kennung, :domain, :name, :postcode, :merged)",
        uid=uid, kennung=domain or uid, domain=domain, name=name,
        postcode=postcode, merged=merged_into)
    return uid


def judged(engine, uid, profile, result):
    with engine.begin() as connection:
        version = profiles.current(connection)[profile].version
        connection.execute(sa.text(
            "INSERT INTO profile_result (firma_uid, profile, profile_version, "
            "result, method) VALUES (:uid, :profile, :version, :result, "
            "'history')"), {"uid": uid, "profile": profile,
                            "version": version, "result": result})


def ready(engine, uid, industry="it"):
    """Ready for a campaign (V1): "yes" for the industry, and "yes" for the
    automation check ("not an automation provider")."""
    judged(engine, uid, industry, "yes")
    judged(engine, uid, profiles.AUTOMATION, "yes")


def head(engine, uid, first, last, left=False, role="Geschäftsführer",
         group="managing_director"):
    """A head of a firm; returns its person id."""
    full = " ".join(part for part in (first, last) if part)
    return one(engine, "INSERT INTO person (firma_uid, full_name, name_key, "
                       "first_name, last_name, role, role_group, left_flag) "
                       "VALUES (:uid, :full, :key, :first, :last, :role, "
                       ":group, :left) RETURNING id",
               uid=uid, full=full or "-", key=(full or "-").lower(),
               first=first, last=last, role=role, group=group, left=left)


def address(engine, value, uid, person=None, origin="published",
            status="unchecked", when=None, confidence=None, method=None,
            checked_by=None):
    """An address; personal with a person, generic without; returns its
    id."""
    if status != "unchecked" and when is None:
        when = days_ago(10)
    return one(engine, "INSERT INTO email (address, person_id, firma_uid, "
                       "kind, origin, method, confidence, status, checked_by, "
                       "last_check) VALUES (:address, :person, :uid, :kind, "
                       ":origin, :method, :confidence, :status, :by, :when) "
                       "RETURNING id",
               address=value, person=person, uid=uid,
               kind="personal" if person else "generic", origin=origin,
               method=method, confidence=confidence, status=status,
               by=checked_by, when=when)


def domain(engine, name, mx="mx.mail.example", provider="other",
           catch_all=None, probed=None, asked=None):
    """What DNS (and a check) said about a domain."""
    sql(engine, "INSERT INTO domain_mail (domain, mx_host, provider, "
                "mx_checked_at, catch_all, last_probe) VALUES (:domain, :mx, "
                ":provider, :asked, :catch_all, :probed)",
        domain=name, mx=mx, provider=provider if mx else "no MX",
        asked=asked or days_ago(1), catch_all=catch_all, probed=probed)


def blocked(engine, kind, value):
    sql(engine, "INSERT INTO suppression_list (kind, value, reason, source) "
                "VALUES (:kind, :value, 'test', 'manual')",
        kind=kind, value=value)


def sent(engine, value, campaign="c-1", event="sent", at=None):
    sql(engine, "INSERT INTO send_event (address, campaign_id, event, "
                "occurred_at, raw) VALUES (:address, :campaign, :event, :at, "
                "CAST(:raw AS jsonb))",
        address=value, campaign=campaign, event=event, at=at or days_ago(30),
        raw=json.dumps({}))


def addresses(engine, person=None):
    query = ("SELECT address, origin, status, confidence, method, checked_by, "
             "last_check FROM email")
    if person is not None:
        query += " WHERE person_id = :person"
    return {row.address: row for row in sql(engine, query + " ORDER BY id",
                                             person=person)}


def checks(engine):
    return sql(engine, "SELECT e.address, c.checker, c.outcome, c.temporary, "
                       "c.retry_at, c.checked_at, c.run_key, c.provider, "
                       "c.mail_domain, c.raw FROM email_check c JOIN email e "
                       "ON e.id = c.email_id ORDER BY c.id")
