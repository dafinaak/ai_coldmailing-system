"""Was von hier auf den Server geht - und was dort in Ruhe bleibt.

Phase 7 (06.11.2026). Dafina: "duhet ta besh qe cdo e dhene qe ruhen
lokalisht ne postgres te ruhet automatikisht edhe te serveri", und dazu
die Regel, die alles andere bestimmt:

    "te dhenat ne server nuk duhet prekur, vetem kto lokalisht
     shtohen atje"

## Eine Regel, und sie ist streng

**Nichts, was drueben steht, wird geaendert oder geloescht. Es kommt nur
dazu, was drueben fehlt.** Kein UPDATE, kein DELETE, kein TRUNCATE -
ueberall `ON CONFLICT DO NOTHING`.

Der Preis ist Dafina genannt worden, und sie hat ihn genommen: eine
Firma, die HIER besser wird (neue Adresse, neues Urteil), behaelt
DRUEBEN ihren alten Stand. Der Server wird vollstaendiger, nicht
aktueller.

Das ist auch der Grund, warum es hier keine Gruppe "ersetzen" mehr gibt.
Es gab sie bis zum 06.11.2026 mittags; die Entscheidung hat sie
abgeschafft.

## Die Kinder gehen mit ihrer Firma

`kern.entscheider` und `kern.firma_quelle` haben keinen eigenen
Schluessel. "Nur Neues einfuegen" hiesse bei ihnen gar nichts: dieselben
Entscheider kaemen bei jedem Lauf noch einmal dazu, und drueben wuechse
die Liste ins Unendliche - eine Zahl, die nur steigt, sieht nicht nach
Fehler aus.

Darum gehen sie NUR fuer Firmen mit, die in diesem Lauf tatsaechlich neu
angelegt wurden. Eine Firma, die drueben schon stand, behaelt ihre
Entscheider unveraendert - genau wie die Regel es sagt.

## Was gar nicht erst mitgeht

Zwei Gruppen, und sie bedeuten nicht dasselbe.

`NICHT_ANFASSEN` ist die Arbeit des Teams. Ein blindes "alles kopieren"
wuerde die zwei Team-Konten durch das eine hiesige ersetzen, und niemand
kaeme mehr in die Oberflaeche.

`BLEIBT_HIER` ist unser eigenes, nur ohne Verwendung drueben: das
Dropcontact-Guthaben (Dafina, 10.11.2026). Kopieren waere nicht
gefaehrlich, nur sinnlos.

## One exception, once: the judgement fix (Dafina, 17.12.2026)

The price of the rule above showed on 16.12.2026: the IT judgement here
had been mixed with the Prozess and UB judgements. It was fixed here on
16.12 and the base rebuilt on 17.12, but Oliver's page on the server
kept the old "gati": 195 firms ready without an IT "yes", 184 with an IT
"yes" missing. Dafina chose to fix the server once (path B):

- firms the server has take the judgement columns from here, nothing
  else: the IT judgement, "gati" and the automation judgement
  (JUDGEMENT_COLUMNS);
- people the server has (same firm, same name, any case) get their EMPTY
  fields filled ("Plotëso fushat bosh") - a field with a value is never
  overwritten: PERSON_FILL_COLUMNS;
- people a known firm is missing are added;
- sources a known firm is missing are added ("Shtoji burimet") - only
  when the server has no source from that provider and run for the
  firm: SOURCE_KEY. A source the server has stays as it is, even when
  the one here is newer (Dafina, 17.12.2026: "po vazhdo", "Shtoji edhe
  443");
- nothing is deleted.

Only `werkzeuge/ne-server.py --fix-judgements` does this. `anweisungen()`
is the ordinary sync and stays as it was: no UPDATE, ever. Plan and
proof: docs/plan-server-judgement-fix-2026-12-17.md.
"""
from __future__ import annotations

import csv
import io

