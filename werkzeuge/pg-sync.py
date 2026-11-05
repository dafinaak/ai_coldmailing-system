#!/usr/bin/env python3
"""Phase 5: master.db -> Postgres spiegeln, und zwar nachgerechnet.

    .venv/bin/python werkzeuge/pg-sync.py
    .venv/bin/python werkzeuge/pg-sync.py --nur-schauen   # nichts festschreiben

Die eine Regel dieses Werkzeugs: **festgeschrieben wird nur, was die
Gegenrechnung bestaetigt.** Erst laeuft der Sync in einer Transaktion,
dann vergleicht `pruefen()` beide Seiten - und nur wenn dabei nichts
fehlt, kommt das COMMIT. Stimmt etwas nicht, wird zurueckgerollt und
genannt, was es war.

Warum so umstaendlich: diese Projektwoche hat sechs Schritte gefunden,
die lautlos ein falsches Ergebnis geschrieben haben statt anzuhalten -
der Profil-Filter, der 3.105 ungeprueften Firmen "passt nicht" gab, ist
der teuerste davon. Ein Sync, der "fertig" meldet und Zeilen weggelassen
hat, waere der siebte und der gefaehrlichste: danach liest Oliver die
Luecke als Wahrheit.

Postgres starten, falls er nicht laeuft:
    docker compose --env-file .env -f deploy/docker-compose.postgres.yml up -d

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""

# ---------------------------------------------------------------------------
# SEIT DEM 05.11.2026 BRAUCHT DER LAUFENDE BETRIEB DIESES WERKZEUG NICHT
# MEHR (Phase 6, Schritt 4b): master_db.bauen() schreibt direkt nach
# Postgres, master.db wird nicht mehr geschrieben. Es gibt also nichts
# mehr zu spiegeln - dieses Werkzeug las master.db.
#
# Es bleibt stehen, weil es auf dem SERVER noch gebraucht wird: dort
# liegt eine alte master.db und ein leeres Postgres. Einmal spiegeln, und
# die Datenbank hat ihren Anfangsstand; danach baut der Zinxhir selbst
# dorthin.
#
# Geloescht wird es nicht von einem Skript - das ist Dafinas
# Entscheidung, wie bei kontakte.db, historie.db und stamm.db.
# ---------------------------------------------------------------------------

import os
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import pg_sync  # noqa: E402
from pipeline.env import lade_dotenv  # noqa: E402
from pipeline.orte import (  # noqa: E402
    daten_dir, env_datei, woher)
# Wo die Daten und die .env liegen, entscheidet pipeline/orte (seit dem
# 05.11.2026): hier der Projektordner, auf dem Server
# /opt/coldmailing/daten bzw. /opt/coldmailing/.env. Vorher griff dieses
# Werkzeug fest in den Code-Ordner und waere auf dem Server mitten im
# Umzug gescheitert.

DATEN = daten_dir()

NUR_SCHAUEN = "--nur-schauen" in sys.argv[1:]


def main() -> int:
    lade_dotenv(str(env_datei()))
    print(woher())
    url = os.environ.get("POSTGRES_SYNC_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        print("NDALIM: POSTGRES_SYNC_URL nuk rri te .env (shih .env.example)")
        return 2
    try:
        import psycopg
    except ImportError:
        print("NDALIM: psycopg mungon - pip install 'psycopg[binary]'")
        return 2

    master = DATEN / "daten/master.db"
    historie = DATEN / "daten/historie.db"
    # stamm.db steht hier nicht mehr: seit dem 03.11.2026 (Phase 6,
    # Schritt 3) liest der Sync die Identitaet aus Postgres, ueber
    # dieselbe Verbindung. Die Datei bleibt als geprueftes Original
    # liegen, wird aber von nichts mehr gelesen.
    if not master.exists():
        print(f"NDALIM: {master.name} mungon")
        return 2

    try:
        lidhja = psycopg.connect(url, connect_timeout=10)
    except Exception as gabim:          # noqa: BLE001
        print(f"NDALIM: Postgres-i nuk pergjigjet ({gabim}).\n"
              f"        Ngrite me: docker compose --env-file .env "
              f"-f deploy/docker-compose.postgres.yml up -d")
        return 2

    with lidhja:
        print(f"Skema: version {pg_sync.schema_version(lidhja)} "
              f"(duhet >= {pg_sync.BRAUCHT_VERSION})")
        print("--- shkrimi ---")
        try:
            bericht = pg_sync.sync(lidhja, str(master),
                                   str(historie) if historie.exists() else None)
        except pg_sync.SyncFehler as gabim:
            lidhja.rollback()
            print(f"\nNDALIM: {gabim}")
            return 1
        except Exception as gabim:      # noqa: BLE001
            lidhja.rollback()
            print(f"\nNDALIM: shkrimi deshtoi, asgje nuk u festgeschrieben.\n"
                  f"        {type(gabim).__name__}: {gabim}")
            return 1

        print("--- gegenrechnung ---")
        gjetje = pg_sync.pruefen(lidhja, str(master))
        for g in gjetje:
            print(f"  !! {g}")
        for z in bericht["gemeldet"][:20]:
            print(f"  shenim: {z}")
        if len(bericht["gemeldet"]) > 20:
            print(f"  ... edhe {len(bericht['gemeldet']) - 20} shenime")

        if gjetje:
            lidhja.rollback()
            print("\nNDALIM: gegenrechnung gjeti mospërputhje - asgje nuk u "
                  "festgeschrieben.\n        Baza rri si ishte.")
            return 1
        if NUR_SCHAUEN:
            lidhja.rollback()
            print("\n--nur-schauen: gegenrechnung e pastër, po asgje nuk u "
                  "festgeschrieben.")
            return 0

        lidhja.commit()
        print(f"\nGATI dhe i provuar: {bericht['firma']} firma, "
              f"{bericht['entscheider']} vendimmarres, "
              f"{bericht['firma_quelle']} burime"
              + (f", {bericht['zusammengelegt']} bashkime"
                 if bericht["zusammengelegt"] else "")
              + ". Gegenrechnung: pa mospërputhje.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
