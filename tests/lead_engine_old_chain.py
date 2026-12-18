"""Made-up rows of the old chain, shaped like the tables of its Postgres.

Used by the tests of lead_engine/history_import.py: kern.firma,
kern.firma_quelle, kern.entscheider, stamm.firma_uid, betrieb.sperrliste,
historie.opt_out - and a Dropcontact register filled by hand.

create_old_chain() writes such rows into a test database, in tables shaped
like the old ones (deploy/postgres/*.sql, without their roles and grants).
"""
from datetime import date, datetime, timezone
import json
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import history_import as hi
from pipeline.dropcontact_register import Register, person_key

BERLIN = ZoneInfo("Europe/Berlin")
BUILT = "2026-11-27T11:20:58"
A, B, C = "f-00000000000a", "f-00000000000b", "f-00000000000c"


def firm(uid, kennung, **more):
    """One row of kern.firma."""
    row = {
        "firma_uid": uid, "kennung": kennung, "name": "Alt GmbH",
        "domain": kennung, "website": f"https://www.{kennung.strip()}/",
        "strasse": "Weg 1", "plz": "30159", "ort": "Hannover",
        "bundesland": "Niedersachsen", "land": "Deutschland",
        "telefon": "0511 1", "email_allgemein": "", "sektor": "",
        "keywords": "", "beschreibung": "", "mitarbeiter": "",
        "ceo_owner": "", "offers_automation_services": "not_checked",
        "automation_check_reason": "", "automation_checked_at": "",
        "it_profil": "not_checked", "it_profil_grund": "",
        "campaign_eligible": False, "ineligibility_reason": "",
        "completeness": 50, "zusammengelegt_in": None,
        "created_at": datetime(2026, 11, 27, 10, 20, 58, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 11, 27, 10, 20, 58, tzinfo=timezone.utc),
        "last_enriched_at": "", "synced_at": None, "zuletzt_gebaut": BUILT}
    row.update(more)
    return row


def stamm(uid, kennung, created="2026-09-08T10:00:00"):
    return {"kennung": kennung, "firma_uid": uid, "angelegt_am": created}


def source(number, uid, provider, herkunft, felder,
           collected="2026-10-01T12:00:00"):
    """One row of kern.firma_quelle."""
    return {"id": number, "firma_uid": uid, "provider": provider,
            "herkunft": herkunft, "collected_at": collected,
            "felder": felder, "synced_at": None}


def person(number, uid, name, rolle="Geschäftsführer", email=""):
    """One row of kern.entscheider."""
    words = name.split()
    return {"id": number, "firma_uid": uid, "name": name,
            "vorname": words[-2] if len(words) > 1 else "",
            "nachname": words[-1], "rolle": rolle, "email": email,
            "email_art": "persoenlich" if email else "", "telefon": "",
            "linkedin": None, "quelle": "impressum",
            "status": "mail_geprueft" if email else "", "bereich": "",
            "created_at": datetime(2026, 11, 27, 10, 21, tzinfo=timezone.utc),
            "synced_at": None}


def blocked(number, domain="", email="", grund="", kommentar=""):
    """One row of betrieb.sperrliste."""
    return {"id": number, "domain": domain, "email": email, "grund": grund,
            "kommentar": kommentar, "legacy": False, "angelegt_am": None}


def old_chain(firms, sources=(), persons=(), blocklist=(), opt_outs=(),
              stamm_rows=None, aliases=()):
    return hi.OldChain(
        firms=list(firms),
        stamm=(stamm_rows if stamm_rows is not None
               else [stamm(f["firma_uid"], f["kennung"]) for f in firms]),
        aliases=list(aliases), sources=list(sources), persons=list(persons),
        blocklist=list(blocklist), opt_outs=list(opt_outs), fingerprint={})


def register(*answers, catch_all=()):
    """A Dropcontact register: (first, last, website, email, day) answers."""
    filled = Register()
    for first, last, website, email, day in answers:
        filled.add(person_key(first, last, website), date.fromisoformat(day),
                   email, f"zona33-dropcontact-{day}",
                   qualification="nominative@pro" if email else None)
    for domain, day in catch_all:
        filled.add_catch_all(domain, date.fromisoformat(day),
                             f"zona40-dropcontact-{day}")
    return filled


def opt_out(number, uid, email, kennung, day, weg="E-Mail"):
    """One row of historie.opt_out."""
    return {"id": number, "firma_uid": uid, "kennung": kennung,
            "email": email, "datum": day, "weg": weg, "notiz": "",
            "erfasst_am": None}


IT_FOLDER = "sammlung:zona30-hannover-2026-08-20"
UB_FOLDER = "sammlung:zona30-ub-hannover-2026-10-02"


