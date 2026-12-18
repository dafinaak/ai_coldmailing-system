"""Phase 2: reading the old chain, writing the planned rows into the Lead
Engine database, and the run around it (lead_engine/history_import.py).

The tests that need a database skip without the database server of the
Lead Engine (werkzeuge/lead-engine-stack.sh up db). They never touch the
real databases: the Lead Engine side is a test database of its own, and the
old chain is made up in another one, in tables shaped like the old Postgres
(tests/lead_engine_old_chain.py).
"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import stat

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import history_import as hi
from pipeline import dropcontact_register
from tests.lead_engine_db import (  # noqa: F401
    empty_database, empty_the_tables, migrated_database)
from tests.lead_engine_old_chain import (A, B, BERLIN, C, create_old_chain,
                                         register, sample, source)

OTHER = "f-0000000000ff"
TABLES = ("company", "source_record", "person", "email", "domain_mail",
          "profile_result", "suppression_list")


# ---------------------------------------------------------------- helpers

@pytest.fixture
def target(migrated_database):
    """The Lead Engine test database, every table empty."""
    empty_the_tables(migrated_database)
    return migrated_database


@pytest.fixture
def old_db(empty_database):
    """A made-up old chain (sample()) in a test database of its own."""
    old, _ = sample()
    create_old_chain(empty_database, old)
    return empty_database


def _engine(url):
    return sa.create_engine(url, poolclass=NullPool)


def rows(url, sql, **params):
    engine = _engine(url)
    try:
        with engine.connect() as connection:
            return [tuple(row) for row in connection.execute(sa.text(sql),
                                                             params)]
    finally:
        engine.dispose()


def execute(url, sql, **params):
    engine = _engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(sa.text(sql), params)
    finally:
        engine.dispose()


def write(url, plan):
    """One import's writing, in one transaction of its own, as run() does."""
    engine = _engine(url)
    try:
        with engine.begin() as connection:
            run_id = connection.scalar(sa.text(
                "INSERT INTO discovery_run (source) VALUES (:source) "
                "RETURNING id"), {"source": hi.RUN_SOURCE})
        with engine.begin() as connection:
            return hi.write(connection, plan, run_id)
    finally:
        engine.dispose()


def snapshot(url):
    """Every row of every table the import writes, as it is now."""
    return {table: rows(url, f"SELECT * FROM {table} ORDER BY 1")
            for table in TABLES}


def counted(written):
    return {table: (counts["inserted"], counts["updated"])
            for table, counts in written.items()}


def nothing_in(url, tables=TABLES):
    return all(rows(url, f"SELECT count(*) FROM {table}") == [(0,)]
               for table in tables)


# ---------------------------------------------------------------- writing

def test_write_puts_every_planned_row_into_the_database(target):
    old, checked = sample()
    plan = hi.plan(old, checked, oliver=["gestrichen.de"])

    written = write(target, plan)

    assert {table: counts["inserted"] for table, counts
            in written.items()} == plan.report["planned"]
    assert rows(target, "SELECT firma_uid, kennung, domain, trading_name "
                        "FROM company ORDER BY 1") == [
        (A, "alt.de", "alt.de", "Alt GmbH"),
        (B, "beta.de", "beta.de", "Beta KG"),
        (C, "gamma service", None, "Gamma Service")]
    # The checked address keeps the day of its real check and belongs to
    # its person; the general one belongs to the firm only.
    assert rows(target, """
        SELECT e.address, e.kind, e.status, e.last_check, p.full_name
        FROM email e LEFT JOIN person p ON p.id = e.person_id
        ORDER BY 1""") == [
        ("anna@alt.de", "personal", "valid",
         datetime(2026, 6, 11, tzinfo=BERLIN), "Dr. Anna Alt"),
        ("info@alt.de", "generic", "unchecked", None, None)]
    # Persons and addresses point at the history record of their firm.
    for table in ("person", "email"):
        assert rows(target, f"""
            SELECT count(*) FROM {table} t
            JOIN source_record s ON s.id = t.source_record_id
            WHERE s.source = 'history' AND s.source_id = t.firma_uid""") \
            == [(2,)]
    assert rows(target, "SELECT domain, catch_all, last_probe "
                        "FROM domain_mail") == [
        ("beta.de", True, datetime(2026, 9, 29, tzinfo=BERLIN))]
    assert rows(target, "SELECT firma_uid, profile, result, method "
                        "FROM profile_result ORDER BY 1, 2") == [
        (A, "it", "yes", "history"),
        (A, "not_automation_provider", "yes", "history"),
        (A, "unternehmensberater", "no", "history"),
        (B, "not_automation_provider", "unsure", "history")]
    assert len(rows(target, "SELECT * FROM suppression_list")) == 5
    # Every record carries the run that brought it.
    assert rows(target, "SELECT count(DISTINCT discovery_run_id), count(*) "
                        "FROM source_record") == [(1, 7)]


