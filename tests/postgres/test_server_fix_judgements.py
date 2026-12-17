"""The one-time server fix (Dafina, 17.12.2026).

The server keeps the old IT judgement, because the sync only adds what
the server is missing (rule of 06.11.2026, tests in test_server_sync.py).
Dafina chose to fix it once (path B):

- for firms the server has, the judgement columns take the value from
  here: it_profil, it_profil_grund, campaign_eligible,
  ineligibility_reason, and the automation judgement
  (offers_automation_services, automation_check_reason,
  automation_checked_at, last_enriched_at - "Po, edhe automatizimin");
- for people the server has (same firm, same name, any case), empty
  fields are filled - "Plotëso fushat bosh" - and nothing with a value
  is overwritten;
- people a known firm is missing are added;
- sources a known firm is missing are added - "Shtoji burimet" - when
  the server has no source from that provider and run ("Shtoji edhe
  443"); a source it has stays as it is, even when the one here is newer;
- nothing is deleted, and without the flag nothing of this happens.

Same kind of rehearsal as test_server_sync.py: two schemas of one test
database, "hier" as the staging copy and "drueben" as the server.
"""
from __future__ import annotations

import re

import pytest

psycopg = pytest.importorskip("psycopg")

TABELLEN = ("kern.firma", "kern.entscheider", "kern.firma_quelle",
            "betrieb.benutzer")
FIX_KEYS = ("judgements", "person fields filled", "people added",
            "sources added")


def _eine(db, sql, *a):
    with db.cursor() as c:
        c.execute(sql, a or None)
        z = c.fetchone()
        return z[0] if z else None


def _alle(db, sql, *a):
    with db.cursor() as c:
        c.execute(sql, a or None)
        return c.fetchall()


@pytest.fixture
def zwei_seiten(admin):
    from pipeline import server_sync

    nr = re.sub(r"[^a-z0-9]+", "", str(id(admin)))[-8:]
    hier, drueben = f"fixhier{nr}", f"fixdrue{nr}"
    with admin.cursor() as c:
        for s in (hier, drueben):
            c.execute(f"DROP SCHEMA IF EXISTS {s} CASCADE")
            c.execute(f"CREATE SCHEMA {s}")
            for voll in TABELLEN:
                name = (voll.split(".", 1)[1] if s == drueben
                        else server_sync.zwischenname(voll))
                c.execute(f"CREATE TABLE {s}.{name} "
                          f"(LIKE {voll} INCLUDING ALL)")
    admin.commit()
    try:
        yield server_sync, admin, hier, drueben
    finally:
        admin.rollback()
        with admin.cursor() as c:
            for s in (hier, drueben):
                c.execute(f"DROP SCHEMA IF EXISTS {s} CASCADE")
        admin.commit()


def _firma(db, schema, uid, server=False, **werte):
    tab = "firma" if server else "kern__firma"
    zeile = {"firma_uid": uid, "kennung": f"{uid}.example",
             "name": f"Firma {uid}", "zuletzt_gebaut": "2026-12-17T10:00:00",
             **werte}
    spalten = ", ".join(zeile)
    platz = ", ".join(["%s"] * len(zeile))
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} ({spalten}) VALUES ({platz})",
                  list(zeile.values()))
    db.commit()


def _person(db, schema, uid, name, server=False, **werte):
    tab = "entscheider" if server else "kern__entscheider"
    zeile = {"firma_uid": uid, "name": name, **werte}
    spalten = ", ".join(zeile)
    platz = ", ".join(["%s"] * len(zeile))
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} ({spalten}) VALUES ({platz})",
                  list(zeile.values()))
    db.commit()


def _quelle(db, schema, uid, server=False, **werte):
    tab = "firma_quelle" if server else "kern__firma_quelle"
    zeile = {"firma_uid": uid, "provider": "Overture", "herkunft": "zona30",
             "collected_at": "2026-12-10", "felder": '{"plz": "30159"}',
             **werte}
    spalten = ", ".join(zeile)
    platz = ", ".join(["%s"] * len(zeile))
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} ({spalten}) VALUES ({platz})",
                  list(zeile.values()))
    db.commit()


