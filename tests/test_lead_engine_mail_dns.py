"""Who receives the mail of a domain (phase 6, step 2, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. DNS is never asked here:
the lookup is a fake, and the one test of mx_records() replaces dnspython's
resolver.
"""
import dns.exception
import dns.resolver
import pytest

from lead_engine import discovery, mail_dns
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (days_ago, domain, engine,  # noqa: F401
                                      sql, url_of)

ANSWERS = {
    "systemhaus-nord.example": [(20, "mx2.mail.example"),
                                (10, "systemhausnord-example.mail.protection"
                                     ".outlook.com")],
    "it-sued.example": [(10, "mx00.ionos.de"), (10, "mx01.ionos.de")],
    "ohne-post.example": [],
    "null-mx.example": [(0, ".")],
    "kaputt.example": None,
}


def fake(domain_name):
    return ANSWERS[domain_name]


def rows(engine):
    return {row.domain: row for row in sql(
        engine, "SELECT * FROM domain_mail ORDER BY domain")}


def run(engine, domains, again=False):
    with engine.begin() as connection:
        job = mail_dns.plan(connection, domains)
    mail_dns.use(fake)
    try:
        report = discovery.run_job(
            url_of(engine), job, make_backup=lambda: {"dump": "test"},
            kind=mail_dns.KIND, again=again, sources=(mail_dns.SOURCE,),
            guard=mail_dns.guard)
    finally:
        mail_dns.use(mail_dns.mx_records)
    assert report["others_unchanged"], report
    return report


# ----------------------------------------------------------- the answer

def test_the_first_mail_server_is_the_lowest_preference():
    assert mail_dns.best_host([(20, "b.example"), (10, "a.example")]) == \
        "a.example"


@pytest.mark.parametrize("records", [None, [], [(0, ".")], [(0, "")]])
def test_no_records_and_the_null_mx_are_no_mail_server(records):
    assert mail_dns.best_host(records) is None


class FakeRecord:
    def __init__(self, preference, exchange):
        self.preference, self.exchange = preference, exchange


@pytest.mark.parametrize("raised, expected", [
    (dns.resolver.NXDOMAIN(), []),
    (dns.resolver.NoAnswer(), []),
    (dns.exception.Timeout(), None),
    (dns.resolver.NoNameservers(), None),
    (dns.exception.DNSException(), None),
])
def test_what_dns_says_and_what_it_does_not(monkeypatch, raised, expected):
    def resolve(self, name, kind, lifetime):
        raise raised
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", resolve)
    assert mail_dns.mx_records("x.example") == expected


def test_the_records_come_sorted_and_without_the_final_dot(monkeypatch):
    def resolve(self, name, kind, lifetime):
        assert (name, kind) == ("x.example", "MX")
        return [FakeRecord(20, "MX2.Example."), FakeRecord(10, "mx1.example.")]
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", resolve)
    assert mail_dns.mx_records("x.example") == [(10, "mx1.example"),
                                                (20, "mx2.example")]


# ----------------------------------------------------------- the store

def test_a_lookup_writes_the_server_the_provider_and_the_day(engine):
    run(engine, ["systemhaus-nord.example", "it-sued.example",
                 "ohne-post.example", "null-mx.example"])
    found = rows(engine)
    assert found["systemhaus-nord.example"].mx_host == \
        "systemhausnord-example.mail.protection.outlook.com"
    assert found["systemhaus-nord.example"].provider == "Microsoft 365"
    assert found["it-sued.example"].provider == "IONOS"
    for name in ("ohne-post.example", "null-mx.example"):
        assert found[name].mx_host is None
        assert found[name].provider == "no MX"
        assert found[name].mx_checked_at is not None


def test_a_domain_dns_did_not_answer_for_is_left_as_it_was(engine):
    report = run(engine, ["kaputt.example", "it-sued.example"])
    assert "kaputt.example" not in rows(engine)
    assert report["counts"]["dns_failed"] == 1
    assert report["counts"]["with_mx"] == 1


def test_the_rest_of_a_row_is_not_touched(engine):
    sql(engine, "INSERT INTO domain_mail (domain, catch_all, last_probe, "
                "learned_format, format_confidence) VALUES "
                "('it-sued.example', true, now(), 'first.last joined/std "
                "joined/std', 0.8)")
    run(engine, ["it-sued.example"])
    row = rows(engine)["it-sued.example"]
    assert (row.catch_all, row.learned_format, row.format_confidence) == \
        (True, "first.last joined/std joined/std", 0.8)
    assert row.provider == "IONOS"


# ------------------------------------------------------------ the plan

def test_free_mail_is_never_asked_about(engine):
    with engine.begin() as connection:
        job = mail_dns.plan(connection, ["gmail.com", "t-online.de",
                                         "it-sued.example"])
    assert [payload["domains"] for _, payload in job.steps] == \
        [["it-sued.example"]]
    assert job.params["free_mail_left_out"] == 2


def test_an_answer_stands_for_thirty_days(engine):
    domain(engine, "it-sued.example", asked=days_ago(3))
    domain(engine, "systemhaus-nord.example", asked=days_ago(45))
    with engine.begin() as connection:
        job = mail_dns.plan(connection, ["it-sued.example",
                                         "systemhaus-nord.example",
                                         "ohne-post.example"])
    assert [payload["domains"] for _, payload in job.steps] == \
        [["ohne-post.example", "systemhaus-nord.example"]]
    assert job.params["known_lately"] == 1


def test_a_second_run_asks_nothing(engine):
    run(engine, ["it-sued.example", "ohne-post.example"])
    with engine.begin() as connection:
        job = mail_dns.plan(connection, ["it-sued.example",
                                         "ohne-post.example"])
    assert job.steps == []
