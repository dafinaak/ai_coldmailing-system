"""The "show only" count for the one-time server fix (17.12.2026).

Dafina chose path B: the server gets the corrected IT judgement, "gati"
and the automation judgement once ("Po, edhe automatizimin"), and people
the server already has get their empty fields filled ("Plotëso fushat
bosh"). Before anything is written, the tool
reads both sides and counts what would change. These tests pin how it
counts - the same rules the SQL applies, so the numbers she approves are
the numbers that change.
"""
from __future__ import annotations

from pipeline import server_sync


def firm(uid, it="yes", grund="", ready="t", reason=""):
    return {"firma_uid": uid, "it_profil": it, "it_profil_grund": grund,
            "campaign_eligible": ready, "ineligibility_reason": reason}


def person(uid, name, email="", art="", status="", tel="", li=""):
    return {"firma_uid": uid, "name": name, "email": email,
            "email_art": art, "status": status, "telefon": tel,
            "linkedin": li}


def source(uid, provider="Overture", herkunft="zona30", at="2026-12-10",
           felder='{"plz": "30159"}'):
    return {"firma_uid": uid, "provider": provider, "herkunft": herkunft,
            "collected_at": at, "felder": felder}


def preview(here_firms, server_firms, here_people=(), server_people=(),
            here_sources=(), server_sources=()):
    return server_sync.judgement_fix_preview(
        list(here_firms), list(server_firms),
        list(here_people), list(server_people),
        list(here_sources), list(server_sources))


# ------------------------------------------------------------------ firms

def test_counts_the_firms_on_each_side():
    r = preview([firm("a"), firm("b")], [firm("b"), firm("c")])
    assert (r["firms_on_both"], r["firms_only_here"],
            r["firms_only_server"]) == (1, 1, 1)


def test_counts_ready_firms_coming_in_and_going_out():
    here = [firm("in", ready="t"),
            firm("out", it="not_checked", ready="f",
                 reason="it_profile_not_checked"),
            firm("same")]
    server = [firm("in", it="no", ready="f", reason="it_profile_no"),
              firm("out", ready="t"),
              firm("same")]
    r = preview(here, server)
    assert (r["gati_in"], r["gati_out"]) == (1, 1)
    assert r["firms_changed"] == 2
    assert r["column_changes"] == {"it_profil": 2, "it_profil_grund": 0,
                                   "campaign_eligible": 2,
                                   "ineligibility_reason": 2,
                                   "offers_automation_services": 0,
                                   "automation_check_reason": 0,
                                   "automation_checked_at": 0,
                                   "last_enriched_at": 0}


def test_a_different_automation_judgement_counts_as_a_change():
    """Dafina, 17.12.2026 ("Po, edhe automatizimin"): the fix takes the
    automation judgement from here too."""
    here = [{**firm("a"), "offers_automation_services": "no"}]
    server = [{**firm("a"), "offers_automation_services": "uncertain"}]
    r = preview(here, server)
    assert r["firms_changed"] == 1
    assert r["column_changes"].get("offers_automation_services") == 1


def test_counts_ready_firms_on_the_server_before_and_after():
    """A firm only the server has keeps its value; a new firm comes in
    with the value from here."""
    here = [firm("a", ready="t"), firm("b", ready="f"), firm("new", ready="t")]
    server = [firm("a", ready="f"), firm("b", ready="t"), firm("old", ready="t")]
    r = preview(here, server)
    assert r["gati_now"] == 2        # b, old
    assert r["gati_after"] == 3      # a, new, old


def test_empty_and_missing_values_are_the_same():
    """CSV gives '' for NULL. The SQL compares the same way, so a NULL on
    one side and '' on the other is no change - in both places."""
    r = preview([firm("a", grund="")], [firm("a", grund=None)])
    assert r["firms_changed"] == 0


# ----------------------------------------------------------------- people