def _lauf(sync, db, hier, drueben, fix=True,
          tabellen=("kern.firma", "kern.entscheider", "kern.firma_quelle")):
    return sync.uebertragen(db, hier, list(tabellen), ziel=drueben,
                            fix_judgements=fix)


ALT = {"it_profil": "yes", "it_profil_grund": "Prozess: ja",
       "campaign_eligible": True, "ineligibility_reason": ""}
NEU = {"it_profil": "not_checked", "it_profil_grund": "",
       "campaign_eligible": False,
       "ineligibility_reason": "it_profile_not_checked"}


def _urteil(db, drueben, uid):
    z = _alle(db, f"SELECT it_profil, it_profil_grund, campaign_eligible, "
                  f"ineligibility_reason FROM {drueben}.firma "
                  f"WHERE firma_uid=%s", uid)[0]
    return dict(zip(ALT, z))


# ------------------------------------------------------------ firms

def test_a_known_firm_gets_the_four_judgements_from_here(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, **ALT)
    _firma(db, hier, "f-a", **NEU)
    _lauf(sync, db, hier, drueben)
    assert _urteil(db, drueben, "f-a") == NEU


AUTO_ALT = {"offers_automation_services": "uncertain",
            "automation_check_reason": "website unclear",
            "automation_checked_at": "2026-10-01T10:00:00",
            "last_enriched_at": "2026-10-01T10:00:00"}
AUTO_NEU = {"offers_automation_services": "no",
            "automation_check_reason": "IT services only",
            "automation_checked_at": "2026-11-27T09:00:00",
            "last_enriched_at": "2026-11-27T09:00:00"}


def test_a_known_firm_gets_the_automation_judgement_from_here(zwei_seiten):
    """Dafina, 17.12.2026 ("Po, edhe automatizimin"): on the server 2.254
    firms had an older automation judgement, and 11 "gati" ones would
    have shown "uncertain" next to "gati"."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, **ALT, **AUTO_ALT)
    _firma(db, hier, "f-a", **NEU, **AUTO_NEU)
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT {', '.join(AUTO_NEU)} "
                     f"FROM {drueben}.firma") == [tuple(AUTO_NEU.values())]


def test_every_other_column_of_a_known_firm_stays(zwei_seiten):
    """Only the judgement columns. Name, place and the owner keep the
    server's value - the 06.11 rule still holds for them."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, name="Alter Name", ort="Kassel",
           ceo_owner="Alte Inhaberin", **ALT)
    _firma(db, hier, "f-a", name="Neuer Name", ort="Hannover",
           ceo_owner="Neuer Inhaber", **NEU)
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT name, ort, ceo_owner "
                     f"FROM {drueben}.firma") == [("Alter Name", "Kassel",
                                                  "Alte Inhaberin")]


def test_without_the_fix_a_known_firm_keeps_its_old_judgements(zwei_seiten):
    """The ordinary sync is unchanged: no flag, no update."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, **ALT)
    _firma(db, hier, "f-a", **NEU)
    _lauf(sync, db, hier, drueben, fix=False)
    assert _urteil(db, drueben, "f-a") == ALT


def test_a_firm_only_the_server_has_stays_as_it_is(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-alt", server=True, **ALT)
    _firma(db, hier, "f-a", **NEU)
    _lauf(sync, db, hier, drueben)
    assert _urteil(db, drueben, "f-alt") == ALT
    assert _eine(db, f"SELECT count(*) FROM {drueben}.firma") == 2


# ----------------------------------------------------------- people

def test_empty_person_fields_are_filled_and_the_rest_stays(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _person(db, drueben, "f-a", "Max Muster", server=True,
            rolle="Inhaber", telefon="+49 111", email="", status="")
    _person(db, hier, "f-a", "Max Muster", rolle="Geschaeftsfuehrer",
            telefon="+49 222", email="max@a.example", email_art="persoenlich",
            status="mail_geprueft", linkedin="linkedin.com/in/max")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT name, rolle, telefon, email, email_art, "
                     f"status, linkedin FROM {drueben}.entscheider") == [
        ("Max Muster", "Inhaber", "+49 111", "max@a.example", "persoenlich",
         "mail_geprueft", "linkedin.com/in/max")]


def test_a_person_field_with_a_value_is_never_overwritten(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _person(db, drueben, "f-a", "Max Muster", server=True,
            email="alt@a.example", status="kein_mail")
    _person(db, hier, "f-a", "Max Muster", email="neu@a.example",
            status="mail_geprueft")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT email, status FROM {drueben}.entscheider") == [
        ("alt@a.example", "kein_mail")]


def test_a_person_is_matched_by_name_ignoring_case(zwei_seiten):
    """Same person, other spelling of case: one row, filled - not a
    second row."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _person(db, drueben, "f-a", "max muster", server=True)
    _person(db, hier, "f-a", "Max Muster", email="max@a.example")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT name, email FROM {drueben}.entscheider") == [
        ("max muster", "max@a.example")]


