"""The IT profile decides in the database too (Jira AP-221).

The rule of 31.08.2026 - only companies that maintain other companies' IT
are written to, not software makers, product partners or security
houses - lived in the run files and in the zone lists. The database did
not know it: on 23.09.2026, 110 of the 443 companies marked ready for a
campaign were ones our own rule had judged as "not our target", and 56
more had never been judged at all.

So the judgement moves into the database and counts like the automation
check: whoever is not clearly judged "yes" does not enter a campaign,
and the reason says which of the two it was. Nothing is guessed - an
unjudged company is blocked, not assumed to be fine.
"""
import json
import os
import sqlite3
from datetime import datetime

import pytest

from pipeline.master_db import DB_NAME, bauen


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _set_day(path, day):
    """The file's time - the moment its judgements were written. A folder
    judged again keeps its name; only its file gets newer."""
    moment = datetime(2026, 8, 1).timestamp() + day * 86400
    os.utime(path, (moment, moment))


def _firma(domain, **rest):
    """A company that passes every other gate: automation checked "no",
    a decision-maker with a checked personal address."""
    return {"name": domain, "domain": domain, "website": f"https://{domain}",
            "plz": "30161", "quelle": "maps",
            "offers_automation_services": "no",
            "entscheider": [{"name": "Anna Alt", "vorname": "Anna",
                             "nachname": "Alt", "rolle": "Inhaberin",
                             "email": f"anna@{domain}",
                             "status": "mail_geprueft",
                             "quelle": "impressum"}],
            **rest}


@pytest.fixture
def daten(tmp_path):
    _write(tmp_path / "laeufe/leadquellen/sammlung-a/firmen.json", [
        _firma("ja.de", profil_passt=True, profil_typ="IT-Dienstleister"),
        _firma("nein.de", profil_passt=False,
               profil_typ="Softwarehersteller",
               profil_grund="Verkauft eigene Software"),
        _firma("unbekannt.de"),                    # never judged
        _firma("neubewertet.de", profil_passt=True,
               profil_typ="IT-Dienstleister"),
    ])
    # The later collection judges one company again, this time "no".
    _write(tmp_path / "laeufe/leadquellen/sammlung-b/firmen.json", [
        {"name": "neubewertet.de", "domain": "neubewertet.de",
         "quelle": "overpass", "profil_passt": False,
         "profil_typ": "Sicherheit", "profil_grund": "Pentest-Anbieter"},
    ])
    _set_day(tmp_path / "laeufe/leadquellen/sammlung-a/firmen.json", 1)
    _set_day(tmp_path / "laeufe/leadquellen/sammlung-b/firmen.json", 2)
    return tmp_path


def _firmen(daten_dir):
    db = sqlite3.connect(daten_dir / DB_NAME)
    db.row_factory = sqlite3.Row
    return {r["kennung"]: r for r in db.execute("SELECT * FROM companies")}


def test_a_judged_company_still_passes(daten):
    bauen(str(daten))

    ja = _firmen(daten)["ja.de"]
    assert ja["it_profil"] == "yes"
    assert ja["campaign_eligible"] == 1
    assert ja["ineligibility_reason"] == ""


def test_a_company_outside_the_it_profile_never_enters_a_campaign(daten):
    bauen(str(daten))

    nein = _firmen(daten)["nein.de"]
    assert nein["it_profil"] == "no"
    assert nein["campaign_eligible"] == 0
    assert nein["ineligibility_reason"] == "it_profile_no"
    assert "eigene Software" in nein["it_profil_grund"]


def test_a_company_that_was_never_judged_is_blocked_not_guessed(daten):
    bauen(str(daten))

    offen = _firmen(daten)["unbekannt.de"]
    assert offen["it_profil"] == "not_checked"
    assert offen["campaign_eligible"] == 0
    assert offen["ineligibility_reason"] == "it_profile_not_checked"