# Alles, was hinuebergeht - und der Schluessel, an dem "gibt es drueben
# schon" erkannt wird. None heisst: kein Schluessel, siehe
# KINDER_NEUER_FIRMEN.
NUR_NEUE = {
    # Die Identitaet zuerst: alles andere zeigt darauf.
    "stamm.firma_uid": ("kennung",),
    "stamm.alias": ("kennung",),
    "kern.firma": ("firma_uid",),
    "kern.entscheider": None,
    "kern.firma_quelle": None,
    "betrieb.automation_urteil": ("kennung",),
    "betrieb.plz_bundesland": ("plz",),
    # Beide Seiten tragen ein, nichts geht verloren (Entscheidung
    # Dafina 06.11.2026). Der Preis: ein hier entfernter Eintrag kommt
    # von drueben zurueck - Entfernen muss auf beiden Seiten passieren.
    "betrieb.sperrliste": ("domain", "email"),
    # Ereignisse. Nur anhaengen, nie aendern - dieselbe Zusage wie in
    # den Rollenrechten (02-rollen.sh).
    "historie.kontakt": ("kennung", "person_email", "nummer"),
    "historie.uebergabe": ("kennung", "name", "datum"),
    "historie.opt_out": ("kennung", "email"),
    "betrieb.antwort_verbraucht": ("digest",),
}

# Ohne eigenen Schluessel - sie gehen nur mit einer NEU angelegten Firma
# mit, sonst wuerden sie sich bei jedem Lauf vervielfachen.
KINDER_NEUER_FIRMEN = ("kern.entscheider", "kern.firma_quelle")

# Unser eigenes, aber der Server hat keine Verwendung dafuer.
#
# Dafina, 10.11.2026: "credits ske nevoj me i rujt ne server". Das
# Guthaben-Buch ist Buchhaltung dieser Maschine - hier wird Dropcontact
# gefragt, hier wird gezahlt, hier fragt der Register
# (pipeline/dropcontact_register), ob jemand schon bezahlt ist. Drueben
# liest das niemand.
#
# Eigene Gruppe und nicht NICHT_ANFASSEN: die beiden heissen beide
# "geht nicht hinueber", aber aus entgegengesetzten Gruenden. Dort
# wuerde Kopieren fremde Arbeit zerstoeren; hier waere es nur
# ueberfluessig. Wer die zwei verwechselt, zieht den falschen Schluss,
# wenn er eine Tabelle einmal doch braucht.
#
# Was schon drueben liegt, bleibt liegen: 179 Zeilen, Stand 10.11.2026,
# ab jetzt eingefroren. Geloescht wird auf dem Server nichts
# (Entscheidung Dafina, 09.11.2026) - gelesen wird das Guthaben HIER.
BLEIBT_HIER = {"betrieb.dropcontact_guthaben"}

# Das gehoert dem Server. Wer das kopiert, loescht die Arbeit des Teams.
NICHT_ANFASSEN = {
    "betrieb.benutzer",       # die zwei Team-Konten
    "betrieb.kunde",          # die Kunden des Servers
    "betrieb.entwurf",
    "betrieb.lauf_zustand",   # Freigaben, Versand-Stand
    "crm.kontakt",            # echte Antworten, nur dort
    "public.schema_version",  # fuellen die initdb-Skripte selbst
}

# Die Tabelle, in der ein Lauf sich merkt, welche Firmen neu waren.
NEUE_FIRMEN = "neue_firmen_dieses_laufs"


def zwischenname(tabelle: str) -> str:
    """'historie.kontakt' -> 'historie__kontakt'.

    Die Zwischentabellen liegen alle in EINEM Schema, und dort waeren
    `historie.kontakt` und `crm.kontakt` beide nur "kontakt". Genau
    diese Namensgleichheit war am 06.11.2026 ein echter Fehler: die
    Regelsuche verglich auch Kurznamen, und damit galt `crm.kontakt` als
    uebertragbar - also waere die eine Tabelle, die dem Server gehoert,
    mitgegangen. Gefunden von einem Test, nicht vom Lesen.
    """
    return tabelle.replace(".", "__")


