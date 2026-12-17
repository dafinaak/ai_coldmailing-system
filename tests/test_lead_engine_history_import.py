"""Phase 2: the old chain's data planned for the Lead Engine database.

Everything here runs without a database: the old chain is made up in
memory, shaped like the tables of the old Postgres (kern, stamm, betrieb,
historie), and the Dropcontact register is filled by hand. The cases are
the ones the real data showed on 16.12.2026 (docs/lead-engine-faza2-plan-
2026-12-16.md and the import report).
"""
from datetime import date, datetime, timezone
import json

import pytest

from lead_engine import history_import as hi
from tests.lead_engine_old_chain import (A, B, BERLIN, blocked, firm,
                                         old_chain, person, register, source,
                                         stamm)


# ------------------------------------------------------------- the firms

def test_every_firm_keeps_its_firma_uid_and_its_kennung():
    old = old_chain([firm(A, "alt.de"),
                     firm(B, "eq24pay.de ", domain="eq24pay.de ")])

    plan = hi.plan(old, register())

    # The space stays part of the kennung (AGENTS.md, 08.09.2026); only
    # the domain is cleaned.
    assert {c["firma_uid"]: c["kennung"] for c in plan.companies} == {
        A: "alt.de", B: "eq24pay.de "}
    assert {c["firma_uid"]: c["domain"] for c in plan.companies} == {
        A: "alt.de", B: "eq24pay.de"}


def test_company_values_are_written_the_way_the_database_wants_them():
    old = old_chain([firm(A, "teslalogger.de:8808",
                          domain="teslalogger.de:8808", name=" Tesla Logger ",
                          telefon="", strasse="", website="")])

    plan = hi.plan(old, register())

    (company,) = plan.companies
    assert company["domain"] == "teslalogger.de"
    assert company["trading_name"] == "Tesla Logger"
    assert company["country"] == "DE"
    assert company["postcode"] == "30159"
    assert company["city"] == "Hannover"
    assert company["phone"] is None
    assert company["street"] is None
    assert company["website"] is None
    assert plan.report["companies"]["domain_cleaned"] == 1


def test_a_broken_domain_becomes_empty_and_is_counted():
    plan = hi.plan(old_chain([firm(A, "htps:", domain="htps:")]), register())

    assert plan.companies[0]["domain"] is None
    assert plan.report["companies"]["domain_dropped"] == 1


def test_first_and_last_seen_come_from_stamm_and_the_sources():
    old = old_chain(
        [firm(A, "alt.de")],
        sources=[
            source(1, A, "maps", "sammlung:zona30-hannover-2026-08-20",
                   {"domain": "alt.de"}, collected="2026-08-20T09:00:00"),
            source(2, A, "overpass", "sammlung:zona30-overpass-2026-10-02",
                   {"domain": "alt.de"}, collected="2026-10-02T18:30:00")],
        stamm_rows=[stamm(A, "alt.de", "2026-09-08T10:00:00")])

    (company,) = hi.plan(old, register()).companies

    assert company["first_seen"] == datetime(2026, 8, 20, 9, 0, tzinfo=BERLIN)
    assert company["last_seen"] == datetime(2026, 10, 2, 18, 30,
                                            tzinfo=BERLIN)


def test_a_firm_without_sources_was_last_seen_at_the_build():
    (company,) = hi.plan(old_chain([firm(A, "alt.de")]), register()).companies

    assert company["first_seen"] == datetime(2026, 9, 8, 10, 0, tzinfo=BERLIN)
    assert company["last_seen"] == datetime(2026, 11, 27, 11, 20, 58,
                                            tzinfo=BERLIN)


def test_firms_merged_by_hand_are_refused_until_the_import_knows_them():
    old = old_chain([firm(A, "alt.de")], aliases=[
        {"kennung": "alt gmbh", "ziel": "alt.de", "notiz": "",
         "gesetzt_am": "2026-10-01T10:00:00"}])

    with pytest.raises(hi.ImportRefused, match="alias"):
        hi.plan(old, register())


