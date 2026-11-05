#!/usr/bin/env python3
"""Phase 6, Schritt 3: die Identitaet von stamm.db nach Postgres.

    .venv/bin/python werkzeuge/identiteti-ne-postgres.py --nur-schauen
    .venv/bin/python werkzeuge/identiteti-ne-postgres.py

Dafina, 03.11.2026: "master.db duhet ne postgres edhe kjo asnje gje sbon
me u rujt mo ne sqlite" - und dazu, von vorher: "ki kujdes qe mos me fail
projekti bone kadal hap pas hapi".

Die Firmen koennen nicht vor der Identitaet gehen: jede Firmenzeile
traegt eine `firma_uid`, und die kommt aus stamm.db. Darum zuerst dieser
Schritt.

Wie jeder Schritt dieser Reihe:

- **stamm.db wird NICHT geloescht.** Die Projektregel sagt ausdruecklich,
  dass diese Datei eine Sicherung haben MUSS - das ist keine Wahl. Sie
  bleibt als geprueftes Original liegen. Loeschen ist Dafinas
  Entscheidung, nicht die eines Skripts.
- **Festgeschrieben wird nur, was nachgerechnet ist.** Rollback und
  Fundstelle, wenn etwas nicht stimmt.
- **Ein zweiter Lauf schadet nicht** (ON CONFLICT DO NOTHING): eine
  kennung, die drueben schon steht, behaelt ihre Nummer UND ihr Datum.

## Die Gegenrechnung ist hier starker als sonst

Gemessen am 03.11.2026, vor dem Umzug: 44.825 Zeilen, **0 Aliase**, und
**0 Nummern, die sich nicht aus ihrer kennung nachrechnen lassen**.

Darum wird hier nicht nur Zeile gegen Zeile geprueft, sondern jede
Nummer zusaetzlich NEU BERECHNET und verglichen - eine Pruefung, die der
Datei gar nicht glauben muss. Nach der ersten von Hand gemachten
Zusammenlegung ginge das nie wieder: eine zusammengelegte Firma traegt
eine Nummer, die aus ihrer eigenen kennung nicht folgt. Genau deshalb
sagt die Projektregel, dass stamm.db eine Sicherung braucht.

Steht ein Alias in der Datei, wird diese zweite Pruefung fuer die
betroffenen Zeilen uebersprungen und das GEMELDET - nicht still
weggelassen.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
import sqlite3
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.env import lade_dotenv  # noqa: E402
from pipeline.orte import (  # noqa: E402
    daten_dir, env_datei, woher)
# Wo die Daten und die .env liegen, entscheidet pipeline/orte (seit dem
# 05.11.2026): hier der Projektordner, auf dem Server
# /opt/coldmailing/daten bzw. /opt/coldmailing/.env. Vorher griff dieses
# Werkzeug fest in den Code-Ordner und waere auf dem Server mitten im
# Umzug gescheitert.

DATEN = daten_dir()
from pipeline.stamm_db import _abgeleitet  # noqa: E402

NUR_SCHAUEN = "--nur-schauen" in sys.argv[1:]
BRAUCHT_VERSION = 7

UID_SPALTEN = ("kennung", "firma_uid", "angelegt_am")
ALIAS_SPALTEN = ("kennung", "ziel", "notiz", "gesetzt_am")


def _version(c) -> int:
    c.execute("SELECT COALESCE(MAX(version), 0) FROM public.schema_version")
    return c.fetchone()[0]


def main() -> int:
    quelle = DATEN / "daten" / "stamm.db"
    if not quelle.exists():
        print(f"NDALIM: {quelle} nuk ekziston")
        return 2
    lade_dotenv(str(env_datei()))
    print(woher())
    import os
    url = os.environ.get("POSTGRES_SYNC_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        print("NDALIM: POSTGRES_SYNC_URL nuk rri te .env")
        return 2
    try:
        import psycopg
    except ImportError:
        print("NDALIM: psycopg mungon - pip install 'psycopg[binary]'")
        return 2

    sq = sqlite3.connect(f"file:{quelle}?mode=ro", uri=True)
    sq.row_factory = sqlite3.Row
    try:
        uid_zeilen = [tuple(z[s] for s in UID_SPALTEN)
                      for z in sq.execute(
                          f"SELECT {', '.join(UID_SPALTEN)} FROM firma_uid")]
        alias_zeilen = [tuple(z[s] for s in ALIAS_SPALTEN)
                        for z in sq.execute(
                            f"SELECT {', '.join(ALIAS_SPALTEN)} FROM alias")]
    finally:
        sq.close()

    print(f"stamm.db: {len(uid_zeilen)} numra, {len(alias_zeilen)} bashkime")

    # Die zweite, unabhaengige Pruefung - nur dort moeglich, wo keine
    # Zusammenlegung im Weg steht.
    mit_alias = {a[0] for a in alias_zeilen}
    nachrechenbar = [(k, u) for k, u, _ in uid_zeilen if k not in mit_alias]
    falsch = [(k, u) for k, u in nachrechenbar if _abgeleitet(k) != u]
    print(f"  prej tyre te llogaritshem prape: {len(nachrechenbar)}")
    if mit_alias:
        print(f"  KUJDES: {len(mit_alias)} kennung me bashkim me dore - "
              f"numrat e tyre NUK llogaritshen prape, ruhet vetem kopja")
    if falsch:
        print(f"NDALIM: {len(falsch)} numra te stamm.db nuk pajtohen me "
              f"formulen, edhe pse nuk kane bashkim. Kjo duhet shikuar me "
              f"dore para zhvendosjes:")
        for k, u in falsch[:10]:
            print(f"   {k!r}: {u} != {_abgeleitet(k)}")
        return 1

    db = psycopg.connect(url)
    try:
        with db.cursor() as c:
            version = _version(c)
            print(f"Skema: version {version} (duhet >= {BRAUCHT_VERSION})")
            if version < BRAUCHT_VERSION:
                print(f"NDALIM: mungon migrimi "
                      f"deploy/postgres/07-stamm.sql")
                return 2

            c.executemany(
                f"INSERT INTO stamm.firma_uid ({', '.join(UID_SPALTEN)}) "
                f"VALUES (%s,%s,%s) ON CONFLICT (kennung) DO NOTHING",
                uid_zeilen)
            if alias_zeilen:
                c.executemany(
                    f"INSERT INTO stamm.alias ({', '.join(ALIAS_SPALTEN)}) "
                    f"VALUES (%s,%s,%s,%s) ON CONFLICT (kennung) DO NOTHING",
                    alias_zeilen)

            # ---------------------------------------------- Gegenrechnung
            c.execute(f"SELECT {', '.join(UID_SPALTEN)} FROM stamm.firma_uid")
            drueben_uid = {z[0]: tuple(z) for z in c.fetchall()}
            c.execute(f"SELECT {', '.join(ALIAS_SPALTEN)} FROM stamm.alias")
            drueben_alias = {z[0]: tuple(z) for z in c.fetchall()}

            gjetje = []
            for zeile in uid_zeilen:
                da = drueben_uid.get(zeile[0])
                if da is None:
                    gjetje.append(f"numri mungon: {zeile[0]!r}")
                elif da != zeile:
                    gjetje.append(f"numri ndryshon: {zeile[0]!r} "
                                  f"{zeile} != {da}")
            for zeile in alias_zeilen:
                da = drueben_alias.get(zeile[0])
                if da is None:
                    gjetje.append(f"bashkimi mungon: {zeile[0]!r}")
                elif da != zeile:
                    gjetje.append(f"bashkimi ndryshon: {zeile[0]!r}")

            # Und noch einmal die Formel, diesmal gegen das, was in
            # Postgres angekommen ist. Eine Pruefung, die weder der Datei
            # noch dem Schreiben glaubt.
            for kennung, uid, _ in uid_zeilen:
                if kennung in mit_alias:
                    continue
                da = drueben_uid.get(kennung)
                if da and da[1] != _abgeleitet(kennung):
                    gjetje.append(f"numri te Postgres nuk pajtohet me "
                                  f"formulen: {kennung!r}")

            print(f"--- gegenrechnung ---")
            print(f"  te Postgres: {len(drueben_uid)} numra, "
                  f"{len(drueben_alias)} bashkime")
            if gjetje:
                db.rollback()
                print(f"NDALIM: {len(gjetje)} mospërputhje, u kthye mbrapsht:")
                for g in gjetje[:20]:
                    print(f"   {g}")
                return 1
            print("  pa mospërputhje")

            if NUR_SCHAUEN:
                db.rollback()
                print("--nur-schauen: asgje nuk u festgeschrieben.")
                return 0
            db.commit()
    finally:
        db.close()

    print()
    print("U zhvendos. stamm.db rri e paprekur si origjinal i provuar.")
    print("Fshirja e saj eshte vendim i Dafines, jo i skriptit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