def regel(tabelle: str) -> str:
    """'neu' | 'hier' | 'nicht' - oder ein Fehler.

    NUR vollstaendige Namen (schema.tabelle). Kurznamen sind
    mehrdeutig, siehe zwischenname(); eine Verwechslung hier heisst,
    dass eine Tabelle in die falsche Gruppe faellt - und die falsche
    Gruppe ist hier fremde Daten auf dem Server.
    """
    if "." not in tabelle:
        raise ValueError(
            f"{tabelle!r} ist kein vollstaendiger Name. Erwartet wird "
            f"'schema.tabelle' - Kurznamen sind mehrdeutig "
            f"(historie.kontakt und crm.kontakt heissen beide 'kontakt').")
    if tabelle in NUR_NEUE:
        return "neu"
    if tabelle in BLEIBT_HIER:
        return "hier"
    if tabelle in NICHT_ANFASSEN:
        return "nicht"
    raise ValueError(
        f"Fuer {tabelle!r} gibt es keine Regel. Sie gehoert in eine der "
        f"drei Gruppen in pipeline/server_sync - BEVOR der Sync wieder "
        f"laeuft, nicht hinterher.")


def _spalten(db, schema: str, tabelle: str) -> list[str]:
    with db.cursor() as c:
        c.execute("""SELECT column_name FROM information_schema.columns
                     WHERE table_schema=%s AND table_name=%s
                     ORDER BY ordinal_position""", (schema, tabelle))
        return [r[0] for r in c.fetchall()]


def _liste(spalten) -> str:
    return ", ".join(f'"{s}"' for s in spalten)


def _nutzbare_spalten(db, tabelle: str, schema=None) -> list[str]:
    eigen, name = tabelle.split(".", 1)
    return [s for s in _spalten(db, schema or eigen, name)
            if s not in ("id", "synced_at")]


def anweisungen(db, zwischen_schema: str, tabellen, ziel=None) -> list[str]:
    """Die Befehle als TEXT - fuer den Weg ueber ssh + psql.

    Von hier gibt es keine Datenbankverbindung zum Server (der Port ist
    mit Absicht zu). Statt einen Tunnel zu verlangen, schickt das
    Werkzeug die Befehle durch dieselbe ssh-Verbindung, die es ohnehin
    aufbaut.

    Die Spaltenliste kommt von HIER. Das ist nur richtig, solange beide
    Seiten dieselbe Schema-Version haben - und genau das prueft
    werkzeuge/ne-server.py, bevor es etwas schickt.

    `ziel` ersetzt das Zielschema; nur fuer Proben, damit sie die echten
    Tabellen nicht anfassen.
    """
    def hin(tabelle: str) -> str:
        eigen, name = tabelle.split(".", 1)
        return f"{ziel or eigen}.{name}"

    raus = []
    hat_firmen = "kern.firma" in tabellen
    if hat_firmen:
        # Welche Firmen waren WIRKLICH neu: nur die bekommen ihre
        # Entscheider und Quellen mit. RETURNING liefert bei
        # ON CONFLICT DO NOTHING genau die eingefuegten Zeilen - also
        # die, die drueben noch gefehlt haben.
        spalten = _nutzbare_spalten(db, "kern.firma", ziel)
        liste = _liste(spalten)
        raus.append(
            f"CREATE TEMP TABLE {NEUE_FIRMEN} AS "
            f"WITH eingefuegt AS ("
            f"INSERT INTO {hin('kern.firma')} ({liste}) "
            f"SELECT {liste} FROM "
            f"{zwischen_schema}.{zwischenname('kern.firma')} "
            f"ON CONFLICT (firma_uid) DO NOTHING RETURNING firma_uid) "
            f"SELECT firma_uid FROM eingefuegt;")

    for tabelle in tabellen:
        welche = regel(tabelle)
        if welche == "nicht":
            raise ValueError(
                f"{tabelle!r} gehoert dem Server und wird nicht "
                f"uebertragen. Wer sie kopiert, loescht die Arbeit des "
                f"Teams.")
        if welche == "hier":
            raise ValueError(
                f"{tabelle!r} bleibt auf dieser Maschine - der Server "
                f"liest sie nicht. Siehe BLEIBT_HIER; soll sie doch "
                f"hinueber, braucht sie einen Schluessel in NUR_NEUE, "
                f"der ueber uebertragene Spalten geht.")
        if tabelle == "kern.firma":
            continue                     # oben schon, mit RETURNING
        quelle = f"{zwischen_schema}.{zwischenname(tabelle)}"
        liste = _liste(_nutzbare_spalten(db, tabelle, ziel))

        if tabelle in KINDER_NEUER_FIRMEN:
            if not hat_firmen:
                raise ValueError(
                    f"{tabelle} kann nicht ohne kern.firma uebertragen "
                    f"werden - sonst waere nicht bekannt, welche Firmen "
                    f"neu sind, und die Zeilen kaemen zu den alten dazu.")
            raus.append(
                f"INSERT INTO {hin(tabelle)} ({liste}) SELECT {liste} "
                f"FROM {quelle} WHERE firma_uid IN "
                f"(SELECT firma_uid FROM {NEUE_FIRMEN});")
            continue

        raus.append(f"INSERT INTO {hin(tabelle)} ({liste}) SELECT {liste} "
                    f"FROM {quelle} ON CONFLICT DO NOTHING;")
    return raus