def test_a_firm_that_stamm_does_not_know_is_refused():
    old = old_chain([firm(A, "alt.de"), firm(B, "neu.de")],
                    stamm_rows=[stamm(A, "alt.de")])

    with pytest.raises(hi.ImportRefused, match="stamm"):
        hi.plan(old, register())


def test_two_firms_with_one_domain_are_refused_not_merged():
    old = old_chain([firm(A, "alt.de"),
                     firm(B, "www.alt.de", domain="www.alt.de")])

    with pytest.raises(hi.ImportRefused, match="alt.de"):
        hi.plan(old, register())


# ----------------------------------------------------------- the sources

def test_every_source_row_becomes_one_record_with_a_key_that_does_not_move():
    folder = "sammlung:zona30-hannover-2026-08-20"
    felder = {"domain": "alt.de", "name": "Alt GmbH", "plz": " 30159 ",
              "website": "https://alt.de"}
    old = old_chain([firm(A, "alt.de")], sources=[
        source(17, A, "maps", folder, felder,
               collected="2026-08-20T09:00:00")])

    plan = hi.plan(old, register())

    (record,) = [s for s in plan.sources if s["source"] == "maps"]
    assert record["source_id"] == f"{folder}|alt.de"
    assert record["firma_uid"] == A
    assert record["postcode"] == "30159"
    assert record["domain"] == "alt.de"
    assert record["url"] == "https://alt.de"
    assert record["fetched_at"] == datetime(2026, 8, 20, 9, 0, tzinfo=BERLIN)
    assert record["raw"] == {"herkunft": folder,
                             "collected_at": "2026-08-20T09:00:00",
                             "felder": felder}
    # The row number in the old database moves with every build; the key
    # does not.
    moved = old_chain([firm(A, "alt.de")], sources=[
        source(99999, A, "maps", folder, felder,
               collected="2026-08-20T09:00:00")])
    assert [s["source_id"] for s in hi.plan(moved, register()).sources] == \
        [s["source_id"] for s in plan.sources]


def test_two_entries_of_one_firm_in_one_folder_are_two_records():
    folder = "sammlung:zona30-hannover-2026-08-20"
    old = old_chain([firm(A, "alt.de")], sources=[
        source(1, A, "maps", folder, {"domain": "alt.de", "address": "Weg 1"}),
        source(2, A, "maps", folder, {"domain": "alt.de", "address": "Weg 2"})])

    plan = hi.plan(old, register())

    assert sorted(s["source_id"] for s in plan.sources
                  if s["source"] == "maps") == [f"{folder}|alt.de",
                                                f"{folder}|alt.de#2"]
    assert plan.report["sources"]["second_entries"] == 1


def test_two_entries_keep_their_keys_when_their_row_numbers_swap():
    # Row numbers move with every build of the old chain. If the second
    # entry were found by its row number, a new build would swap the two
    # records and a second import would change rows for nothing.
    folder = "sammlung:zona30-hannover-2026-08-20"
    first = {"domain": "alt.de", "address": "Weg 1"}
    second = {"domain": "alt.de", "address": "Weg 2"}

    def keys(rows):
        plan = hi.plan(old_chain([firm(A, "alt.de")], sources=rows),
                       register())
        return {s["source_id"]: s["raw"]["felder"]["address"]
                for s in plan.sources if s["source"] == "maps"}

    assert keys([source(1, A, "maps", folder, first),
                 source(2, A, "maps", folder, second)]) == \
        keys([source(1, A, "maps", folder, second),
              source(2, A, "maps", folder, first)])


def test_the_old_chains_own_row_is_kept_whole_but_gives_no_postcode():
    old = old_chain([firm(A, "alt.de", sektor="IT-Service")],
                    persons=[person(1, A, "Max Muster")])

    plan = hi.plan(old, register())

    (record,) = [s for s in plan.sources if s["source"] == "history"]
    assert record["source_id"] == A
    assert record["firma_uid"] == A
    # Its postal code was taken from one of the sources; counting it as a
    # source of its own would place the firm in a zone twice.
    assert record["postcode"] is None
    assert record["fetched_at"] == datetime(2026, 11, 27, 11, 20, 58,
                                            tzinfo=BERLIN)
    assert record["raw"]["firma"]["sektor"] == "IT-Service"
    assert record["raw"]["entscheider"][0]["name"] == "Max Muster"
    assert "synced_at" not in record["raw"]["firma"]
    json.dumps(record["raw"])           # it can be stored as JSON