def test_a_second_write_of_the_same_plan_changes_nothing(target):
    old, checked = sample()
    plan = hi.plan(old, checked, oliver=["gestrichen.de"])
    write(target, plan)
    before = snapshot(target)

    again = write(target, plan)

    assert counted(again) == {table: (0, 0)
                              for table in plan.report["planned"]}
    assert snapshot(target) == before


def test_a_company_keeps_what_another_job_wrote_and_gets_its_empty_fields(
        target):
    # Another job saw A before the old chain did, and B only after it.
    execute(target, """
        INSERT INTO company (firma_uid, kennung, domain, trading_name, phone,
                             first_seen, last_seen)
        VALUES (:a, 'alt.de', 'alt.de', 'Alt Neu GmbH', NULL,
                '2026-07-01T00:00:00+02:00', '2026-12-10T00:00:00+01:00'),
               (:b, 'beta.de', 'beta.de', NULL, NULL,
                '2026-12-01T00:00:00+01:00', '2026-12-02T00:00:00+01:00')""",
            a=A, b=B)
    old, checked = sample()

    written = write(target, hi.plan(old, checked))

    assert rows(target, "SELECT firma_uid, trading_name, phone, street, "
                        "first_seen, last_seen FROM company "
                        "WHERE firma_uid IN (:a, :b) ORDER BY 1",
                a=A, b=B) == [
        (A, "Alt Neu GmbH", "0511 1", "Weg 1",
         datetime(2026, 7, 1, tzinfo=BERLIN),
         datetime(2026, 12, 10, tzinfo=BERLIN)),
        # B: first seen when stamm gave it its id, 08.09.2026.
        (B, "Beta KG", "0511 1", "Weg 1",
         datetime(2026, 9, 8, 10, 0, tzinfo=BERLIN),
         datetime(2026, 12, 2, tzinfo=BERLIN))]
    assert written["companies"] == {"inserted": 1, "updated": 2,
                                    "untouched": 0}


def test_rows_another_job_wrote_are_left_alone(target):
    execute(target, "INSERT INTO company (firma_uid, kennung, domain) "
                    "VALUES (:uid, 'alt.de', 'alt.de')", uid=A)
    execute(target, "INSERT INTO source_record (source, source_id, firma_uid)"
                    " VALUES ('website', 'https://alt.de/impressum', :uid)",
            uid=A)
    execute(target, """
        INSERT INTO person (firma_uid, full_name, name_key, role, role_group,
                            found_on)
        VALUES (:uid, 'Anna Alt', 'anna alt', 'Inhaberin', 'owner',
                'impressum')""", uid=A)
    execute(target, """
        INSERT INTO email (address, person_id, firma_uid, kind, origin,
                           status, source_record_id)
        SELECT 'anna@alt.de', p.id, :uid, 'personal', 'published',
               'unchecked', s.id
        FROM person p, source_record s
        WHERE p.name_key = 'anna alt' AND s.source = 'website'""", uid=A)
    # Judged by another method - even before the old chain judged it.
    execute(target, """
        INSERT INTO profile_result (firma_uid, profile, result, method,
                                    checked_at)
        VALUES (:uid, 'it', 'no', 'ai', '2026-08-01T10:00:00+02:00')""",
            uid=A)
    execute(target, "INSERT INTO suppression_list (kind, value, reason, "
                    "source) VALUES ('domain', 'konkurrent.de', 'Von Hand', "
                    "'betrieb.sperrliste')")
    old, checked = sample()

    written = write(target, hi.plan(old, checked))

    assert rows(target, "SELECT role, role_group, found_on FROM person "
                        "WHERE name_key = 'anna alt'") == [
        ("Inhaberin", "owner", "impressum")]
    assert rows(target, "SELECT origin, status, last_check FROM email "
                        "WHERE address = 'anna@alt.de'") == [
        ("published", "unchecked", None)]
    assert rows(target, "SELECT result, method FROM profile_result "
                        "WHERE firma_uid = :uid AND profile = 'it'",
                uid=A) == [("no", "ai")]
    assert rows(target, "SELECT reason FROM suppression_list "
                        "WHERE value = 'konkurrent.de'") == [("Von Hand",)]
    for table in ("persons", "emails", "profiles", "suppressions"):
        assert written[table]["untouched"] == 1, table