def zu_uebertragen() -> list[str]:
    """Alle Tabellen, die gehen - in fester Reihenfolge.

    Die Reihenfolge ist nicht Geschmack: die Identitaet und kern.firma
    muessen vor allem stehen, was per Fremdschluessel auf sie zeigt.
    """
    zuerst = ["stamm.firma_uid", "stamm.alias", "kern.firma"]
    return zuerst + [t for t in NUR_NEUE if t not in zuerst]


def uebertragen(db, zwischen_schema: str, tabellen, ziel=None,
                fix_judgements=False) -> dict:
    """Dieselben Befehle gegen EINE Verbindung - fuer die Proben.

    fix_judgements=True runs the one-time fix after them, as
    werkzeuge/ne-server.py --fix-judgements does, and reports its row
    counts under the labels of judgement_fix_statements().
    """
    bericht = {}
    with db.cursor() as c:
        c.execute(f"DROP TABLE IF EXISTS {NEUE_FIRMEN}")
        for befehl in anweisungen(db, zwischen_schema, tabellen, ziel=ziel):
            c.execute(befehl)
            bericht[befehl.split()[0] + " " + befehl.split()[2]] = c.rowcount
        if fix_judgements:
            for name, befehl in judgement_fix_statements(
                    db, zwischen_schema, ziel=ziel):
                c.execute(befehl)
                bericht[name] = c.rowcount
    db.commit()
    return bericht


# ------------------------------------------------------------------------
# The one-time judgement fix (Dafina, 17.12.2026) - see the module text.

# The only columns of a firm the server has that the fix may change: the
# IT judgement, "gati", and the automation judgement. The automation
# judgement came in after the read of the real server on 17.12.2026: 2.254
# firms had an older one there, and 11 "gati" firms would have shown
# "uncertain" next to "gati" (Dafina: "Po, edhe automatizimin").
# last_enriched_at is the date of that check (pipeline/master_db.py).
JUDGEMENT_COLUMNS = ("it_profil", "it_profil_grund",
                     "campaign_eligible", "ineligibility_reason",
                     "offers_automation_services", "automation_check_reason",
                     "automation_checked_at", "last_enriched_at")

# The only fields of a person the server has that the fix may fill - and
# only where the server's field is empty.
PERSON_FILL_COLUMNS = ("email", "email_art", "status", "telefon", "linkedin")

# The server has a firm's source when it has one from the same provider
# and the same run (herkunft, e.g. "sammlung:zona33-bielefeld-2026-08-25").
# Then nothing is added: the row there stays as it is, even when the one
# here is newer (another date, refreshed fields). On the real server
# 30.677 rows were exactly that - comparing whole rows would have put a
# second copy next to each. A run the server lacks comes in, also from a
# provider it has: 609 rows of a provider it lacks, 443 of another run
# (UB 21.10 after Prozess 15.10). Dafina, 17.12.2026: "po vazhdo",
# "Shtoji edhe 443".
SOURCE_KEY = ("provider", "herkunft")


def _empty(ausdruck: str) -> str:
    # NULL and '' are the same "empty", here and in the count below.
    return "COALESCE(" + ausdruck + "::text, '') = ''"


def _has_value(ausdruck: str) -> str:
    return "COALESCE(" + ausdruck + "::text, '') <> ''"