# ----------------------------------------------------------- the persons

def test_persons_get_their_name_key_title_and_role_group():
    old = old_chain([firm(A, "alt.de")], persons=[
        person(1, A, "Dr. Max Muster", rolle="Vertreten durch")])

    (planned,) = hi.plan(old, register()).persons

    assert planned["firma_uid"] == A
    assert planned["full_name"] == "Dr. Max Muster"
    assert planned["name_key"] == "max muster"
    assert planned["title"] == "Dr."
    assert planned["first_name"] == "Max"
    assert planned["last_name"] == "Muster"
    assert planned["role"] == "Vertreten durch"
    assert planned["role_group"] == "representative"
    assert planned["found_on"] == "history"


def test_a_person_without_a_role_is_in_the_group_unknown():
    old = old_chain([firm(A, "alt.de")],
                    persons=[person(1, A, "Max Muster", rolle="")])

    (planned,) = hi.plan(old, register()).persons

    assert planned["role"] == ""
    assert planned["role_group"] == "unknown"


def test_prokurists_supervisors_and_contacts_are_left_out_with_their_address():
    old = old_chain([firm(A, "alt.de")], persons=[
        person(1, A, "Pia Prok", rolle="Prokuristin", email="pia@alt.de"),
        person(2, A, "Arno Rat", rolle="Vorsitzender des Aufsichtsrats"),
        person(3, A, "Kai Kontakt", rolle="Ansprechpartner"),
        person(4, A, "Paul Partner", rolle="Partner mit Prokura"),
        person(5, A, "Max Muster")])

    plan = hi.plan(old, register())

    assert sorted(p["name_key"] for p in plan.persons) == [
        "max muster", "paul partner"]
    assert plan.report["persons"]["left_out"] == {
        "prokurist": 1, "supervisory": 1, "contact": 1}
    assert plan.report["persons"]["left_out_addresses"] == 1
    assert "pia@alt.de" not in {e["address"] for e in plan.emails}


def test_two_rows_of_one_person_in_one_firm_become_one():
    old = old_chain([firm(A, "alt.de")], persons=[
        person(1, A, "Max Muster"),
        person(2, A, "Dr. Max Muster", rolle="Inhaber")])

    plan = hi.plan(old, register())

    (planned,) = plan.persons
    assert planned["role_group"] == "managing_director"   # the first row
    assert plan.report["persons"]["same_person_twice"] == 1


# ------------------------------------------------------------ the emails

def test_a_checked_address_keeps_the_day_of_its_real_check():
    old = old_chain([firm(A, "alt.de")], persons=[
        person(1, A, "Anna Alt", email="Anna@Alt.de")])
    # Checked in June: older than 90 days, and still that day - the
    # 90-day rule is applied when the address is used.
    checked = register(("Anna", "Alt", "https://www.alt.de/", "anna@alt.de",
                        "2026-06-11"))

    (email,) = hi.plan(old, checked).emails

    assert email == {
        "address": "anna@alt.de", "kind": "personal", "firma_uid": A,
        "person": (A, "anna alt"), "origin": "dropcontact",
        "method": "nominative@pro", "status": "valid",
        "checked_by": "dropcontact",
        "last_check": datetime(2026, 6, 11, tzinfo=BERLIN)}