def test_a_record_with_the_same_key_from_another_job_is_left_alone(target):
    key = "sammlung:zona30-hannover-2026-08-20|alt.de"
    execute(target, "INSERT INTO company (firma_uid, kennung) "
                    "VALUES (:uid, 'alt.de')", uid=A)
    execute(target, """
        INSERT INTO source_record (source, source_id, firma_uid, raw)
        VALUES ('maps', :key, :uid, '{"written": "by another job"}')""",
            key=key, uid=A)
    old, checked = sample()

    written = write(target, hi.plan(old, checked))

    assert rows(target, "SELECT raw, discovery_run_id FROM source_record "
                        "WHERE source = 'maps' AND source_id = :key",
                key=key) == [({"written": "by another job"}, None)]
    assert written["sources"]["untouched"] == 1


def test_newer_old_data_updates_the_rows_the_import_wrote(target):
    old, checked = sample()
    write(target, hi.plan(old, checked))
    # A new build of the old chain: another role, a newer judgment, and
    # Dropcontact checked the address again.
    old.firms[0]["zuletzt_gebaut"] = "2026-12-10T08:00:00"
    old.persons[0]["rolle"] = "Geschäftsführerin"
    old.sources.append(source(
        5, A, "maps", "sammlung:zona30-hannover-2026-12-05",
        {"domain": "alt.de", "profil_passt": False},
        collected="2026-12-05T09:00:00"))
    newer = register(("Anna", "Alt", "https://www.alt.de/", "anna@alt.de",
                      "2026-12-01"), catch_all=[("beta.de", "2026-09-29")])

    written = write(target, hi.plan(old, newer))

    assert rows(target, "SELECT role FROM person "
                        "WHERE name_key = 'anna alt'") == [
        ("Geschäftsführerin",)]
    assert rows(target, "SELECT last_check FROM email "
                        "WHERE address = 'anna@alt.de'") == [
        (datetime(2026, 12, 1, tzinfo=BERLIN),)]
    assert rows(target, "SELECT result, checked_at FROM profile_result "
                        "WHERE firma_uid = :uid AND profile = 'it'",
                uid=A) == [("no", datetime(2026, 12, 5, 9, 0,
                                           tzinfo=BERLIN))]
    assert rows(target, "SELECT last_seen FROM company "
                        "WHERE firma_uid = :uid", uid=A) == [
        (datetime(2026, 12, 5, 9, 0, tzinfo=BERLIN),)]
    assert written["sources"]["inserted"] == 1


def test_a_newer_check_is_never_replaced_by_an_older_one(target):
    old, checked = sample()
    plan = hi.plan(old, checked)
    write(target, plan)
    # Later the Lead Engine checks again, and judges again.
    execute(target, """
        UPDATE email SET status = 'invalid', checked_by = 'reacher',
                         method = NULL,
                         last_check = '2026-12-14T10:00:00+01:00'
        WHERE address = 'anna@alt.de'""")
    execute(target, """
        UPDATE profile_result SET result = 'no',
                                  checked_at = '2026-12-14T10:00:00+01:00'
        WHERE firma_uid = :uid AND profile = 'it'""", uid=A)

    written = write(target, plan)

    assert rows(target, "SELECT status, checked_by FROM email "
                        "WHERE address = 'anna@alt.de'") == [
        ("invalid", "reacher")]
    assert rows(target, "SELECT result FROM profile_result "
                        "WHERE firma_uid = :uid AND profile = 'it'",
                uid=A) == [("no",)]
    assert written["emails"]["updated"] == 0
    assert written["profiles"]["updated"] == 0