def judgement_fix_statements(db, zwischen_schema: str,
                             ziel=None) -> list[tuple[str, str]]:
    """[(label, sql)] of the one-time fix, in the order they must run.

    They run AFTER anweisungen() in the same transaction. New firms and
    their people are in by then and already equal the values here, so
    none of the three statements touches them again.
    """
    def hin(tabelle: str) -> str:
        eigen, name = tabelle.split(".", 1)
        return f"{ziel or eigen}.{name}"

    firms_here = f"{zwischen_schema}.{zwischenname('kern.firma')}"
    people_here = f"{zwischen_schema}.{zwischenname('kern.entscheider')}"
    sources_here = f"{zwischen_schema}.{zwischenname('kern.firma_quelle')}"
    firms_there = hin("kern.firma")
    people_there = hin("kern.entscheider")
    sources_there = hin("kern.firma_quelle")

    set_judgements = ", ".join(f'"{s}" = h."{s}"' for s in JUDGEMENT_COLUMNS)
    differs = " OR ".join(
        "COALESCE(s.\"%s\"::text, '') <> COALESCE(h.\"%s\"::text, '')"
        % (s, s) for s in JUDGEMENT_COLUMNS)
    judgements = (
        f"UPDATE {firms_there} AS s SET {set_judgements} "
        f"FROM {firms_here} AS h "
        f"WHERE s.firma_uid = h.firma_uid AND ({differs});")

    # One row per firm and name from here: the first in rank order (id),
    # never a random one. The rebuild writes one row per name anyway.
    first_per_name = (
        f"(SELECT DISTINCT ON (firma_uid, lower(name)) * "
        f"FROM {people_here} WHERE COALESCE(name, '') <> '' "
        f"ORDER BY firma_uid, lower(name), id)")
    fill = ", ".join(
        '"%s" = CASE WHEN %s THEN h."%s" ELSE s."%s" END'
        % (s, _empty('s."%s"' % s), s, s) for s in PERSON_FILL_COLUMNS)
    gap = " OR ".join(
        "(%s AND %s)" % (_empty('s."%s"' % s), _has_value('h."%s"' % s))
        for s in PERSON_FILL_COLUMNS)
    people_filled = (
        f"UPDATE {people_there} AS s SET {fill} "
        f"FROM {first_per_name} AS h "
        f"WHERE s.firma_uid = h.firma_uid "
        f"AND lower(s.name) = lower(h.name) AND ({gap});")

    spalten = _liste(_nutzbare_spalten(db, "kern.entscheider", ziel))
    people_added = (
        f"INSERT INTO {people_there} ({spalten}) "
        f"SELECT {spalten} FROM {people_here} AS h "
        f"WHERE COALESCE(h.name, '') <> '' "
        f"AND h.firma_uid IN (SELECT firma_uid FROM {firms_there}) "
        f"AND NOT EXISTS (SELECT 1 FROM {people_there} AS s "
        f"WHERE s.firma_uid = h.firma_uid "
        f"AND lower(s.name) = lower(h.name)) "
        f"ORDER BY h.firma_uid, h.id;")

    same_source = " AND ".join(
        "COALESCE(s.\"%s\"::text, '') = COALESCE(h.\"%s\"::text, '')"
        % (s, s) for s in SOURCE_KEY)
    quell_spalten = _liste(_nutzbare_spalten(db, "kern.firma_quelle", ziel))
    sources_added = (
        f"INSERT INTO {sources_there} ({quell_spalten}) "
        f"SELECT {quell_spalten} FROM {sources_here} AS h "
        f"WHERE h.firma_uid IN (SELECT firma_uid FROM {firms_there}) "
        f"AND NOT EXISTS (SELECT 1 FROM {sources_there} AS s "
        f"WHERE s.firma_uid = h.firma_uid AND {same_source}) "
        f"ORDER BY h.firma_uid, h.id;")

    return [("judgements", judgements),
            ("person fields filled", people_filled),
            ("people added", people_added),
            ("sources added", sources_added)]


def preview_queries(firma_table: str, person_table: str,
                    source_table: str) -> tuple[str, str, str]:
    """(firms, people, sources) as COPY ... TO STDOUT, for the count
    before and after the fix. Read-only."""
    firms = ", ".join(("firma_uid",) + JUDGEMENT_COLUMNS)
    people = ", ".join(("firma_uid", "name") + PERSON_FILL_COLUMNS)
    sources = ", ".join(("firma_uid",) + SOURCE_KEY)
    return (f"COPY (SELECT {firms} FROM {firma_table} ORDER BY firma_uid) "
            f"TO STDOUT WITH (FORMAT csv, HEADER)",
            f"COPY (SELECT {people} FROM {person_table} "
            f"ORDER BY firma_uid, id) TO STDOUT WITH (FORMAT csv, HEADER)",
            f"COPY (SELECT {sources} FROM {source_table} "
            f"ORDER BY firma_uid, id) TO STDOUT WITH (FORMAT csv, HEADER)")


