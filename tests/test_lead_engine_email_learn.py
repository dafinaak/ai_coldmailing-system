"""What the known addresses teach about the formats of their domains
(phase 6, V3, V4 and V11, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. Every name, domain and
address is invented; nothing is asked of anybody.
"""
from collections import Counter

import pytest

from lead_engine import email_learn
from lead_engine.email_learn import PHASE0
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, days_ago, domain,  # noqa: F401
                                      engine, firm, head, sent, sql)

FIRST_LAST = ("first.last", "joined/std", "joined/std")
F_LAST = ("f.last", "joined/std", "joined/std")
SHORT = ("first.last", "joined/short", "joined/short")


def locals_of(found):
    return [guess.local for guess in found]


# ------------------------------------------------------------ the names

@pytest.mark.parametrize("name, clean", [
    ("Hans P.", "Hans"), ("Hans P", "Hans"), ("Anna-Lena", "Anna-Lena"),
    ("Karl-Heinz M. Otto", "Karl-Heinz Otto"), ("", "")])
def test_middle_initials_are_dropped(name, clean):
    assert email_learn.clean_name(name) == clean


def test_umlauts_are_written_long_unless_the_domain_shows_otherwise():
    plain = locals_of(email_learn.guesses("Jürgen", "Müller", PHASE0))
    assert plain[0] == "juergen.mueller"
    assert not any("jurgen" in local or "muller" in local for local in plain)
    shown = Counter({SHORT: 2})
    probabilities = email_learn.domain_probabilities(shown, PHASE0)
    found = email_learn.guesses("Jürgen", "Müller", probabilities, shown)
    assert found[0].local == "jurgen.muller"
    assert found[0].from_domain


def test_titles_sharp_s_hyphens_and_von():
    assert email_learn.guesses("Dr. Hans-Peter", "Groß",
                               PHASE0)[0].local == "hanspeter.gross"
    assert email_learn.guesses("Karl", "von Berg",
                               PHASE0)[0].local == "karl.vonberg"
    assert email_learn.guesses("Hans P.", "Möller",
                               PHASE0)[0].local == "hans.moeller"


def test_a_guess_that_reads_like_a_firms_mailbox_is_left_out():
    found = locals_of(email_learn.guesses("Ingo", "Tamm", PHASE0))
    assert "it" not in found
    assert "ingo.tamm" in found
    assert "hr" not in locals_of(email_learn.guesses("Hanna", "Roth", PHASE0))


def test_no_guess_without_both_names():
    assert email_learn.guesses("", "Müller", PHASE0) == []
    assert email_learn.guesses("Jürgen", None, PHASE0) == []


def test_formats_that_write_the_same_local_part_add_up():
    # A one-word name: "first/std" and "joined/std" write the same.
    probabilities = {("first", "joined/std", "joined/std"): 0.2,
                     ("first", "first/std", "joined/std"): 0.1,
                     FIRST_LAST: 0.25}
    found = email_learn.guesses("Anna", "Berg", probabilities)
    assert [(g.local, g.probability) for g in found] == \
        [("anna", 0.3), ("anna.berg", 0.25)]


def test_every_local_holds_the_unlikely_ones_too():
    every = email_learn.every_local("Thomas", "Krause", PHASE0)
    assert {"thomas.krause", "thomas", "t.krause", "tk"} <= every


def test_the_method_says_the_format_and_where_it_was_learned():
    guess = email_learn.Guess("j.mueller", 0.4, F_LAST, True)
    assert email_learn.method(guess) == \
        "f.last (joined/std, joined/std), domain"


# ------------------------------------------------------------ the orders

def test_without_evidence_the_order_is_phase_0s():
    assert email_learn.shares(Counter()) == pytest.approx(PHASE0)
    assert email_learn.order(PHASE0)[0] == FIRST_LAST


def test_much_evidence_outweighs_phase_0():
    found = email_learn.shares(Counter({F_LAST: 40}))
    assert email_learn.order(found)[0] == F_LAST
    assert sum(found.values()) == pytest.approx(1.0)


def test_a_domains_own_examples_come_first():
    probabilities = email_learn.domain_probabilities(Counter({F_LAST: 1}),
                                                     PHASE0)
    assert email_learn.order(probabilities)[0] == F_LAST
    assert sum(probabilities.values()) == pytest.approx(1.0)
    assert email_learn.domain_probabilities(Counter(), PHASE0) == PHASE0


# ------------------------------------------------------------ evidence