def test_a_catch_all_finding_replaces_only_an_older_one(target):
    execute(target, """
        INSERT INTO domain_mail (domain, catch_all, last_probe)
        VALUES ('beta.de', false, '2026-12-01T00:00:00+01:00'),
               ('alt.de', NULL, NULL)""")
    old, _ = sample()
    found = register(catch_all=[("beta.de", "2026-09-29"),
                                ("alt.de", "2026-10-01")])

    write(target, hi.plan(old, found))

    assert rows(target, "SELECT domain, catch_all, last_probe "
                        "FROM domain_mail ORDER BY 1") == [
        ("alt.de", True, datetime(2026, 10, 1, tzinfo=BERLIN)),
        ("beta.de", False, datetime(2026, 12, 1, tzinfo=BERLIN))]


@pytest.mark.parametrize("existing, why", [
    ({"firma_uid": OTHER, "kennung": "alt-andere", "domain": "alt.de"},
     "domain"),
    ({"firma_uid": OTHER, "kennung": "alt.de", "domain": None}, "kennung"),
    ({"firma_uid": A, "kennung": "alt-andere", "domain": None}, "kennung"),
])
def test_a_firm_another_company_stands_in_the_way_of_is_refused(
        target, existing, why):
    execute(target, "INSERT INTO company (firma_uid, kennung, domain) "
                    "VALUES (:firma_uid, :kennung, :domain)", **existing)
    old, checked = sample()

    with pytest.raises(hi.ImportRefused, match=why):
        write(target, hi.plan(old, checked))

    assert rows(target, "SELECT count(*) FROM company") == [(1,)]


def test_a_plan_that_holds_a_key_twice_is_refused(target):
    old, checked = sample()
    plan = hi.plan(old, checked)
    plan.emails.append(dict(plan.emails[0]))

    with pytest.raises(hi.ImportRefused, match="twice"):
        write(target, plan)

    assert nothing_in(target)


# -------------------------------------------------------------- the check

def _check(url, plan):
    engine = _engine(url)
    try:
        with engine.connect() as connection:
            hi.check(connection, plan)
    finally:
        engine.dispose()


def test_the_check_passes_when_every_planned_row_is_there(target):
    old, checked = sample()
    plan = hi.plan(old, checked, oliver=["gestrichen.de"])
    write(target, plan)

    _check(target, plan)


EXTRA = {
    "companies": {"firma_uid": OTHER},
    "sources": {"source": "maps", "source_id": "nirgends|x.de"},
    "persons": {"firma_uid": A, "name_key": "niemand da"},
    "emails": {"address": "niemand@alt.de"},
    "domains": {"domain": "nirgends.de"},
    "profiles": {"firma_uid": A, "profile": "prozess", "profile_version": 1},
    "suppressions": {"kind": "domain", "value": "nirgends.de",
                     "source": "manual"},
}


@pytest.mark.parametrize("table", sorted(EXTRA))
def test_the_check_refuses_when_a_planned_row_is_missing(target, table):
    old, checked = sample()
    plan = hi.plan(old, checked)
    write(target, plan)
    getattr(plan, table).append(EXTRA[table])

    with pytest.raises(hi.ImportRefused, match=f"1 of {table}"):
        _check(target, plan)


# ------------------------------------------------------ reading the old chain

def test_read_old_gives_the_old_tables_as_they_are(old_db):
    old, _ = sample()

    read = hi.read_old(old_db)

    keys = {"firms": "firma_uid", "stamm": "kennung", "aliases": "kennung"}
    for name in ("firms", "stamm", "aliases", "sources", "persons",
                 "blocklist", "opt_outs"):
        key = keys.get(name, "id")
        assert sorted(getattr(read, name), key=lambda row: row[key]) == \
            sorted(getattr(old, name), key=lambda row: row[key]), name