@pytest.mark.parametrize("answers, reason", [
    ((), "not_in_register"),
    ((("Anna", "Alt", "alt.de", None, "2026-09-01"),),
     "register_without_result"),
    ((("Anna", "Alt", "alt.de", "a.alt@alt.de", "2026-09-01"),),
     "register_other_address"),
])
def test_an_address_the_register_does_not_confirm_stays_unchecked(answers,
                                                                  reason):
    old = old_chain([firm(A, "alt.de")], persons=[
        person(1, A, "Anna Alt", email="anna@alt.de")])

    plan = hi.plan(old, register(*answers))

    (email,) = plan.emails
    assert email["status"] == "unchecked"
    assert email["last_check"] is None
    assert email["checked_by"] is None
    assert plan.report["emails"]["personal_unchecked"] == {reason: 1}


def test_a_shared_personal_address_goes_to_the_person_of_its_domain():
    old = old_chain([firm(A, "andere.de"), firm(B, "alt.de")], persons=[
        person(1, A, "Anna Alt", email="anna@alt.de"),
        person(2, B, "Anna Alt", email="anna@alt.de")])

    plan = hi.plan(old, register())

    (email,) = plan.emails
    assert email["firma_uid"] == B
    assert email["person"] == (B, "anna alt")
    assert plan.report["emails"]["personal_shared"] == 1
    assert plan.report["emails"]["personal_shared_by_domain"] == 1


def test_otherwise_a_shared_address_goes_to_the_first_person():
    old = old_chain([firm(A, "eins.de"), firm(B, "zwei.de")], persons=[
        person(1, B, "Bo Zwei", email="bo@gmail.com"),
        person(2, A, "Bo Eins", email="bo@gmail.com")])

    (email,) = hi.plan(old, register()).emails

    assert email["person"] == (B, "bo zwei")


def test_a_personal_address_wins_over_a_general_one():
    old = old_chain([firm(A, "alt.de", email_allgemein="anna@alt.de"),
                     firm(B, "b.de")],
                    persons=[person(1, B, "Anna Alt", email="anna@alt.de")])

    plan = hi.plan(old, register())

    (email,) = plan.emails
    assert email["kind"] == "personal"
    assert plan.report["emails"]["general_also_personal"] == 1


def test_general_addresses_are_cleaned_split_and_unchecked():
    old = old_chain([firm(A, "alt.de",
                          email_allgemein=" Info@Alt.de; office@alt.de "),
                     firm(B, "b.de", email_allgemein="keine")])

    plan = hi.plan(old, register())

    assert [(e["address"], e["kind"], e["firma_uid"], e["person"],
             e["origin"], e["status"]) for e in plan.emails] == [
        ("info@alt.de", "generic", A, None, "history", "unchecked"),
        ("office@alt.de", "generic", A, None, "history", "unchecked")]
    assert plan.report["emails"]["general_fields_with_more"] == 1
    assert plan.report["emails"]["general_not_an_address"] == 1


def test_a_shared_general_address_goes_to_the_firm_of_its_domain():
    old = old_chain([firm(A, "andere.de", email_allgemein="info@alt.de"),
                     firm(B, "alt.de", email_allgemein="info@alt.de")])

    plan = hi.plan(old, register())

    (email,) = plan.emails
    assert email["firma_uid"] == B
    assert plan.report["emails"]["general_shared"] == 1


def test_catch_all_domains_carry_the_day_they_were_found():
    plan = hi.plan(old_chain([firm(A, "alt.de")]),
                   register(catch_all=[("mylsp.de", "2026-06-01")]))

    assert plan.domains == [{
        "domain": "mylsp.de", "catch_all": True,
        "last_probe": datetime(2026, 6, 1, tzinfo=BERLIN)}]


# ---------------------------------------------------------- the judgments