def read_csv(raw: bytes) -> list[dict]:
    """What COPY ... WITH (FORMAT csv, HEADER) wrote - NULL comes back as
    '', which is the same "empty" the SQL uses."""
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


def _text(wert) -> str:
    if wert is None:
        return ""
    if wert is True:
        return "t"
    if wert is False:
        return "f"
    return str(wert)


def judgement_fix_preview(here_firms, server_firms, here_people,
                          server_people, here_sources=(),
                          server_sources=()) -> dict:
    """What the fix would change on the server - by the same rules as the
    SQL, so the count Dafina approves is the count that changes.

    Rows as read_csv() returns them. People must come in id order, like
    preview_queries() reads them: the first row here wins for a name.
    """
    here = {r["firma_uid"]: r for r in here_firms}
    there = {r["firma_uid"]: r for r in server_firms}
    both = here.keys() & there.keys()

    def ready(row) -> bool:
        return _text(row.get("campaign_eligible")) == "t"

    column_changes = {s: 0 for s in JUDGEMENT_COLUMNS}
    firms_changed = gati_in = gati_out = 0
    for uid in both:
        changed = False
        for s in JUDGEMENT_COLUMNS:
            if _text(here[uid].get(s)) != _text(there[uid].get(s)):
                column_changes[s] += 1
                changed = True
        firms_changed += changed
        gati_in += ready(here[uid]) and not ready(there[uid])
        gati_out += ready(there[uid]) and not ready(here[uid])

    first_here = {}
    for p in here_people:
        name = _text(p.get("name"))
        if name:
            first_here.setdefault((p["firma_uid"], name.lower()), p)

    server_names = set()
    field_fills = {s: 0 for s in PERSON_FILL_COLUMNS}
    people_filled = status_kept = 0
    for p in server_people:
        name = _text(p.get("name"))
        if not name:
            continue
        key = (p["firma_uid"], name.lower())
        server_names.add(key)
        h = first_here.get(key)
        if h is None:
            continue
        fills = [s for s in PERSON_FILL_COLUMNS
                 if not _text(p.get(s)) and _text(h.get(s))]
        if not fills:
            continue
        people_filled += 1
        for s in fills:
            field_fills[s] += 1
        status = _text(p.get("status"))
        if "email" in fills and status and status != _text(h.get("status")):
            status_kept += 1

    people_added = 0
    firms_with_people_added = set()
    for p in here_people:
        name = _text(p.get("name"))
        if not name or p["firma_uid"] not in there:
            continue
        if (p["firma_uid"], name.lower()) in server_names:
            continue
        people_added += 1
        firms_with_people_added.add(p["firma_uid"])

    def source_row(r) -> tuple:
        return (r["firma_uid"],) + tuple(_text(r.get(s))
                                         for s in SOURCE_KEY)

    on_server = {source_row(r) for r in server_sources}
    sources_added = 0
    firms_with_sources_added = set()
    for r in here_sources:
        if r["firma_uid"] in there and source_row(r) not in on_server:
            sources_added += 1
            firms_with_sources_added.add(r["firma_uid"])

    return {
        "firms_on_both": len(both),
        "firms_only_here": len(here.keys() - there.keys()),
        "firms_only_server": len(there.keys() - here.keys()),
        "firms_changed": firms_changed,
        "column_changes": column_changes,
        "gati_in": gati_in,
        "gati_out": gati_out,
        "gati_now": sum(ready(r) for r in there.values()),
        "gati_after": (sum(ready(r) for r in here.values())
                       + sum(ready(there[u])
                             for u in there.keys() - here.keys())),
        "people_filled": people_filled,
        "field_fills": field_fills,
        "status_kept": status_kept,
        "people_added": people_added,
        "firms_with_people_added": len(firms_with_people_added),
        "sources_added": sources_added,
        "firms_with_sources_added": len(firms_with_sources_added),
    }