def test_the_fingerprint_sees_a_change_in_any_old_table(old_db):
    first = hi.read_old(old_db).fingerprint
    assert hi.old_fingerprint(old_db) == first

    execute(old_db, "UPDATE kern.entscheider SET rolle = 'Inhaber' "
                    "WHERE id = 1")

    changed = hi.old_fingerprint(old_db)
    assert {table for table in first
            if changed[table] != first[table]} == {"kern.entscheider"}
    assert changed["kern.entscheider"]["rows"] == \
        first["kern.entscheider"]["rows"]


def test_the_old_chain_is_read_with_its_read_only_role():
    url = hi.old_chain_url(environ={
        "POSTGRES_READ_URL":
            "postgresql://coldmail_read:geheim@127.0.0.1:5433/coldmail"},
        env_file=None)

    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.host, url.port, url.database) == (
        "coldmail_read", "127.0.0.1", 5433, "coldmail")
    assert "geheim" not in str(url)


def test_a_role_that_may_write_is_refused():
    with pytest.raises(hi.ImportRefused, match="coldmail_read"):
        hi.old_chain_url(environ={
            "POSTGRES_READ_URL":
                "postgresql://coldmail:geheim@127.0.0.1:5433/coldmail"},
            env_file=None)


def test_only_the_read_url_is_taken_from_the_env_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "POSTGRES_URL=postgresql://coldmail:w@127.0.0.1:5433/coldmail\n"
        "POSTGRES_READ_URL='postgresql://coldmail_read:r@127.0.0.1:5433/"
        "coldmail'\n", encoding="utf-8")
    assert hi.old_chain_url(environ={}, env_file=env_file).username == \
        "coldmail_read"

    env_file.write_text(
        "POSTGRES_URL=postgresql://coldmail:w@127.0.0.1:5433/coldmail\n",
        encoding="utf-8")
    with pytest.raises(hi.ImportRefused, match="POSTGRES_READ_URL"):
        hi.old_chain_url(environ={}, env_file=env_file)


# ------------------------------------------------------------- the files

def test_register_files_are_the_files_the_register_reads(tmp_path,
                                                         monkeypatch):
    laeufe = tmp_path / "laeufe"
    paid = laeufe / "leadquellen" / "zona33-dropcontact-20261001-1200"
    read_by_the_register = {
        paid / "request-id.json": {"zeit": "2026-10-01T12:00:00",
                                   "gesendet": []},
        paid / "request-id-2.json": {"gesendet": []},
        paid / "ergebnisse.json": [],
        paid / "paid-not-sendable.json": [],
        laeufe / "vrapime" / "zona40" / "zwischenstand.json": {"adressen": {}},
        laeufe / "kampagnen" / "lauf-2026-10-01" / "leads.json": []}
    not_read = {
        laeufe / "leadquellen" / "plr-30-31" / "leads.json": [],
        laeufe / "zona33-hannover" / "firmen.json": []}
    for path, content in {**read_by_the_register, **not_read}.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    read = set()
    original = dropcontact_register._read_json
    monkeypatch.setattr(dropcontact_register, "_read_json",
                        lambda path: read.add(Path(path)) or original(path))

    dropcontact_register.load_register(tmp_path)

    assert {path for path in read if path.is_file()} == \
        set(read_by_the_register)
    assert set(hi.register_files(tmp_path)) == set(read_by_the_register)


def test_fingerprint_files_sees_every_changed_byte(tmp_path):
    one, two, gone = (tmp_path / "a.json", tmp_path / "b.json",
                      tmp_path / "gone.json")
    one.write_text("[1]", encoding="utf-8")
    two.write_text("[2]", encoding="utf-8")
    first = hi.fingerprint_files([one, two, gone])

    two.write_text("[3]", encoding="utf-8")

    second = hi.fingerprint_files([one, two, gone])
    assert first[str(one)] == second[str(one)] == \
        hashlib.sha256(b"[1]").hexdigest()
    assert first[str(two)] != second[str(two)]
    assert first[str(gone)] == second[str(gone)] == "missing"


def test_olivers_list_is_one_domain_per_line_without_comments(tmp_path):
    path = tmp_path / "gesperrt-oliver.txt"
    path.write_text("# Von Oliver gestrichene Firmen\n#\n"
                    "Michael-Wessel.de   # von Oliver genannt\n\n"
                    " zwei.de\nzwei.de\n", encoding="utf-8")

    assert hi.read_oliver(path) == ["michael-wessel.de", "zwei.de"]


