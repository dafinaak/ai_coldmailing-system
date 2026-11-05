#!/usr/bin/env python3
"""Phase 6, Schritt 1: die CRM-Kontakte von kontakte.db nach Postgres.

    .venv/bin/python werkzeuge/crm-ne-postgres.py
    .venv/bin/python werkzeuge/crm-ne-postgres.py --nur-schauen

Dafina, 03.11.2026: "postgras duhet me qene baza e vertet dhe atje duhet
me shku te dhenat" - dazu: "ki kujdes qe mos me fail projekti bone kadal
hap pas hapi". Das hier ist der erste und kleinste Schritt: eine Tabelle,
drei Zeilen.

Wie jeder Schritt dieser Reihe:

- **kontakte.db wird NICHT geloescht.** Sie bleibt als geprueftes
  Original liegen, bis Postgres sich bewiesen hat. Loeschen ist Dafinas
  Entscheidung, nicht die eines Skripts.
- **Festgeschrieben wird nur, was nachgerechnet ist.** Nach dem
  Schreiben wird Zeile fuer Zeile und Feld fuer Feld verglichen; stimmt
  etwas nicht, Rollback und die Stelle wird genannt.
- **Ein zweiter Lauf schadet nicht.** Eine Adresse, die drueben schon
  steht, wird nicht ueberschrieben (ON CONFLICT DO NOTHING) - dieselbe
  Regel wie beim Anlegen von Hand: je E-Mail genau ein Kontakt, nichts
  wird still ersetzt.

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
from web.crm_speicher_pg import SPALTEN  # noqa: E402

NUR_SCHAUEN = "--nur-schauen" in sys.argv[1:]
BRAUCHT_VERSION = 5


def main() -> int:
    quelle = DATEN / "kontakte.db"
    if not quelle.exists():
        print(f"NDALIM: {quelle.name} nuk ekziston")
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
        zeilen = [dict(z) for z in sq.execute(
            "SELECT " + ", ".join(SPALTEN) + " FROM kontakte ORDER BY email")]
    finally:
        sq.close()
    print(f"kontakte.db: {len(zeilen)} kontakte")
    if not zeilen:
        print("Asgje per zhvendosje.")
        return 0

    try:
        lidhja = psycopg.connect(url, connect_timeout=10)
    except Exception as gabim:          # noqa: BLE001
        print(f"NDALIM: Postgres-i nuk pergjigjet ({gabim}).\n"
              f"        Ngrite me: docker compose --env-file .env "
              f"-f deploy/docker-compose.postgres.yml up -d")
        return 2

    with lidhja:
        k = lidhja.cursor()
        k.execute("SELECT MAX(version) FROM public.schema_version")
        version = (k.fetchone() or [0])[0] or 0
        if version < BRAUCHT_VERSION:
            print(f"NDALIM: skema rri te versioni {version}, duhet "
                  f"{BRAUCHT_VERSION}.\n"
                  f"        Aplikoje: docker exec -i coldmail-postgres psql "
                  f"-U coldmail -d coldmail < deploy/postgres/05-crm.sql")
            return 1

        emrat = ", ".join(SPALTEN)
        platz = ", ".join(["%s"] * len(SPALTEN))
        k.executemany(
            f"INSERT INTO crm.kontakt ({emrat}) VALUES ({platz}) "
            f"ON CONFLICT (email) DO NOTHING",
            [tuple(z[s] for s in SPALTEN) for z in zeilen])
        print(f"u shkruan (ose ekzistonin): {len(zeilen)}")

        print("--- gegenrechnung: fushe per fushe ---")
        gjetje = []
        for z in zeilen:
            k.execute(f"SELECT {emrat} FROM crm.kontakt WHERE email = %s",
                      (z["email"],))
            atje = k.fetchone()
            if atje is None:
                gjetje.append(f"{z['email']}: nuk arriti fare")
                continue
            for i, s in enumerate(SPALTEN):
                if (z[s] or "") != (atje[i] or ""):
                    gjetje.append(
                        f"{z['email']} {s}: SQLite {z[s]!r} != Postgres "
                        f"{atje[i]!r}")
        for g in gjetje:
            print(f"  !! {g}")
        if gjetje:
            lidhja.rollback()
            print("\nNDALIM: mospërputhje - asgje nuk u festgeschrieben.")
            return 1
        if NUR_SCHAUEN:
            lidhja.rollback()
            print("\n--nur-schauen: e pastër, po asgje nuk u festgeschrieben.")
            return 0
        lidhja.commit()
        k.execute("SELECT count(*) FROM crm.kontakt")
        print(f"\nGATI dhe i provuar: {len(zeilen)} kontakte, te gjitha "
              f"fushat perputhen. crm.kontakt mban {k.fetchone()[0]}.")
        print("kontakte.db rri e paprekur si origjinal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
