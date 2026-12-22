"""The addresses we build for the heads of the ready firms (phase 6, V1,
V2, V4, V5 and V8, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. Every firm, head and
address is invented; no mail server and no DNS is asked - what DNS said is
written into domain_mail by hand.
"""
import pytest

from lead_engine import discovery, email_candidates
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, blocked,  # noqa: F401
                                      checks, days_ago, domain, engine, firm,
                                      head, judged, ready, sql, url_of)


def run(engine, codes=None, only=None, max_candidates=5, again=False,
        read_again=False):
    with engine.begin() as connection:
        job = email_candidates.plan(connection, codes, only,
                                    max_candidates=max_candidates,
                                    again=again)
    email_candidates.reset()
    report = discovery.run_job(
        url_of(engine), job, make_backup=lambda: {"dump": "test"},
        kind=email_candidates.KIND, again=read_again or again,
        sources=(email_candidates.SOURCE,), guard=email_candidates.guard)
    assert report["others_unchanged"], report
    assert report["status"] == "done", report
    return report["counts"]


def a_ready_firm(engine, name="Beispiel Systemhaus",
                 website="beispiel.example", postcode="30159"):
    uid = firm(engine, name, website, postcode=postcode)
    ready(engine, uid)
    if website:
        domain(engine, website)
    return uid


def guesses_of(engine, person):
    return [(row.address, row.status) for row in sql(
        engine, "SELECT address, status FROM email WHERE person_id = :p "
                "AND origin = 'generated' ORDER BY confidence DESC, id",
        p=person)]


# ----------------------------------------------------------------- who

def test_only_the_firms_ready_for_a_campaign(engine):
    yes = a_ready_firm(engine, "Ja GmbH", "ja.example")
    automation_no = firm(engine, "Automation GmbH", "auto.example")
    judged(engine, automation_no, "it", "yes")
    judged(engine, automation_no, "not_automation_provider", "no")
    unsure = firm(engine, "Unsicher GmbH", "unsicher.example")
    judged(engine, unsure, "it", "unsure")
    judged(engine, unsure, "not_automation_provider", "yes")
    unchecked = firm(engine, "Ungeprueft GmbH", "ungeprueft.example")
    judged(engine, unchecked, "it", "yes")
    with engine.begin() as connection:
        assert email_candidates.ready_firms(connection) == {yes}
        assert email_candidates.ready_firms(connection, only=["prozess"]) \
            == set()


def test_a_no_of_a_merged_firm_counts_for_its_primary(engine):
    primary = a_ready_firm(engine)
    merged = firm(engine, "Beispiel Alt", "beispiel-alt.example",
                  merged_into=primary)
    judged(engine, merged, "not_automation_provider", "no")
    with engine.begin() as connection:
        assert email_candidates.ready_firms(connection) == set()


def test_a_blocked_firm_or_domain_is_left_out(engine):
    by_company = a_ready_firm(engine, "Gesperrt GmbH", "gesperrt.example")
    by_domain = a_ready_firm(engine, "Domain GmbH", "domain-gesperrt.example")
    kept = a_ready_firm(engine)
    blocked(engine, "company", by_company)
    blocked(engine, "domain", "domain-gesperrt.example")
    with engine.begin() as connection:
        assert email_candidates.ready_firms(connection) == {kept}
    assert by_domain


def test_a_zone_takes_its_postcodes_only(engine):
    inside = a_ready_firm(engine, "Drinnen GmbH", "drinnen.example", "30159")
    a_ready_firm(engine, "Draussen GmbH", "draussen.example", "80331")
    with engine.begin() as connection:
        assert email_candidates.ready_firms(connection, {"30159"}) == {inside}


def test_without_profiles_nothing_is_built(engine):
    sql(engine, "DELETE FROM industry_profile")
    with engine.begin() as connection:
        with pytest.raises(email_candidates.CandidatesRefused):
            email_candidates.ready_firms(connection)


# --------------------------------------------------------------- where