def test_without_olivers_list_the_import_stops(tmp_path):
    with pytest.raises(hi.ImportRefused, match="Oliver"):
        hi.read_oliver(tmp_path / "gesperrt-oliver.txt")


def test_master_db_is_read_without_being_changed(tmp_path):
    # The real project folder has spaces in its name.
    folder = tmp_path / "mit leerzeichen"
    folder.mkdir()
    path = folder / "master.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE companies "
                       "(id INTEGER PRIMARY KEY, firma_uid TEXT)")
    connection.executemany("INSERT INTO companies (firma_uid) VALUES (?)",
                           [(A,), (B,)])
    connection.commit()
    connection.close()
    before = path.read_bytes()

    assert sorted(hi.read_master_uids(path)) == [A, B]
    assert path.read_bytes() == before
    assert sorted(p.name for p in folder.iterdir()) == ["master.db"]
    assert hi.read_master_uids(folder / "missing.db") is None


# ---------------------------------------------------------------- the run

@pytest.fixture
def project(tmp_path):
    """A project folder with the files the import reads."""
    oliver = tmp_path / hi.OLIVER_FILE
    oliver.parent.mkdir(parents=True)
    oliver.write_text("# Von Oliver gestrichen\ngestrichen.de\n",
                      encoding="utf-8")
    paid = (tmp_path / "laeufe" / "leadquellen"
            / "zona33-dropcontact-20260611-1200")
    paid.mkdir(parents=True)
    (paid / "request-id.json").write_text(json.dumps(
        {"zeit": "2026-06-11T12:00:00", "gesendet": []}), encoding="utf-8")
    (paid / "ergebnisse.json").write_text(json.dumps([
        {"website": "https://www.alt.de/",
         "leads": [{"first_name": "Anna", "last_name": "Alt",
                    "email": "anna@alt.de"}]}]), encoding="utf-8")
    (paid / "paid-not-sendable.json").write_text(json.dumps([
        {"website": "https://beta.de", "email": "x@beta.de",
         "qualification": "catch-all@pro", "zeit": "2026-09-29T10:00:00"}]),
        encoding="utf-8")
    master = tmp_path / hi.MASTER_DB
    master.parent.mkdir(parents=True)
    connection = sqlite3.connect(master)
    connection.execute("CREATE TABLE companies (firma_uid TEXT)")
    connection.executemany("INSERT INTO companies VALUES (?)",
                           [(A,), (B,), (C,)])
    connection.commit()
    connection.close()
    (tmp_path / hi.STAMM_DB).write_bytes(b"stamm")
    return tmp_path


PLANNED = {"companies": 3, "sources": 7, "persons": 2, "emails": 2,
           "domains": 1, "profiles": 4, "suppressions": 5}


def test_a_dry_run_reads_and_plans_but_writes_nothing(target, old_db,
                                                      project):
    report = hi.run(old_url=old_db, target_url=target, project_dir=project,
                    dry_run=True)

    assert report["planned"] == PLANNED
    # The register was read from its files.
    assert report["emails"]["personal_valid"] == 1
    assert report["master_db"] == {"firms": 3, "missing": 0}
    assert report["unchanged"] == {"old_chain": True, "files": True}
    assert nothing_in(target, (*TABLES, "discovery_run"))


def test_the_import_backs_up_first_then_writes_checks_and_records_the_run(
        target, old_db, project):
    seen = []

    def backup():
        seen.append(rows(target, "SELECT count(*) FROM company")[0][0])
        return {"dump": "lead_engine-test.dump", "tables": 14, "rows": 1}

    report = hi.run(old_url=old_db, target_url=target, project_dir=project,
                    make_backup=backup)

    assert seen == [0]                  # the backup came before any row
    assert {table: counts["inserted"] for table, counts
            in report["written"].items()} == PLANNED
    assert report["backup"]["dump"] == "lead_engine-test.dump"
    assert report["unchanged"] == {"old_chain": True, "files": True}
    ((status, source_name, counts, completed),) = rows(
        target, "SELECT status, source, counts, completed_at "
                "FROM discovery_run")
    assert (status, source_name) == ("done", hi.RUN_SOURCE)
    assert counts["planned"] == PLANNED
    assert counts["unchanged"] == {"old_chain": True, "files": True}
    assert completed is not None
    assert rows(target, "SELECT count(*) FROM source_record "
                        "WHERE discovery_run_id = :id",
                id=report["run_id"]) == [(7,)]


