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
"""
from __future__ import annotations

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


def uebertragen(db, zwischen_schema: str, tabellen, ziel=None) -> dict:
    """Dieselben Befehle gegen EINE Verbindung - fuer die Proben."""
    bericht = {}
    with db.cursor() as c:
        c.execute(f"DROP TABLE IF EXISTS {NEUE_FIRMEN}")
        for befehl in anweisungen(db, zwischen_schema, tabellen, ziel=ziel):
            c.execute(befehl)
            bericht[befehl.split()[0] + " " + befehl.split()[2]] = c.rowcount
    db.commit()
    return bericht