def people(engine):
    """One firm with every kind of address; returns {name: email id}."""
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ids = {}

    def person(first, last, value, **more):
        person_id = head(engine, uid, first, last)
        ids[value] = address(engine, value, uid, person_id, **more)
    person("Anna", "Berg", "anna.berg@beispiel.example", origin="history",
           status="valid")
    person("Bernd", "Clausen", "b.clausen@beispiel.example",
           origin="dropcontact", status="valid", checked_by="dropcontact")
    person("Carla", "Dorn", "carla.dorn@beispiel.example",
           origin="generated", status="valid", checked_by="reacher")
    person("Dieter", "Eck", "d.eck@beispiel.example")
    person("Emil", "Faber", "emil.faber@beispiel.example",
           origin="dropcontact")
    person("Frida", "Gans", "frida.gans@beispiel.example",
           origin="generated")
    person("Gerd", "Hahn", "gerd.hahn@beispiel.example", origin="history",
           status="invalid")
    person("Hanna", "Iske", "hanna.iske@beispiel.example", origin="history",
           status="catch_all")
    person("Ida", "Jahn", "ida.jahn@beispiel.example", origin="history",
           status="valid")
    sent(engine, "ida.jahn@beispiel.example", event="sent")
    sent(engine, "ida.jahn@beispiel.example", event="bounced")
    person("Jens", "Kahl", "jens.kahl@beispiel.example", origin="history",
           status="unknown")
    sent(engine, "jens.kahl@beispiel.example", at=days_ago(20))
    person("Karl", "Lang", "karl.lang@beispiel.example", origin="history",
           status="unknown")
    sent(engine, "karl.lang@beispiel.example", at=days_ago(3))
    person("Lena", "Mai", "lena.mai@gmail.com", origin="history",
           status="valid")
    person("", "Noll", "noll@beispiel.example", origin="history",
           status="valid")
    person("Otto", "Pohl", "chef@beispiel.example", origin="history",
           status="valid")
    address(engine, "info@beispiel.example", uid, origin="published")
    return ids


def test_what_counts_as_evidence_and_from_where(engine):
    people(engine)
    with engine.begin() as connection:
        found, numbers = email_learn.evidence(connection)
    sources = {item.address: item.source for item in found}
    assert sources == {
        "anna.berg@beispiel.example": "history",
        "b.clausen@beispiel.example": "dropcontact",
        "carla.dorn@beispiel.example": "verified",
        "d.eck@beispiel.example": "published",
        "jens.kahl@beispiel.example": "delivered",
        "chef@beispiel.example": "history",
    }
    # Not confirmed: the unchecked Dropcontact address, our unchecked guess,
    # the bounced one, the one sent three days ago and still unknown.
    assert numbers["not_confirmed"] == 4
    assert numbers["free_mail"] == 1
    assert numbers["without_name"] == 1
    assert numbers["unreadable"] == 1
    assert {item.address: item.fmt for item in found}[
        "chef@beispiel.example"] is None


def test_the_evidence_of_some_domains_only(engine):
    people(engine)
    uid = firm(engine, "Andere GmbH", "andere.example")
    address(engine, "xaver.yilmaz@andere.example", uid,
            head(engine, uid, "Xaver", "Yilmaz"), origin="history",
            status="valid")
    with engine.begin() as connection:
        found, _ = email_learn.evidence(connection, {"andere.example"})
    assert [item.address for item in found] == ["xaver.yilmaz@andere.example"]


def test_a_one_letter_name_is_an_initial_not_a_name(engine):
    uid = firm(engine, "Andere GmbH", "andere.example")
    address(engine, "x.yilmaz@andere.example", uid,
            head(engine, uid, "X.", "Yilmaz"), origin="history",
            status="valid")
    with engine.begin() as connection:
        found, numbers = email_learn.evidence(connection)
    assert found == [] and numbers["without_name"] == 1


# --------------------------------------------------------------- learn

def learn(engine):
    with engine.begin() as connection:
        before = email_learn.guard(connection)
        result = email_learn.learn(connection)
        assert email_learn.guard(connection) == before
    return result


def learned_rows(engine):
    return {row.domain: row for row in sql(
        engine, "SELECT domain, learned_format, format_confidence, "
                "format_evidence FROM domain_mail")}


