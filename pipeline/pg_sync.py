"""Phase 5: der Spiegel von master.db nach Postgres.

`kern` ist laut Schema-Kommentar "Spiegel von master.db - jederzeit neu
baubar". Dieser Baustein zieht den Spiegel: Firmen, Entscheider, Quellen,
dazu die Zusammenlegungen aus stamm.db und, falls vorhanden, die Historie.

Drei Entscheidungen, die den Rest erklaeren:

**Firmen werden nie geloescht.** `historie.kontakt`, `.uebergabe` und
`.opt_out` zeigen mit ON DELETE RESTRICT auf `kern.firma`. Ein Sync, der
kern leerraeumt und neu fuellt, wuerde also mitten im Lauf an der ersten
Firma mit Historie scheitern - und die Historie ist das eine, was sich
nicht wieder herstellen laesst. Firmen kommen darum per UPSERT auf
`firma_uid`. Eine Firma, die aus master.db verschwindet, bleibt in
Postgres stehen; das ist Absicht und besser als ein Lauf, der abbricht.

**Entscheider und Quellen werden je Firma neu geschrieben.** Sie haben
keinen natuerlichen Schluessel (eine Person kann zweimal mit derselben
Mail dastehen), also gibt es nichts, worauf ein UPSERT greifen koennte.
Beide haengen mit ON DELETE CASCADE an der Firma und nichts zeigt auf
sie, darum ist loeschen-und-neu-schreiben hier gefahrlos - und es
spiegelt auch Loeschungen richtig.

**Die Spaltenliste wird aus SQLite GELESEN, nicht abgeschrieben.** Kommt
in master.db eine Spalte dazu, fuer die Postgres keinen Platz hat, bricht
der Lauf mit "column ... does not exist" ab. Das ist der Zweck: lieber ein
lauter Abbruch als ein Lauf, der "fertig" meldet und eine Spalte
weggelassen hat. Genau so ist am 23.09.2026 `it_profil` entstanden und
waere beim ersten Sync verloren gegangen.

Jeder Lauf wird GEGENGERECHNET: `pruefen()` vergleicht beide Seiten und
nennt, was nicht uebereinstimmt. Ein Lauf ohne diese Gegenrechnung gilt
nicht als fertig - "gezaehlt" ist hier der Beweis, nicht "gelaufen".

`sync()` committet NICHT. Der Aufrufer entscheidet, ob der Lauf gilt -
so kann ein Werkzeug erst gegenrechnen und dann festschreiben.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

# Ohne diese Schema-Version fehlen kern.firma die Spalten it_profil und
# it_profil_grund. Hineinschreiben wuerde dann stillschweigend ohne das
# Urteil passieren, an dem die Kampagnenfaehigkeit haengt.
BRAUCHT_VERSION = 3
MIGRATION = "deploy/postgres/04-it-profil.sql"

# master.db schreibt Zeitstempel als ISO-Text OHNE Zone ("2026-10-22T09:43:04"),
# gemeint ist deutsche Ortszeit. kern.firma.created_at/updated_at sind
# timestamptz. Wuerden die Strings einfach uebergeben, legte Postgres die
# TimeZone der Sitzung drunter (im Container UTC) und jeder Zeitstempel
# waere eine oder zwei Stunden daneben - lautlos. Darum wird hier in
# Python eine zonenbewusste Zeit gebaut, unabhaengig von der Sitzung.
ORTSZEIT = ZoneInfo("Europe/Berlin")
ZEITSPALTEN = ("created_at", "updated_at")
WAHRHEITSSPALTEN = ("campaign_eligible",)


class SyncFehler(RuntimeError):
    """Der Lauf haelt an, statt ein halbes Ergebnis zu schreiben."""


# --------------------------------------------------------------- die Schleuse

def schema_version(pg) -> int:
    with pg.cursor() as c:
        c.execute("SELECT MAX(version) FROM public.schema_version")
        zeile = c.fetchone()
    return (zeile[0] if zeile else 0) or 0


def version_pruefen(pg) -> None:
    """Haelt an, wenn dem Schema die Spalten dieses Syncs fehlen."""
    ist = schema_version(pg)
    if ist < BRAUCHT_VERSION:
        raise SyncFehler(
            f"Die Datenbank steht auf Schema-Version {ist}, der Sync braucht "
            f"{BRAUCHT_VERSION}. Ohne sie fehlen kern.firma die Spalten "
            f"it_profil und it_profil_grund, und das Urteil ginge verloren. "
            f"Einspielen mit: docker exec -i coldmail-postgres psql "
            f"-U coldmail -d coldmail < {MIGRATION}")


# ------------------------------------------------------------------ Werkzeuge

def _lesen(pfad: str) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _spalten(db, tabelle: str, ohne=()) -> list:
    return [r[1] for r in db.execute(f"PRAGMA table_info({tabelle})")
            if r[1] not in ohne]


def _wert(spalte: str, wert):
    """Einen SQLite-Wert so drehen, dass Postgres ihn richtig versteht."""
    if wert is None:
        return None
    if spalte in WAHRHEITSSPALTEN:
        return bool(wert)
    if spalte in ZEITSPALTEN and isinstance(wert, str):
        try:
            zeit = datetime.fromisoformat(wert)
        except ValueError:
            return wert       # unbekannte Form: Postgres soll sich beschweren
        return zeit if zeit.tzinfo else zeit.replace(tzinfo=ORTSZEIT)
    return wert


def _einfuegen(pg, tabelle: str, spalten, zeilen, konflikt: str = "") -> int:
    """Zeilen in Haeppchen schreiben. Gibt die Zahl der Zeilen zurueck."""
    if not zeilen:
        return 0
    namen = ", ".join(spalten)
    platz = ", ".join(["%s"] * len(spalten))
    sql = f"INSERT INTO {tabelle} ({namen}) VALUES ({platz}) {konflikt}"
    with pg.cursor() as c:
        for i in range(0, len(zeilen), 1000):
            c.executemany(sql, zeilen[i:i + 1000])
    return len(zeilen)


# ----------------------------------------------------------------- der Spiegel

def sync(pg, master: str, stamm: str, historie: str | None = None,
         log=print) -> dict:
    """master.db -> Postgres. Committet nicht; gibt den Bericht zurueck."""
    version_pruefen(pg)
    bericht = {"firma": 0, "entscheider": 0, "firma_quelle": 0,
               "zusammengelegt": 0, "kontakt": 0, "uebergabe": 0,
               "opt_out": 0, "ohne_uid": 0, "gemeldet": []}

    m = _lesen(master)
    try:
        # ---- 1. Firmen. zusammengelegt_in bleibt leer: der Zeiger geht auf
        # eine andere Firma, die es in diesem Durchgang noch nicht gibt.
        spalten = _spalten(m, "companies", ohne=("id",))
        zeilen, nach_uid = [], {}
        for z in m.execute(f"SELECT id, {', '.join(spalten)} FROM companies"):
            uid = z["firma_uid"]
            if not uid:
                bericht["ohne_uid"] += 1
                bericht["gemeldet"].append(
                    f"companies.id={z['id']} ({z['kennung']}) hat keine "
                    f"firma_uid - in Postgres gibt es keinen Platz dafuer")
                continue
            nach_uid[z["id"]] = uid
            zeilen.append(tuple(_wert(s, z[s]) for s in spalten))

        gesetzt = ", ".join(f"{s} = EXCLUDED.{s}"
                            for s in spalten if s != "firma_uid")
        bericht["firma"] = _einfuegen(
            pg, "kern.firma", spalten, zeilen,
            f"ON CONFLICT (firma_uid) DO UPDATE SET {gesetzt}, "
            f"synced_at = now()")
        log(f"  firma            {bericht['firma']:>7}")
        if bericht["ohne_uid"]:
            log(f"  OHNE UID         {bericht['ohne_uid']:>7} - siehe Bericht")

        # ---- 2. Entscheider und Quellen: je Firma neu schreiben.
        uids = list(nach_uid.values())
        for tabelle, ziel in (("decision_makers", "kern.entscheider"),
                              ("company_sources", "kern.firma_quelle")):
            quell_spalten = _spalten(m, tabelle, ohne=("id", "company_id"))
            ziel_spalten = ["firma_uid"] + quell_spalten
            zeilen = []
            for z in m.execute(
                    f"SELECT company_id, {', '.join(quell_spalten)} "
                    f"FROM {tabelle}"):
                uid = nach_uid.get(z["company_id"])
                if uid is None:
                    bericht["gemeldet"].append(
                        f"{tabelle}: company_id={z['company_id']} zeigt auf "
                        f"keine Firma mit uid - Zeile nicht uebertragen")
                    continue
                zeilen.append(tuple([uid] + [_wert(s, z[s])
                                             for s in quell_spalten]))
            if uids:
                with pg.cursor() as c:
                    c.execute(f"DELETE FROM {ziel} WHERE firma_uid = ANY(%s)",
                              (uids,))
            schluessel = ziel.split(".")[1]
            bericht[schluessel] = _einfuegen(pg, ziel, ziel_spalten, zeilen)
            log(f"  {schluessel:<16} {bericht[schluessel]:>7}")
    finally:
        m.close()

    # ---- 3. Zusammenlegungen, jetzt dass alle Firmen stehen.
    bericht["zusammengelegt"] = _zusammenlegungen(pg, stamm, bericht)
    if bericht["zusammengelegt"]:
        log(f"  zusammengelegt   {bericht['zusammengelegt']:>7}")

    # ---- 4. Historie: nur anhaengen, nie aendern.
    if historie:
        _historie(pg, historie, stamm, bericht, log)

    return bericht


def _zusammenlegungen(pg, stamm: str, bericht: dict) -> int:
    """stamm.db alias -> kern.firma.zusammengelegt_in."""
    st = _lesen(stamm)
    try:
        nach_uid = {r["kennung"]: r["firma_uid"]
                    for r in st.execute("SELECT kennung, firma_uid "
                                        "FROM firma_uid")}
        paare = []
        for r in st.execute("SELECT kennung, ziel FROM alias"):
            von, auf = nach_uid.get(r["kennung"]), nach_uid.get(r["ziel"])
            if not von or not auf:
                bericht["gemeldet"].append(
                    f"alias {r['kennung']} -> {r['ziel']}: eine der beiden "
                    f"Kennungen hat keine firma_uid")
                continue
            paare.append((auf, von))
    finally:
        st.close()
    if not paare:
        return 0
    with pg.cursor() as c:
        c.executemany("UPDATE kern.firma SET zusammengelegt_in = %s "
                      "WHERE firma_uid = %s", paare)
    return len(paare)


def _historie(pg, historie: str, stamm: str, bericht: dict, log) -> None:
    """Die Historie wird nur ergaenzt - Dafinas Regel, und die Rolle
    coldmail_sync darf dort auch nichts anderes.

    Die drei Tabellen haengen an `kennung`, Postgres an `firma_uid`. Eine
    Kennung ohne uid ist kein Grund zum Abbruch: historie.kontakt.firma_uid
    darf leer sein (eigener Test im Schema), die Zeile bleibt also
    erhalten - sie wird nur gemeldet.
    """
    st = _lesen(stamm)
    try:
        nach_uid = {r["kennung"]: r["firma_uid"]
                    for r in st.execute("SELECT kennung, firma_uid "
                                        "FROM firma_uid")}
    finally:
        st.close()

    h = _lesen(historie)
    try:
        for quelle, ziel, konflikt in (
                ("kontakt_versuch", "historie.kontakt",
                 "ON CONFLICT (firma_uid, person_email, nummer) DO NOTHING"),
                ("coldcaller_uebergabe", "historie.uebergabe",
                 "ON CONFLICT (firma_uid, name, datum) DO NOTHING"),
                ("opt_out", "historie.opt_out",
                 "ON CONFLICT (firma_uid, email) DO NOTHING")):
            spalten = _spalten(h, quelle, ohne=("id", "kennung", "erfasst_am"))
            ziel_spalten = ["firma_uid"] + spalten
            zeilen = []
            for z in h.execute(f"SELECT kennung, {', '.join(spalten)} "
                               f"FROM {quelle}"):
                uid = nach_uid.get(z["kennung"])
                if uid is None and z["kennung"]:
                    bericht["gemeldet"].append(
                        f"{quelle}: kennung {z['kennung']!r} hat keine "
                        f"firma_uid - Zeile ohne Firma uebertragen")
                zeilen.append(tuple([uid] + [_wert(s, z[s]) for s in spalten]))
            schluessel = ziel.split(".")[1]
            bericht[schluessel] = _einfuegen(pg, ziel, ziel_spalten, zeilen,
                                             konflikt)
            if bericht[schluessel]:
                log(f"  {schluessel:<16} {bericht[schluessel]:>7}")
    finally:
        h.close()


# ------------------------------------------------------------ die Gegenrechnung

def pruefen(pg, master: str, stamm: str) -> list:
    """Beide Seiten vergleichen. Leere Liste heisst: nichts fehlt.

    Verglichen wird, was in SQLite steht, gegen das, was in Postgres
    angekommen ist - je Tabelle die Zahl und bei den Firmen auch die
    fehlenden Kennungen selbst. Was in Postgres MEHR steht, ist kein
    Fehler: eine Firma, die aus master.db faellt, bleibt dort absichtlich
    stehen (sonst fiele die Historie mit ihr).
    """
    gjetje = []
    m = _lesen(master)
    try:
        uids = {r[0] for r in m.execute(
            "SELECT firma_uid FROM companies WHERE firma_uid IS NOT NULL "
            "AND firma_uid <> ''")}
        # Entscheider und Quellen je uid, damit eine Zahl nicht eine
        # fehlende und eine zusaetzliche Zeile gegeneinander aufhebt.
        erwartet = {}
        for tabelle, schluessel in (("decision_makers", "entscheider"),
                                    ("company_sources", "firma_quelle")):
            erwartet[schluessel] = {
                r[0]: r[1] for r in m.execute(
                    f"SELECT c.firma_uid, COUNT(*) FROM {tabelle} t "
                    f"JOIN companies c ON c.id = t.company_id "
                    f"WHERE c.firma_uid IS NOT NULL AND c.firma_uid <> '' "
                    f"GROUP BY 1")}
    finally:
        m.close()

    with pg.cursor() as c:
        c.execute("SELECT firma_uid FROM kern.firma WHERE firma_uid = ANY(%s)",
                  (list(uids),))
        da = {r[0] for r in c.fetchall()}
    fehlt = uids - da
    if fehlt:
        beispiele = ", ".join(sorted(fehlt)[:5])
        gjetje.append(f"kern.firma: {len(fehlt)} von {len(uids)} Firmen "
                      f"fehlen in Postgres (z.B. {beispiele})")

    for schluessel, je_uid in erwartet.items():
        with pg.cursor() as c:
            c.execute(f"SELECT firma_uid, COUNT(*) FROM kern.{schluessel} "
                      f"WHERE firma_uid = ANY(%s) GROUP BY 1",
                      (list(je_uid),))
            ist = dict(c.fetchall())
        schief = {u: (n, ist.get(u, 0)) for u, n in je_uid.items()
                  if ist.get(u, 0) != n}
        if schief:
            u, (soll, hat) = next(iter(sorted(schief.items())))
            gjetje.append(
                f"kern.{schluessel}: {len(schief)} Firmen haben nicht die "
                f"erwartete Zahl Zeilen (z.B. {u}: erwartet {soll}, da {hat})")
    return gjetje