def test_a_newer_judgement_replaces_an_older_one(daten):
    # "no" is the answer that must not be lost on the way: it is the one
    # that keeps a wrong company out.
    bauen(str(daten))

    neu = _firmen(daten)["neubewertet.de"]
    assert neu["it_profil"] == "no"
    assert neu["campaign_eligible"] == 0


# ---- Only IT folders judge the IT profile (16.12.2026) ----------------
#
# Until then the build took the judgement of whichever folder it read
# last - by name, not by time, and of any profile. In zone 30 the
# consultants' folder comes after the IT folder, and its "no" covered the
# IT "yes". On Oliver's page 195 of 1,336 companies were "ready" without
# an IT "yes", and 184 with one were missing.

def _build(tmp_path, folders):
    """folders: [(folder, day, firms)] - written, timed, built."""
    for folder, day, firms in folders:
        path = tmp_path / folder / "firmen.json"
        _write(path, firms)
        _set_day(path, day)
    bauen(str(tmp_path))
    return _firmen(tmp_path)


def test_a_judgement_of_another_profile_does_not_count_for_it(tmp_path):
    firmen = _build(tmp_path, [
        ("laeufe/leadquellen/zona30-hannover-2026-08-20", 1,
         [_firma("alt.de", profil_passt=True,
                 profil_typ="IT-Dienstleister")]),
        ("laeufe/leadquellen/zona30-ub-hannover-2026-10-02", 2,
         [_firma("alt.de", profil_passt=False,
                 profil_typ="IT-Dienstleister",
                 profil_grund="Kein Unternehmensberater")]),
    ])

    assert firmen["alt.de"]["it_profil"] == "yes"
    assert firmen["alt.de"]["campaign_eligible"] == 1


def test_a_firm_judged_only_by_another_profile_is_not_checked_for_it(
        tmp_path):
    firmen = _build(tmp_path, [
        ("laeufe/leadquellen/zona30-prozess-2026-10-15", 1,
         [_firma("berater.de", profil_passt=True,
                 profil_typ="Prozessberater")]),
    ])

    berater = firmen["berater.de"]
    assert berater["it_profil"] == "not_checked"
    assert berater["campaign_eligible"] == 0
    assert berater["ineligibility_reason"] == "it_profile_not_checked"


def test_the_newer_it_judgement_wins_by_time_not_by_name(tmp_path):
    """"overpass" comes after "herford" by name - but the Herford folder
    was judged again later, and its file is the newer one."""
    firmen = _build(tmp_path, [
        ("laeufe/leadquellen/zona32-overpass-2026-08-21", 1,
         [_firma("neu.de", profil_passt=True,
                 profil_typ="IT-Dienstleister")]),
        ("laeufe/leadquellen/zona32-herford-2026-08-21", 2,
         [_firma("neu.de", profil_passt=False,
                 profil_typ="Softwarehersteller",
                 profil_grund="Verkauft eigene Software")]),
    ])

    assert firmen["neu.de"]["it_profil"] == "no"
    assert "eigene Software" in firmen["neu.de"]["it_profil_grund"]


def test_a_newer_collection_judgement_beats_an_older_campaign_run(tmp_path):
    """A campaign run's folder names no other profile, so its judgement
    counts for IT, as test_master_db.py's run does (AP-221). Until
    16.12.2026 it always won, being read after the collections; now the
    newer judgement wins, whichever kind of folder holds it."""
    firmen = _build(tmp_path, [
        ("laeufe/kampagne-x/20260819-120000", 1,
         [_firma("lauf.de", profil_passt=True,
                 profil_typ="IT-Dienstleister")]),
        ("laeufe/leadquellen/zona30-hannover-2026-08-20", 2,
         [_firma("lauf.de", profil_passt=False,
                 profil_typ="Softwarehersteller",
                 profil_grund="Verkauft eigene Software")]),
    ])

    assert firmen["lauf.de"]["it_profil"] == "no"
    assert firmen["lauf.de"]["campaign_eligible"] == 0