def test_without_a_backup_nothing_is_imported(target, old_db, project):
    def broken():
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError, match="disk full"):
        hi.run(old_url=old_db, target_url=target, project_dir=project,
               make_backup=broken)
    with pytest.raises(hi.ImportRefused, match="backup"):
        hi.run(old_url=old_db, target_url=target, project_dir=project)

    assert nothing_in(target, (*TABLES, "discovery_run"))


def test_a_failed_check_leaves_no_row_and_marks_the_run_failed(
        target, old_db, project, monkeypatch):
    def failing(connection, plan):
        raise hi.ImportRefused("check: 1 of emails missing")
    monkeypatch.setattr(hi, "check", failing)

    with pytest.raises(hi.ImportRefused):
        hi.run(old_url=old_db, target_url=target, project_dir=project,
               make_backup=lambda: {})

    assert nothing_in(target)
    ((status, errors, completed),) = rows(
        target, "SELECT status, errors, completed_at FROM discovery_run")
    assert status == "failed"
    assert "1 of emails missing" in errors[0]
    assert completed is not None


def test_a_proof_that_cannot_be_made_after_the_import_is_reported(
        target, old_db, project, monkeypatch):
    def unreachable(url):
        raise RuntimeError("the old database went away")
    monkeypatch.setattr(hi, "old_fingerprint", unreachable)

    report = hi.run(old_url=old_db, target_url=target, project_dir=project,
                    make_backup=lambda: {})

    # The import is in and checked; only the proof that the old data
    # stayed as it was is missing - and the report says so.
    assert "went away" in report["unchanged"]["error"]
    assert rows(target, "SELECT status FROM discovery_run") == [("done",)]
    assert rows(target, "SELECT count(*) FROM company") == [(3,)]


def test_a_second_run_changes_nothing(target, old_db, project):
    hi.run(old_url=old_db, target_url=target, project_dir=project,
           make_backup=lambda: {})
    before = snapshot(target)

    again = hi.run(old_url=old_db, target_url=target, project_dir=project,
                   make_backup=lambda: {})

    assert counted(again["written"]) == {table: (0, 0) for table in PLANNED}
    assert snapshot(target) == before
    assert rows(target, "SELECT status FROM discovery_run ORDER BY id") == [
        ("done",), ("done",)]


# ------------------------------------------------------------ the command

def test_the_command_writes_a_report_only_its_owner_can_read(tmp_path,
                                                            monkeypatch):
    asked = {}

    def fake_run(**kwargs):
        asked.update(kwargs)
        return {"dry_run": True, "planned": {"companies": 3}}
    monkeypatch.setattr(hi, "run", fake_run)
    monkeypatch.setattr(hi, "REPORTS", tmp_path)

    assert hi.main(["--dry-run"]) == 0

    (report,) = tmp_path.glob("dry-run-*.json")
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
    assert json.loads(report.read_text(encoding="utf-8"))["planned"] == {
        "companies": 3}
    assert asked["dry_run"] is True
    assert asked["make_backup"] is None


def test_the_command_backs_up_before_a_real_import(tmp_path, monkeypatch):
    asked = {}
    monkeypatch.setattr(hi, "run",
                        lambda **kwargs: asked.update(kwargs)
                        or {"dry_run": False})
    monkeypatch.setattr(hi, "REPORTS", tmp_path)

    assert hi.main([]) == 0

    assert asked["dry_run"] is False
    assert asked["make_backup"] is hi.backup_and_verify
    assert len(list(tmp_path.glob("import-*.json"))) == 1


def test_the_command_says_why_it_stopped(tmp_path, monkeypatch, capsys):
    def refused(**kwargs):
        raise hi.ImportRefused("stamm.alias holds 1 merge(s)")
    monkeypatch.setattr(hi, "run", refused)
    monkeypatch.setattr(hi, "REPORTS", tmp_path)

    assert hi.main([]) == 1

    assert "stamm.alias holds 1 merge(s)" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