@pytest.mark.parametrize("herkunft, profile", [
    ("sammlung:zona8-muenchen-2026-10-08", "it"),
    ("sammlung:zona8-overpass-2026-10-08", "it"),
    ("sammlung:zona8-mailcom-2026-10-08", "it"),
    ("sammlung:zona8-prozess-2026-10-15", "prozess"),
    ("sammlung:zona8-prozess-overpass-2026-10-15", "prozess"),
    ("sammlung:zona8-ub-overpass-2026-10-21", "unternehmensberater"),
    ("sammlung:zona45-ub-2026-11-20", "unternehmensberater"),
    # A supplement for several zones at once (29.09.2026, IT): "zonat"
    # are the zones, 40 to 45.
    ("sammlung:zonat40-45-nachtrag-2026-09-29", "it"),
    ("sammlung:zonat40-45-ub-nachtrag-2026-11-02", "unternehmensberater"),
    ("sammlung:zonat40-45-prozess-2026-11-02", "prozess"),
    ("sammlung:sammlung-verifikation-2026-08-01", None),
    ("sammlung:plr-30-31", None),
    ("lauf:kunde-x/20260814-145946", None),
    ("", None),
])
def test_profile_of_folder(herkunft, profile):
    assert hi.profile_of_folder(herkunft) == profile


def test_each_judgment_goes_to_the_profile_of_its_folder():
    old = old_chain([firm(A, "alt.de", it_profil="yes")], sources=[
        source(1, A, "maps", "sammlung:zona33-kassel-2026-09-01",
               {"domain": "alt.de", "profil_passt": False,
                "profil_grund": "eigene Software"},
               collected="2026-09-01T10:00:00"),
        source(2, A, "maps", "sammlung:zona33-ub-2026-11-20",
               {"domain": "alt.de", "profil_passt": True,
                "profil_typ": "Unternehmensberatung"},
               collected="2026-11-20T10:00:00")])

    plan = hi.plan(old, register())

    assert {(p["profile"], p["result"], p["reason"])
            for p in plan.profiles} == {
        ("it", "no", "eigene Software"),
        ("unternehmensberater", "yes", "Unternehmensberatung")}
    # The old column held the consultant's "yes" as if it were about IT.
    assert plan.report["profiles"]["old_it_profil"]["different"] == 1


def test_the_newest_judgment_of_a_profile_wins():
    old = old_chain([firm(A, "alt.de")], sources=[
        source(1, A, "maps", "sammlung:zona34-kassel-2026-09-02",
               {"domain": "alt.de", "profil_passt": True},
               collected="2026-09-03T08:00:00"),
        source(2, A, "maps", "sammlung:zona33-kassel-2026-09-01",
               {"domain": "alt.de", "profil_passt": False,
                "profil_grund": "eigene Software"},
               collected="2026-09-03T15:00:00")])

    (judged,) = hi.plan(old, register()).profiles

    assert judged == {
        "firma_uid": A, "profile": "it", "profile_version": 1,
        "result": "no", "method": "history", "reason": "eigene Software",
        "checked_at": datetime(2026, 9, 3, 15, 0, tzinfo=BERLIN)}


def test_a_judgment_in_a_folder_without_a_profile_is_not_stored():
    old = old_chain([firm(A, "alt.de")], sources=[
        source(1, A, "maps", "sammlung:plr-30-31",
               {"domain": "alt.de", "profil_passt": True})])

    plan = hi.plan(old, register())

    assert plan.profiles == []
    assert plan.report["profiles"]["judgments_without_profile"] == 1


@pytest.mark.parametrize("offers, result", [
    ("no", "yes"), ("yes", "no"), ("uncertain", "unsure")])
def test_the_automation_check_is_stored_the_right_way_round(offers, result):
    # "Only yes may go into a campaign" (models.ProfileResult): a firm
    # that offers automation itself is a competitor, so its answer is no.
    old = old_chain([firm(A, "alt.de", offers_automation_services=offers,
                          automation_check_reason="Grund",
                          automation_checked_at="2026-08-21T14:00:00")])

    (row,) = hi.plan(old, register()).profiles

    assert row == {
        "firma_uid": A, "profile": "not_automation_provider",
        "profile_version": 1, "result": result, "method": "history",
        "reason": "Grund",
        "checked_at": datetime(2026, 8, 21, 14, 0, tzinfo=BERLIN)}


def test_an_unchecked_firm_has_no_judgment_row():
    old = old_chain([firm(A, "alt.de",
                          offers_automation_services="not_checked")])

    assert hi.plan(old, register()).profiles == []


# ------------------------------------------------------ who is not written to