def test_the_first_row_here_wins_when_a_name_repeats(zwei_seiten):
    """The rebuild keeps one row per name, highest rank first. Should a
    name ever repeat, the fill takes the first row - never a random
    one."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _person(db, drueben, "f-a", "Max Muster", server=True)
    _person(db, hier, "f-a", "Max Muster", email="erste@a.example")
    _person(db, hier, "f-a", "MAX MUSTER", email="zweite@a.example")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT email FROM {drueben}.entscheider") == [
        ("erste@a.example",)]


def test_a_person_a_known_firm_is_missing_is_added(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _person(db, drueben, "f-a", "Max Muster", server=True)
    _person(db, hier, "f-a", "Max Muster")
    _person(db, hier, "f-a", "Erika Muster", email="erika@a.example",
            status="mail_geprueft")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT name, email FROM {drueben}.entscheider "
                     f"ORDER BY id") == [("Max Muster", None),
                                         ("Erika Muster", "erika@a.example")]


def test_a_new_firm_gets_its_people_once(zwei_seiten):
    """New firms bring their people on the normal path. The fix must not
    add them a second time."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, hier, "f-neu")
    _person(db, hier, "f-neu", "Nora Neu", email="nora@neu.example")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT name FROM {drueben}.entscheider") == [
        ("Nora Neu",)]


# ---------------------------------------------------------- sources

def _quellen(db, drueben):
    return _alle(db, f"SELECT firma_uid, provider, felder::text FROM "
                     f"{drueben}.firma_quelle ORDER BY id")


