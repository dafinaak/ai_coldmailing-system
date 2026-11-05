#!/usr/bin/env python3
"""Phase 6, Schritt 6a: die Sperrliste von der YAML-Datei nach Postgres.

    .venv/bin/python werkzeuge/sperrliste-ne-postgres.py --nur-schauen
    .venv/bin/python werkzeuge/sperrliste-ne-postgres.py

Der Grund: pipeline/config.py baute die Sperrliste aus zwei Quellen -
`historie.opt_out` (seit 03.11.2026 in Postgres) und
`sperrliste-global.yaml` (eine Datei). Die Liste, an der haengt WEM NICHT
GESCHRIEBEN WIRD, lag damit in zwei Buechern. Der Riss ist bei Schritt 2
entstanden, als die Widerspruch-Haelfte umzog.

Wie jeder Schritt dieser Reihe:

- **sperrliste-global.yaml wird NICHT geloescht.** Sie bleibt als
  geprueftes Original liegen. Loeschen ist Dafinas Entscheidung.
- **Festgeschrieben wird nur, was nachgerechnet ist.** Nach dem
  Schreiben wird Eintrag fuer Eintrag verglichen - und zwar gegen die
  Form, die pipeline/config.py daraus macht, also gegen das, was der
  Versand wirklich sieht.
- **Ein zweiter Lauf schadet nicht**: gespeichert wird die ganze Liste,
  in einer Transaktion.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import sperrliste_speicher as speicher  # noqa: E402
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
BRAUCHT_VERSION = 9


def main() -> int:
    quelle = DATEN / speicher.DATEINAME
    if not quelle.exists():
        print(f"NDALIM: {speicher.DATEINAME} nuk ekziston")
        return 2
    lade_dotenv(str(env_datei()))
    print(woher())

    # Aus der DATEI lesen, ganz gleich was im Betrieb gilt.
    speicher.ABLAGE = speicher.DATEI
    aus_datei = speicher.laden(DATEN)
    print(f"{speicher.DATEINAME}: {len(aus_datei)} zera")
    for e in aus_datei:
        wert = e if isinstance(e, str) else (e.get("domain") or e.get("email"))
        art = "i vjeter" if isinstance(e, str) else (
            "domain" if e.get("domain") else "email")
        print(f"   {art:<9} {wert}")

    speicher.ABLAGE = speicher.POSTGRES
    try:
        import psycopg
        with psycopg.connect(speicher._url(), connect_timeout=10) as db, \
                db.cursor() as c:
            c.execute("SELECT COALESCE(MAX(version), 0) "
                      "FROM public.schema_version")
            version = c.fetchone()[0]
        print(f"Skema: version {version} (duhet >= {BRAUCHT_VERSION})")
        if version < BRAUCHT_VERSION:
            print("NDALIM: mungon migrimi deploy/postgres/09-sperrliste.sql")
            return 2
    except speicher.SperrlisteNichtErreichbar as gabim:
        print(f"NDALIM: {gabim}")
        return 2

    if NUR_SCHAUEN:
        drueben = speicher.laden(DATEN)
        print(f"--- gjendja tash te Postgres: {len(drueben)} zera ---")
        print("--nur-schauen: asgje nuk u shkrua.")
        return 0

    speicher.speichern(DATEN, aus_datei)

    # ------------------------------------------------- Gegenrechnung
    #
    # Verglichen wird nicht nur die rohe Liste, sondern auch das, was
    # pipeline/config.py daraus macht: das ist die Form, die der Versand
    # wirklich sieht. Stimmt die rohe Liste und die abgeleitete nicht,
    # waere der Umzug "erfolgreich" und der Schutz trotzdem anders.
    drueben = speicher.laden(DATEN)
    gjetje = []
    if drueben != aus_datei:
        gjetje.append(f"lista e papërpunuar ndryshon: {len(aus_datei)} "
                      f"kundrejt {len(drueben)}")
        for a, b in zip(aus_datei, drueben):
            if a != b:
                gjetje.append(f"   {a!r} != {b!r}")

    from pipeline.config import lade_globale_sperrlisten_eintraege

    speicher.ABLAGE = speicher.DATEI
    nga_datei = lade_globale_sperrlisten_eintraege(str(DATEN))
    speicher.ABLAGE = speicher.POSTGRES
    nga_pg = lade_globale_sperrlisten_eintraege(str(DATEN))
    if nga_datei != nga_pg:
        gjetje.append(f"lista e derivuar (ajo qe e shikon dergimi) "
                      f"ndryshon: {len(nga_datei)} kundrejt {len(nga_pg)}")
        for a, b in zip(nga_datei, nga_pg):
            if a != b:
                gjetje.append(f"   {a!r} != {b!r}")

    print()
    print("--- gegenrechnung ---")
    print(f"  te Postgres: {len(drueben)} zera")
    print(f"  lista e dergimit: {len(nga_pg)} zera "
          f"(prej tyre kundershtime: "
          f"{sum(1 for e in nga_pg if e.get('reason') == 'opt-out')})")
    if gjetje:
        print(f"NDALIM: {len(gjetje)} mospërputhje:")
        for g in gjetje[:20]:
            print(f"   {g}")
        return 1
    print("  pa mospërputhje")
    print()
    print(f"U zhvendos. {speicher.DATEINAME} rri e paprekur si origjinal.")
    print("Fshirja e saj eshte vendim i Dafines, jo i skriptit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