def sample():
    """A small old chain with one case of every kind, and its register.

    A: a firm with a general address, a head with a checked address, a
       Prokurist, an IT judgment and a newer UB judgment, an automation
       check;
    B: a firm whose domain is catch-all, with an owner and an objection;
    C: a firm without a domain, known by its name.
    """
    old = old_chain(
        [firm(A, "alt.de", email_allgemein="Info@Alt.de",
              offers_automation_services="no",
              automation_check_reason="Kein Automatisierer",
              automation_checked_at="2026-10-05T09:00:00"),
         firm(B, "beta.de", name="Beta KG",
              offers_automation_services="uncertain"),
         firm(C, "gamma service", name="Gamma Service", domain="",
              website="")],
        sources=[
            source(1, A, "maps", IT_FOLDER,
                   {"domain": "alt.de", "name": "Alt GmbH", "plz": "30159",
                    "profil_passt": True, "profil_grund": "IT-Service"},
                   collected="2026-08-20T09:00:00"),
            source(2, A, "maps", UB_FOLDER,
                   {"domain": "alt.de", "name": "Alt GmbH", "plz": "30159",
                    "profil_passt": False},
                   collected="2026-10-02T09:00:00"),
            source(3, B, "overpass", IT_FOLDER,
                   {"domain": "beta.de", "name": "Beta KG", "plz": "30161"}),
            source(4, C, "mailcom", "mailcom:liste-2026-07",
                   {"name": "Gamma Service", "plz": "30163"})],
        persons=[person(1, A, "Dr. Anna Alt", email="Anna@Alt.de"),
                 person(2, A, "Paul Prokura", rolle="Prokurist",
                        email="paul@alt.de"),
                 person(3, B, "Bert Beta", rolle="Inhaber")],
        blocklist=[blocked(1, domain="konkurrent.de", grund="Konkurrent")],
        opt_outs=[opt_out(1, B, "bert@beta.de", "beta.de",
                          date(2026, 11, 2))])
    checked = register(("Anna", "Alt", "https://www.alt.de/", "anna@alt.de",
                        "2026-06-11"),
                       catch_all=[("beta.de", "2026-09-29")])
    return old, checked


OLD_SCHEMA = """
CREATE SCHEMA stamm;
CREATE SCHEMA kern;
CREATE SCHEMA betrieb;
CREATE SCHEMA historie;
CREATE TABLE stamm.firma_uid (
    kennung text PRIMARY KEY, firma_uid text NOT NULL,
    angelegt_am text NOT NULL);
CREATE TABLE stamm.alias (
    kennung text PRIMARY KEY, ziel text NOT NULL,
    notiz text NOT NULL DEFAULT '', gesetzt_am text NOT NULL);
CREATE TABLE kern.firma (
    firma_uid text PRIMARY KEY, kennung text NOT NULL, name text,
    domain text, website text, strasse text, plz text, ort text,
    bundesland text, land text, telefon text, email_allgemein text,
    sektor text, keywords text, beschreibung text, mitarbeiter text,
    ceo_owner text, offers_automation_services text,
    automation_check_reason text, automation_checked_at text,
    it_profil text, it_profil_grund text, campaign_eligible boolean,
    ineligibility_reason text, completeness integer,
    zusammengelegt_in text, created_at timestamptz, updated_at timestamptz,
    last_enriched_at text, synced_at timestamptz, zuletzt_gebaut text);
CREATE TABLE kern.firma_quelle (
    id bigint PRIMARY KEY,
    firma_uid text NOT NULL REFERENCES kern.firma (firma_uid),
    provider text, herkunft text, collected_at text, felder jsonb,
    synced_at timestamptz);
CREATE TABLE kern.entscheider (
    id bigint PRIMARY KEY,
    firma_uid text NOT NULL REFERENCES kern.firma (firma_uid),
    name text, vorname text, nachname text, rolle text, email text,
    email_art text, telefon text, linkedin text, quelle text, status text,
    bereich text, created_at timestamptz, synced_at timestamptz);
CREATE TABLE betrieb.sperrliste (
    id bigint PRIMARY KEY, domain text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '', grund text NOT NULL DEFAULT '',
    kommentar text NOT NULL DEFAULT '', legacy boolean NOT NULL DEFAULT false,
    angelegt_am timestamptz);
CREATE TABLE historie.opt_out (
    id bigint PRIMARY KEY, firma_uid text, kennung text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '', datum date NOT NULL, weg text,
    notiz text, erfasst_am timestamptz)
"""

OLD_TABLES = (("stamm.firma_uid", "stamm"), ("stamm.alias", "aliases"),
              ("kern.firma", "firms"), ("kern.firma_quelle", "sources"),
              ("kern.entscheider", "persons"),
              ("betrieb.sperrliste", "blocklist"),
              ("historie.opt_out", "opt_outs"))


def create_old_chain(url, old):
    """The old chain's tables in a test database, filled with these rows."""
    engine = sa.create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            for statement in OLD_SCHEMA.split(";"):
                connection.exec_driver_sql(statement)
            for table, name in OLD_TABLES:
                for row in getattr(old, name):
                    insert_old_row(connection, table, row)
    finally:
        engine.dispose()


def insert_old_row(connection, table, row):
    columns = list(row)
    values = ", ".join(f"CAST(:{column} AS jsonb)" if column == "felder"
                       else f":{column}" for column in columns)
    connection.execute(
        sa.text(f"INSERT INTO {table} ({', '.join(columns)}) "
                f"VALUES ({values})"),
        {column: json.dumps(value) if column == "felder" else value
         for column, value in row.items()})