def test_blocklist_opt_outs_and_olivers_list_become_suppressions():
    old = old_chain(
        [firm(A, "alt.de")],
        blocklist=[blocked(1, domain="Konkurrent.de ", grund="Konkurrent"),
                   blocked(2, email=" Anna@Alt.de",
                           kommentar="Widerspruch per Telefon"),
                   blocked(3, domain="*.kette.de")],
        opt_outs=[{"id": 1, "firma_uid": A, "email": "bo@alt.de",
                   "datum": date(2026, 11, 2), "weg": "E-Mail", "notiz": "",
                   "erfasst_am": None, "kennung": "alt.de"}])

    plan = hi.plan(old, register(), oliver=["Gestrichen.de"])

    assert {(s["kind"], s["value"], s["source"])
            for s in plan.suppressions} == {
        ("domain", "konkurrent.de", "betrieb.sperrliste"),
        ("email", "anna@alt.de", "betrieb.sperrliste"),
        ("domain", "*.kette.de", "betrieb.sperrliste"),
        ("email", "bo@alt.de", "historie.opt_out"),
        ("company", A, "historie.opt_out"),
        ("domain", "alt.de", "historie.opt_out"),
        ("domain", "gestrichen.de", "gesperrt-oliver.txt")}
    reasons = {(s["kind"], s["value"]): s["reason"]
               for s in plan.suppressions}
    assert reasons[("domain", "konkurrent.de")] == "Konkurrent"
    assert reasons[("email", "anna@alt.de")] == "Widerspruch per Telefon"
    assert reasons[("email", "bo@alt.de")] == "opt-out 2026-11-02 (E-Mail)"


def test_a_blocklist_value_is_never_dropped_for_its_spelling():
    old = old_chain([firm(A, "alt.de")],
                    blocklist=[blocked(1, domain=" Kein Domain ")])

    (suppression,) = hi.plan(old, register()).suppressions

    assert suppression["value"] == "kein domain"


# ---------------------------------------------------------------- report

def test_the_report_counts_what_was_read():
    old = old_chain([firm(A, "alt.de")],
                    sources=[source(1, A, "maps",
                                    "sammlung:zona30-hannover-2026-08-20",
                                    {"domain": "alt.de"})],
                    persons=[person(1, A, "Max Muster")])

    report = hi.plan(old, register()).report

    assert report["old"] == {"firms": 1, "stamm": 1, "aliases": 0,
                             "sources": 1, "persons": 1, "blocklist": 0,
                             "opt_outs": 0}
    assert report["planned"] == {"companies": 1, "sources": 2, "persons": 1,
                                 "emails": 0, "domains": 0, "profiles": 0,
                                 "suppressions": 0}


def test_the_report_holds_numbers_not_people():
    old = old_chain([firm(A, "alt.de", email_allgemein="info@alt.de")],
                    persons=[person(1, A, "Anna Alt", email="anna@alt.de")])

    text = json.dumps(hi.plan(old, register()).report)

    assert "@" not in text
    assert "anna" not in text.casefold()


def test_firms_of_master_db_missing_in_the_import_are_counted():
    plan = hi.plan(old_chain([firm(A, "alt.de")]), register(),
                   master_uids={A, B})

    assert plan.report["master_db"] == {"firms": 2, "missing": 1}


@pytest.mark.parametrize("value, expected", [
    ("2026-08-20T09:00:00", datetime(2026, 8, 20, 9, 0, tzinfo=BERLIN)),
    ("2026-06-11", datetime(2026, 6, 11, tzinfo=BERLIN)),
    (date(2026, 6, 11), datetime(2026, 6, 11, tzinfo=BERLIN)),
    (datetime(2026, 8, 20, 7, 0, tzinfo=timezone.utc),
     datetime(2026, 8, 20, 7, 0, tzinfo=timezone.utc)),
    ("", None),
    (None, None),
    ("gestern", None),
])
def test_local_time(value, expected):
    # The old chain writes the Mac's local time without a zone.
    assert hi.local_time(value) == expected