def test_a_source_a_known_firm_is_missing_is_added(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _quelle(db, drueben, "f-a", server=True, provider="Maps")
    _quelle(db, hier, "f-a", provider="Maps")
    _quelle(db, hier, "f-a", provider="Overture")
    _lauf(sync, db, hier, drueben)
    assert _quellen(db, drueben) == [("f-a", "Maps", '{"plz": "30159"}'),
                                     ("f-a", "Overture", '{"plz": "30159"}')]


def test_a_run_the_server_has_is_not_added_again(zwei_seiten):
    """Dafina, 17.12.2026 ("po vazhdo"): the server keeps the source of a
    run it has, even when the one here is newer - no second copy."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _quelle(db, drueben, "f-a", server=True, collected_at="2026-10-21",
            felder='{"plz": "30161"}')
    _quelle(db, hier, "f-a", collected_at="2026-11-27",
            felder='{"plz": "30159"}')
    _lauf(sync, db, hier, drueben)
    assert _quellen(db, drueben) == [("f-a", "Overture", '{"plz": "30161"}')]


def test_a_run_the_server_lacks_is_added_even_with_the_provider_there(
        zwei_seiten):
    """Dafina, 17.12.2026 ("Shtoji edhe 443"): another run of the same
    provider is a source the server lacks, not a copy."""
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _quelle(db, drueben, "f-a", server=True, herkunft="zona30",
            collected_at="2026-10-21", felder='{"plz": "30161"}')
    _quelle(db, hier, "f-a", herkunft="zona30", collected_at="2026-11-27")
    _quelle(db, hier, "f-a", herkunft="zona31")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT herkunft, collected_at, felder::text FROM "
                     f"{drueben}.firma_quelle ORDER BY id") == [
        ("zona30", "2026-10-21", '{"plz": "30161"}'),
        ("zona31", "2026-12-10", '{"plz": "30159"}')]


def test_every_row_of_a_provider_the_server_lacks_is_added(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True)
    _firma(db, hier, "f-a")
    _quelle(db, drueben, "f-a", server=True, provider="Maps")
    _quelle(db, hier, "f-a", herkunft="zona30")
    _quelle(db, hier, "f-a", herkunft="zona31", felder='{"plz": "30161"}')
    _lauf(sync, db, hier, drueben)
    assert _quellen(db, drueben) == [("f-a", "Maps", '{"plz": "30159"}'),
                                     ("f-a", "Overture", '{"plz": "30159"}'),
                                     ("f-a", "Overture", '{"plz": "30161"}')]


def test_a_new_firm_gets_its_sources_once(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, hier, "f-neu")
    _quelle(db, hier, "f-neu")
    _lauf(sync, db, hier, drueben)
    assert _quellen(db, drueben) == [("f-neu", "Overture",
                                      '{"plz": "30159"}')]


def test_nothing_is_deleted(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-alt", server=True, **ALT)
    _person(db, drueben, "f-alt", "Alte Person", server=True)
    _firma(db, drueben, "f-a", server=True, **ALT)
    _person(db, drueben, "f-a", "Nur Drueben", server=True)
    _firma(db, hier, "f-a", **NEU)
    _person(db, hier, "f-a", "Max Muster")
    _lauf(sync, db, hier, drueben)
    assert _alle(db, f"SELECT firma_uid FROM {drueben}.firma "
                     f"ORDER BY firma_uid") == [("f-a",), ("f-alt",)]
    assert _alle(db, f"SELECT name FROM {drueben}.entscheider "
                     f"ORDER BY name") == [("Alte Person",), ("Max Muster",),
                                           ("Nur Drueben",)]


def test_running_the_fix_twice_changes_nothing_more(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, **ALT)
    _person(db, drueben, "f-a", "Max Muster", server=True)
    _firma(db, hier, "f-a", **NEU)
    _person(db, hier, "f-a", "Max Muster", email="max@a.example")
    _person(db, hier, "f-a", "Erika Muster")
    _quelle(db, hier, "f-a")
    _firma(db, hier, "f-neu")
    _person(db, hier, "f-neu", "Nora Neu")
    _quelle(db, hier, "f-neu")

    def stand():
        return (_alle(db, f"SELECT * FROM {drueben}.firma "
                          f"ORDER BY firma_uid"),
                _alle(db, f"SELECT id, firma_uid, name, email FROM "
                          f"{drueben}.entscheider ORDER BY id"),
                _alle(db, f"SELECT id, firma_uid, provider FROM "
                          f"{drueben}.firma_quelle ORDER BY id"))

    erst = _lauf(sync, db, hier, drueben)
    assert [erst[k] for k in FIX_KEYS] == [1, 1, 1, 1]
    nach_erstem = stand()

    zweit = _lauf(sync, db, hier, drueben)
    assert [zweit[k] for k in FIX_KEYS] == [0, 0, 0, 0]
    assert stand() == nach_erstem


# ------------------------------------------- what the fix may change

def test_the_fix_changes_only_the_allowed_columns(zwei_seiten):
    """Checked on the generated SQL: no DELETE, no TRUNCATE, and the two
    UPDATEs set exactly the allowed columns - nothing else."""
    sync, db, hier, drueben = zwei_seiten
    befehle = dict(sync.judgement_fix_statements(db, hier, ziel=drueben))
    assert set(befehle) == set(FIX_KEYS)
    for sql in befehle.values():
        oben = sql.upper()
        assert "DELETE" not in oben and "TRUNCATE" not in oben, sql[:90]
        assert " DO UPDATE" not in oben, sql[:90]

    def gesetzt(sql):
        teil = sql.split(" SET ", 1)[1].split(" FROM ", 1)[0]
        return set(re.findall(r'(?:^|, )"([a-z_]+)" = ', teil))

    assert befehle["judgements"].startswith(f"UPDATE {drueben}.firma ")
    assert gesetzt(befehle["judgements"]) == set(sync.JUDGEMENT_COLUMNS)
    assert befehle["person fields filled"].startswith(
        f"UPDATE {drueben}.entscheider ")
    assert gesetzt(befehle["person fields filled"]) == set(
        sync.PERSON_FILL_COLUMNS)
    assert befehle["people added"].startswith(
        f"INSERT INTO {drueben}.entscheider ")
    assert befehle["sources added"].startswith(
        f"INSERT INTO {drueben}.firma_quelle ")
    assert sync.JUDGEMENT_COLUMNS == ("it_profil", "it_profil_grund",
                                      "campaign_eligible",
                                      "ineligibility_reason",
                                      "offers_automation_services",
                                      "automation_check_reason",
                                      "automation_checked_at",
                                      "last_enriched_at")
    assert sync.PERSON_FILL_COLUMNS == ("email", "email_art", "status",
                                        "telefon", "linkedin")


def test_a_source_is_known_by_firm_provider_and_run(zwei_seiten):
    """The SQL and the count decide "the server has this source" by firm,
    provider and run (SOURCE_KEY). If a column is ever renamed, this
    fails - instead of the fix quietly comparing a column that is not
    there."""
    sync, db, hier, drueben = zwei_seiten
    spalten = sync._nutzbare_spalten(db, "kern.firma_quelle", drueben)
    assert sync.SOURCE_KEY == ("provider", "herkunft")
    assert set(sync.SOURCE_KEY) <= set(spalten)


def test_team_tables_stay_refused_with_the_fix(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    with pytest.raises(ValueError) as fehler:
        _lauf(sync, db, hier, drueben,
              tabellen=["kern.firma", "betrieb.benutzer"])
    assert "Server" in str(fehler.value)


# --------------------------------- the count she approves is what changes

def _lesen(sync, db, firma_tab, person_tab, quelle_tab):
    roh = []
    for sql in sync.preview_queries(firma_tab, person_tab, quelle_tab):
        with db.cursor() as c:
            with c.copy(sql) as kopie:
                roh.append(b"".join(bytes(teil) for teil in kopie))
    return [sync.read_csv(r) for r in roh]


def test_the_preview_counts_exactly_what_the_fix_changes(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", server=True, **ALT)          # judgement
    _firma(db, hier, "f-a", **NEU)
    _firma(db, drueben, "f-b", server=True, **NEU)          # nothing
    _firma(db, hier, "f-b", **NEU)
    _person(db, drueben, "f-b", "Max Muster", server=True)  # fill
    _person(db, hier, "f-b", "Max Muster", email="max@b.example",
            status="mail_geprueft")
    _person(db, hier, "f-b", "Erika Muster")                # added
    _quelle(db, hier, "f-b")                                # source added
    _firma(db, hier, "f-neu")                               # new firm
    _person(db, hier, "f-neu", "Nora Neu")
    _quelle(db, hier, "f-neu")

    def vorschau():
        h_firmen, h_leute, h_quellen = _lesen(
            sync, db, f"{hier}.kern__firma", f"{hier}.kern__entscheider",
            f"{hier}.kern__firma_quelle")
        s_firmen, s_leute, s_quellen = _lesen(
            sync, db, f"{drueben}.firma", f"{drueben}.entscheider",
            f"{drueben}.firma_quelle")
        return sync.judgement_fix_preview(h_firmen, s_firmen, h_leute,
                                          s_leute, h_quellen, s_quellen)

    vorher = vorschau()
    bericht = _lauf(sync, db, hier, drueben)
    assert tuple(bericht[k] for k in FIX_KEYS) == (
        vorher["firms_changed"], vorher["people_filled"],
        vorher["people_added"], vorher["sources_added"]) == (1, 1, 1, 1)

    nachher = vorschau()
    assert (nachher["firms_changed"], nachher["people_filled"],
            nachher["people_added"], nachher["sources_added"],
            nachher["firms_only_here"]) == (0, 0, 0, 0, 0)