def test_learn_writes_the_format_its_likelihood_and_its_evidence(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    for first, last in (("Anna", "Berg"), ("Bernd", "Clausen")):
        address(engine, f"{first[0].lower()}.{last.lower()}@beispiel.example",
                uid, head(engine, uid, first, last), origin="history",
                status="valid")
    domain(engine, "beispiel.example", catch_all=False, probed=days_ago(5))
    result = learn(engine)
    row = learned_rows(engine)["beispiel.example"]
    assert row.learned_format == "f.last joined/std joined/std"
    assert 0.5 < row.format_confidence <= 1
    assert row.format_evidence["counts"] == {"f.last joined/std joined/std": 2}
    assert {e["address"] for e in row.format_evidence["examples"]} == \
        {"a.berg@beispiel.example", "b.clausen@beispiel.example"}
    assert {e["source"] for e in row.format_evidence["examples"]} == \
        {"history"}
    assert result["counts"]["domains_learned"] == 1
    # A second time changes nothing.
    assert learn(engine)["counts"]["domains_changed"] == 0


def test_a_domain_whose_evidence_is_gone_forgets_what_it_learned(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    mail = address(engine, "anna.berg@beispiel.example", uid,
                   head(engine, uid, "Anna", "Berg"), origin="history",
                   status="valid")
    learn(engine)
    assert learned_rows(engine)["beispiel.example"].learned_format
    sql(engine, "UPDATE email SET status = 'bounced' WHERE id = :id", id=mail)
    result = learn(engine)
    row = learned_rows(engine)["beispiel.example"]
    assert (row.learned_format, row.format_confidence,
            row.format_evidence) == (None, None, {})
    assert result["counts"]["domains_forgotten"] == 1


# ------------------------------------------------------------ backtest

def evidence_item(local, domain_name, first, last, uid="f-000000000001",
                  source="history"):
    from lead_engine import email_format
    return email_learn.Evidence(0, f"{local}@{domain_name}", local,
                                domain_name, first, last, source, None,
                                email_format.detect(first, last, local), uid)


def test_the_backtest_hides_each_address_in_turn():
    found = [evidence_item("anna.berg", "a.example", "Anna", "Berg"),
             evidence_item("bernd.clausen", "b.example", "Bernd", "Clausen"),
             evidence_item("c.dorn", "c.example", "Carla", "Dorn"),
             evidence_item("d.eck", "c.example", "Dieter", "Eck"),
             evidence_item("e.faber", "c.example", "Emil", "Faber")]
    result = email_learn.backtest(found)
    overall = result["scenarios"]["overall"]
    assert overall["addresses"] == 5
    # The two first.last ones come first overall; the f.last ones second.
    assert overall["first_guess"] == 2
    assert overall["within_3"] == 5
    known = result["scenarios"]["domain_known"]
    # At c.example the two others show f.last: it comes first.
    assert known["addresses"] == 3 and known["first_guess"] == 3
    assert result["scenarios"]["domain_known: overall_same_addresses"][
        "first_guess"] == 0


FIRSTS = ["Anna", "Bernd", "Carla", "Dieter", "Emil", "Frida", "Gerd",
          "Hanna", "Ida", "Jens", "Karl", "Lena", "Moritz", "Nina", "Olaf",
          "Paula", "Quirin", "Rita", "Sven", "Tina", "Udo"]
LASTS = ["Berg", "Clausen", "Dorn", "Eck", "Faber", "Gans", "Hahn", "Iske",
         "Jahn", "Kahl", "Lang", "Mai", "Noll", "Pohl", "Quast", "Rau",
         "Sahm", "Thiel", "Uhl", "Vogt", "Wulf"]


def test_the_backtest_by_provider_and_by_website():
    """15 first.last at small servers, 6 f.last at Microsoft 365: overall
    first.last comes first, at Microsoft 365 its own f.last."""
    found = []
    for n, (first, last) in enumerate(zip(FIRSTS, LASTS)):
        uid = f"f-{n:012x}"
        if n < 15:
            found.append(evidence_item(f"{first}.{last}".lower(),
                                       f"o{n}.example", first, last, uid))
        else:
            found.append(evidence_item(f"{first[0]}.{last}".lower(),
                                       f"m{n}.example", first, last, uid))
    providers = {f"m{n}.example": "Microsoft 365" for n in range(15, 21)}
    websites = {"f-000000000000": "o0.example",
                "f-000000000001": "elsewhere.example"}
    result = email_learn.backtest(found, providers, websites)
    provider = result["scenarios"]["provider"]
    assert provider["addresses"] == 6 and provider["first_guess"] == 6
    assert result["scenarios"]["provider: overall_same_addresses"][
        "first_guess"] == 0
    website = result["scenarios"]["website"]
    assert website["addresses"] == 2 and website["mail_elsewhere"] == 1
    assert (website["first_guess"], website["not_found"]) == (1, 1)
    assert result["by_provider"]["Microsoft 365"]["addresses"] == 6


def test_the_backtest_of_the_database_reads_only(engine):
    people(engine)
    with engine.begin() as connection:
        before = email_learn.guard(connection)
        result = email_learn.backtest_of(connection)
        assert email_learn.guard(connection) == before
    assert result["readable"] == 5
    assert result["counts"]["source: history"] == 2