def test_fills_only_the_empty_fields_of_a_person():
    here = [person("a", "Max Muster", email="max@a.example",
                   art="persoenlich", status="mail_geprueft", tel="+49 2")]
    server = [person("a", "Max Muster", tel="+49 1")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert r["people_filled"] == 1
    assert r["field_fills"] == {"email": 1, "email_art": 1, "status": 1,
                                "telefon": 0, "linkedin": 0}


def test_a_field_that_has_a_value_is_never_a_fill():
    here = [person("a", "Max Muster", email="new@a.example")]
    server = [person("a", "Max Muster", email="old@a.example")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert r["people_filled"] == 0
    assert r["people_added"] == 0


def test_a_person_is_matched_by_name_ignoring_case():
    here = [person("a", "Max Muster", email="max@a.example")]
    server = [person("a", "max muster")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert (r["people_filled"], r["people_added"]) == (1, 0)


def test_a_status_that_stays_is_counted():
    """Email empty but status not: the email is filled, the status is
    kept - Dafina's rule. The count shows these cases before the write."""
    here = [person("a", "Max Muster", email="max@a.example",
                   status="mail_geprueft")]
    server = [person("a", "Max Muster", status="kein_mail")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert r["people_filled"] == 1
    assert r["status_kept"] == 1


def test_missing_people_count_only_for_firms_the_server_has():
    """A new firm's people come with the firm (the normal path), not
    from the fix - they must not be counted twice."""
    here = [person("a", "Max Muster"), person("a", "Erika Muster"),
            person("new", "Nora Neu")]
    server = [person("a", "Max Muster")]
    r = preview([firm("a"), firm("new")], [firm("a")], here, server)
    assert r["people_added"] == 1
    assert r["firms_with_people_added"] == 1


def test_two_server_rows_of_one_person_are_both_filled():
    """The SQL fills every server row with that name, so the count does
    too."""
    here = [person("a", "Max Muster", email="max@a.example")]
    server = [person("a", "Max Muster"), person("a", "MAX MUSTER")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert r["people_filled"] == 2


def test_people_without_a_name_are_left_out():
    here = [person("a", "", email="info@a.example")]
    server = [person("a", "")]
    r = preview([firm("a")], [firm("a")], here, server)
    assert (r["people_filled"], r["people_added"]) == (0, 0)


# ---------------------------------------------------------------- sources

def test_missing_sources_count_only_for_firms_the_server_has():
    """Dafina, 17.12.2026: "Shtoji burimet". A new firm's sources come
    with the firm, so they are not counted here."""
    here = [source("a"), source("a", provider="Maps"), source("new")]
    server = [source("a")]
    r = preview([firm("a"), firm("new")], [firm("a")],
                here_sources=here, server_sources=server)
    assert (r["sources_added"], r["firms_with_sources_added"]) == (1, 1)


def test_a_run_the_server_has_is_not_counted_again():
    """Dafina, 17.12.2026 ("po vazhdo"): only the sources the server
    really lacks. On the real server 30.677 "missing" sources were a run
    it has, with a newer date or refreshed fields here - they stay as
    they are there, no second copy."""
    here = [source("a", at="2026-11-27", felder='{"plz": "30159"}')]
    server = [source("a", at="2026-10-21", felder='{"plz": "30161"}')]
    r = preview([firm("a")], [firm("a")],
                here_sources=here, server_sources=server)
    assert r["sources_added"] == 0


def test_a_run_the_server_lacks_is_counted_even_with_the_provider_there():
    """Dafina, 17.12.2026 ("Shtoji edhe 443"): another run of the same
    provider found the firm too (UB 21.10 after Prozess 15.10) - the
    server lacks that source, it is not a copy."""
    here = [source("a", herkunft="zona30", at="2026-11-27"),
            source("a", herkunft="zona31")]
    server = [source("a", herkunft="zona30", at="2026-10-21")]
    r = preview([firm("a")], [firm("a")],
                here_sources=here, server_sources=server)
    assert (r["sources_added"], r["firms_with_sources_added"]) == (1, 1)


def test_every_row_of_a_provider_the_server_lacks_is_counted():
    here = [source("a", herkunft="zona30"), source("a", herkunft="zona31")]
    server = [source("a", provider="Maps")]
    r = preview([firm("a")], [firm("a")],
                here_sources=here, server_sources=server)
    assert (r["sources_added"], r["firms_with_sources_added"]) == (2, 1)


def test_the_count_reads_only_firm_provider_and_run_of_a_source():
    """felder holds the raw data of a source (phones, emails). The count
    does not need it, so it does not travel from the server."""
    sources_sql = server_sync.preview_queries("f", "p", "q")[2]
    assert sources_sql.startswith(
        "COPY (SELECT firma_uid, provider, herkunft FROM q ")


def test_csv_from_copy_is_read_back_with_empty_values():
    raw = (b"firma_uid,it_profil,it_profil_grund,campaign_eligible,"
           b"ineligibility_reason\r\nf-1,yes,,t,\r\n")
    assert server_sync.read_csv(raw) == [firm("f-1", it="yes", ready="t")]