def test_the_mail_domain_of_known_personal_addresses_comes_first(engine):
    uid = a_ready_firm(engine)
    domain(engine, "mail-beispiel.example")
    known = head(engine, uid, "Anna", "Berg")
    address(engine, "anna.berg@mail-beispiel.example", uid, known,
            origin="history", status="valid")
    person = head(engine, uid, "Bernd", "Clausen")
    counts = run(engine)
    assert counts["mail_domain_from_personal"] == 1
    assert {a.rpartition("@")[2] for a, _ in guesses_of(engine, person)} \
        == {"mail-beispiel.example"}


def test_a_published_firm_address_elsewhere_comes_before_the_website(engine):
    uid = a_ready_firm(engine)
    domain(engine, "post-beispiel.example")
    address(engine, "info@post-beispiel.example", uid)
    address(engine, "kontakt@beispiel.example", uid)
    person = head(engine, uid, "Bernd", "Clausen")
    assert run(engine)["mail_domain_from_generic"] == 1
    assert guesses_of(engine, person)[0][0] == \
        "bernd.clausen@post-beispiel.example"


def test_free_mail_and_our_unconfirmed_guesses_are_not_a_mail_domain(engine):
    uid = a_ready_firm(engine)
    one = head(engine, uid, "Anna", "Berg")
    address(engine, "anna.berg@t-online.de", uid, one, origin="history",
            status="valid")
    other = head(engine, uid, "Carla", "Dorn")
    address(engine, "carla.dorn@geraten.example", uid, other,
            origin="generated", status="invalid")
    person = head(engine, uid, "Bernd", "Clausen")
    assert run(engine)["mail_domain_from_website"] == 1
    assert guesses_of(engine, person)[0][0] == "bernd.clausen@beispiel.example"


def test_a_domain_dns_was_not_asked_about_stops_the_firm(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    person = head(engine, uid, "Bernd", "Clausen")
    assert run(engine)["firms_mx_not_looked_up"] == 1
    assert guesses_of(engine, person) == []


def test_a_domain_without_a_mail_server_gives_nothing(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    domain(engine, "beispiel.example", mx=None)
    head(engine, uid, "Bernd", "Clausen")
    assert run(engine)["firms_no_mail_server"] == 1


def test_a_blocked_mail_domain_gives_nothing(engine):
    uid = a_ready_firm(engine)
    domain(engine, "post-beispiel.example")
    address(engine, "info@post-beispiel.example", uid)
    blocked(engine, "domain", "post-beispiel.example")
    head(engine, uid, "Bernd", "Clausen")
    assert run(engine)["firms_mail_domain_blocked"] == 1


# ---------------------------------------------------------------- what

def test_a_head_gets_five_guesses_unchecked_the_likeliest_first(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    counts = run(engine)
    rows = sql(engine, "SELECT address, origin, status, confidence, method "
                       "FROM email WHERE person_id = :p ORDER BY confidence "
                       "DESC", p=person)
    assert [row.address for row in rows] == [
        "juergen.mueller@beispiel.example", "j.mueller@beispiel.example",
        "mueller@beispiel.example", "juergen@beispiel.example",
        "jm@beispiel.example"]
    assert {(row.origin, row.status) for row in rows} == \
        {("generated", "unchecked")}
    assert rows[0].method == "first.last (joined/std, joined/std), overall"
    assert counts["guesses_added"] == 5
    assert counts["persons_given_guesses"] == 1


def test_fewer_guesses_when_asked(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    run(engine, max_candidates=2)
    assert len(guesses_of(engine, person)) == 2


def test_a_guess_two_heads_could_get_is_nobodys(engine):
    uid = a_ready_firm(engine)
    one = head(engine, uid, "Thomas", "Krause")
    other = head(engine, uid, "Thomas", "Berg")
    counts = run(engine)
    for person in (one, other):
        found = [a for a, _ in guesses_of(engine, person)]
        assert "thomas@beispiel.example" not in found
        assert "t.krause@beispiel.example" in found or \
            "t.berg@beispiel.example" in found
    assert counts["guesses_shared_with_another_head"] == 2


def test_a_blocked_or_taken_address_is_not_written(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    blocked(engine, "email", "juergen.mueller@beispiel.example")
    elsewhere = firm(engine, "Andere GmbH", "andere.example")
    address(engine, "j.mueller@beispiel.example", elsewhere,
            head(engine, elsewhere, "Jana", "Müller"), origin="history",
            status="invalid")
    counts = run(engine)
    found = [a for a, _ in guesses_of(engine, person)]
    assert "juergen.mueller@beispiel.example" not in found
    assert "j.mueller@beispiel.example" not in found
    assert counts["guesses_blocked"] == 1
    assert counts["guesses_taken_by_another_row"] == 1


def test_who_gets_no_guesses(engine):
    uid = a_ready_firm(engine)
    valid = head(engine, uid, "Anna", "Berg")
    address(engine, "anna.berg@beispiel.example", uid, valid,
            origin="history", status="valid")
    waiting = head(engine, uid, "Bernd", "Clausen")
    address(engine, "b.clausen@beispiel.example", uid, waiting)
    gone = head(engine, uid, "Carla", "Dorn", left=True)
    nameless = head(engine, uid, None, "Eck")
    wrong = head(engine, uid, "Emil", "Faber")
    address(engine, "emil@beispiel.example", uid, wrong, origin="published",
            status="invalid")
    counts = run(engine)
    assert counts["persons_with_address"] == 2
    assert counts["persons_left"] == 1
    assert counts["persons_without_name"] == 1
    for person in (valid, waiting, gone, nameless):
        assert guesses_of(engine, person) == []
    found = [a for a, _ in guesses_of(engine, wrong)]
    assert "emil.faber@beispiel.example" in found
    assert "emil@beispiel.example" not in found


def test_the_same_head_in_two_merged_firms_counts_once(engine):
    primary = a_ready_firm(engine)
    merged = firm(engine, "Beispiel Alt", "beispiel-alt.example",
                  merged_into=primary)
    one = head(engine, primary, "Anna", "Berg")
    twice = head(engine, merged, "Anna", "Berg")
    counts = run(engine)
    assert counts["persons_twice_in_merged_firms"] == 1
    assert len(guesses_of(engine, one)) == 5
    assert guesses_of(engine, twice) == []


# ----------------------------------------------------------- catch-all

def test_on_a_catch_all_domain_one_guess_kept_apart(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    probed = days_ago(10)
    domain(engine, "beispiel.example", catch_all=True, probed=probed,
           provider="IONOS", mx="mx00.ionos.de")
    person = head(engine, uid, "Jürgen", "Müller")
    counts = run(engine)
    rows = addresses(engine, person)
    assert list(rows) == ["juergen.mueller@beispiel.example"]
    row = rows["juergen.mueller@beispiel.example"]
    assert (row.status, row.checked_by) == ("catch_all", "domain")
    assert abs((row.last_check - probed).total_seconds()) < 1
    [check] = checks(engine)
    assert (check.checker, check.outcome, check.provider) == \
        ("domain", "catch_all", "IONOS")
    assert counts["guesses_catch_all"] == 1
    # A second run adds nothing.
    assert run(engine, read_again=True).get("guesses_catch_all", 0) == 0


def test_a_catch_all_finding_older_than_90_days_does_not_count(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    domain(engine, "beispiel.example", catch_all=True, probed=days_ago(120))
    person = head(engine, uid, "Jürgen", "Müller")
    run(engine)
    assert {status for _, status in guesses_of(engine, person)} == \
        {"unchecked"}
    assert len(guesses_of(engine, person)) == 5


# --------------------------------------------------------------- again

def test_a_second_run_changes_nothing(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    run(engine)
    before = addresses(engine)
    counts = run(engine, read_again=True)
    assert addresses(engine) == before
    assert counts["persons_with_guesses"] == 1
    assert guesses_of(engine, person)


def test_again_ranks_with_what_was_learned_since(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    run(engine)
    assert guesses_of(engine, person)[0][0] == \
        "juergen.mueller@beispiel.example"
    # Two colleagues turn out to be f.last, checked: the domain shows it.
    for first, last in (("Anna", "Berg"), ("Bernd", "Clausen")):
        address(engine, f"{first[0]}.{last}@beispiel.example".lower(), uid,
                head(engine, uid, first, last), origin="history",
                status="valid")
    checked = sql(engine, "SELECT id FROM email WHERE address = "
                          "'jm@beispiel.example'")[0].id
    sql(engine, "UPDATE email SET status = 'invalid', last_check = now() "
                "WHERE id = :id", id=checked)
    counts = run(engine, again=True)
    rows = sql(engine, "SELECT address, status, confidence, method FROM "
                       "email WHERE person_id = :p ORDER BY confidence DESC",
               p=person)
    assert rows[0].address == "j.mueller@beispiel.example"
    assert rows[0].method.endswith(", domain")
    assert counts["guesses_ranked_again"] >= 1
    # The checked guess stays as it is, and counts towards the five.
    assert sql(engine, "SELECT status FROM email WHERE id = :id",
               id=checked)[0].status == "invalid"
    live = [row for row in rows if row.status == "unchecked"
            and row.confidence > 0]
    assert len(live) == 4


def test_the_domains_dns_has_to_be_asked_about(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    address(engine, "info@post-beispiel.example", uid)
    address(engine, "info@gmail.com", uid)
    other = firm(engine, "Andere GmbH", "andere.example")
    address(engine, "anna.berg@andere-post.example", other,
            head(engine, other, "Anna", "Berg"), origin="history",
            status="valid")
    with engine.begin() as connection:
        assert email_candidates.mx_domains(connection) == [
            "andere-post.example", "beispiel.example",
            "post-beispiel.example"]


# ------------------------------------------ after a bounce (phase 8, V9)

def _bounced(engine, value):
    sql(engine, "UPDATE email SET status = 'bounced', checked_by = "
                "'instantly', last_check = now() WHERE address = :a",
        a=value)


def live_guesses(engine, person):
    return [row.address for row in sql(
        engine, "SELECT address FROM email WHERE person_id = :p AND origin "
                "= 'generated' AND status = 'unchecked' AND confidence > 0 "
                "ORDER BY confidence DESC, id", p=person)]


def test_after_a_bounce_no_next_guess_without_proof(engine):
    uid = a_ready_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    run(engine)
    _bounced(engine, "juergen.mueller@beispiel.example")
    counts = run(engine, read_again=True)
    assert counts["persons_after_a_bounce"] == 1
    # Nothing proves a format on the domain: no guess of the head is
    # checked any more, and none is added; the bounced one stays bad.
    assert live_guesses(engine, person) == []
    assert ("juergen.mueller@beispiel.example", "bounced") in \
        guesses_of(engine, person)
    assert counts.get("guesses_added", 0) == 0
    # The domain is not blocked: another head still gets guesses.
    other = head(engine, uid, "Anna", "Berg")
    run(engine, read_again=True)
    assert live_guesses(engine, other)


@pytest.mark.parametrize("proof", ["delivered", "dropcontact"])
def test_after_a_bounce_only_a_format_proven_on_the_domain(engine, proof):
    uid = a_ready_firm(engine)
    colleague = head(engine, uid, "Anna", "Berg")
    if proof == "delivered":
        address(engine, "a.berg@beispiel.example", uid, colleague,
                origin="history", status="valid")
        sql(engine, "INSERT INTO send_event (address, campaign_id, event, "
                    "occurred_at, raw) VALUES ('a.berg@beispiel.example', "
                    "'c-1', 'sent', now() - interval '10 days', '{}')")
    else:
        address(engine, "a.berg@beispiel.example", uid, colleague,
                origin="dropcontact", status="valid",
                checked_by="dropcontact")
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "juergen@beispiel.example", uid, person,
            origin="published", status="bounced", checked_by="instantly")
    counts = run(engine)
    assert live_guesses(engine, person) == ["j.mueller@beispiel.example"]
    assert counts["guesses_not_proven_after_a_bounce"] >= 1


def test_a_format_only_verified_is_no_proof_after_a_bounce(engine):
    uid = a_ready_firm(engine)
    colleague = head(engine, uid, "Anna", "Berg")
    # Our own guess, confirmed by a mail server only: not proof enough.
    address(engine, "a.berg@beispiel.example", uid, colleague,
            origin="generated", status="valid", checked_by="reacher")
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "juergen@beispiel.example", uid, person,
            origin="published", status="bounced", checked_by="instantly")
    run(engine)
    assert live_guesses(engine, person) == []
