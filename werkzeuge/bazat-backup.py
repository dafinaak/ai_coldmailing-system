#!/usr/bin/env python3
"""stamm.db und historie.db sichern - lokal und auf den Server.

    .venv/bin/python werkzeuge/bazat-backup.py
    .venv/bin/python werkzeuge/bazat-backup.py --vetem-lokal   # nicht hochladen

Diese zwei Dateien sind die einzigen im Projekt, die sich nicht wieder
herstellen lassen. AGENTS.md sagt es fuer stamm.db ausdruecklich:
"stamm.db duhet të ketë kopje ruajtjeje. Kjo nuk është zgjedhje."

Am 03.11.2026 lagen beide NUR auf Dafinas Mac - auf dem Server
(/opt/coldmailing/daten) stand keine von ihnen, und die drei lokalen
Kopien lagen auf derselben Platte wie das Original. Faellt die Platte
aus, fallen sie mit.

Was dieses Werkzeug zusagt:

- **Die Kopie wird nachgerechnet, nicht nur angelegt.** VACUUM INTO statt
  cp (eine SQLite-Datei, die gerade geschrieben wird, ergibt kopiert eine
  kaputte), danach integrity_check auf der KOPIE und ein Vergleich Tabelle
  fuer Tabelle gegen die Quelle. Stimmt etwas nicht, bricht der Lauf ab.
- **Nach dem Hochladen wird die Summe auf dem Server geprueft.** Eine
  Datei, die unterwegs abgeschnitten wurde, gilt nicht als Sicherung.
- **Auf dem Server landet sie in /opt/coldmailing/backups, NICHT in
  daten/.** In daten/ liest das laufende Interface; eine Datei, die dort
  neu auftaucht, koennte sein Verhalten aendern. Eine Sicherung darf
  nichts anfassen, was laeuft.
- **Alte Sicherungen werden nicht geloescht.** Loeschen ist nicht
  umkehrbar und darum Dafinas Entscheidung, nicht die eines Skripts. Das
  Werkzeug sagt nur, wie viele daliegen.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.db_backup import BackupFehler, sichern  # noqa: E402

BAZAT = ("stamm.db", "historie.db")
LOKAL = PROJEKT / "daten/backup"
SERVER = "admin@178.104.175.42"
SERVER_DOSJE = "/opt/coldmailing/backups"
VETEM_LOKAL = "--vetem-lokal" in sys.argv[1:]


def ne_server(*argumente, hyrja=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", SERVER,
         *argumente],
        capture_output=True, text=True, input=hyrja, timeout=300)


def main() -> int:
    stempel = datetime.now().strftime("%Y%m%d-%H%M")
    gatshme = []

    print("--- kopjet lokale (me kontroll) ---")
    for emri in BAZAT:
        burimi = PROJEKT / "daten" / emri
        if not burimi.exists():
            print(f"  {emri}: NUK EKZISTON - po kapercehet")
            continue
        kopja = LOKAL / f"{emri}.{stempel}"
        try:
            b = sichern(str(burimi), str(kopja))
        except BackupFehler as gabim:
            print(f"\nNDALIM: {emri} - {gabim}")
            return 1
        rreshtat = ", ".join(f"{t} {n}" for t, n in sorted(b["tabellen"].items()))
        print(f"  {emri:<14} {b['bytes']:>9} bajt | {rreshtat}")
        print(f"  {'':<14} sha256 {b['summe'][:16]}... | integritet "
              f"{b['integritaet']}")
        gatshme.append((kopja, b["summe"]))

    if not gatshme:
        print("\nNDALIM: asnje baze per ruajtje")
        return 1

    if VETEM_LOKAL:
        print(f"\n--vetem-lokal: {len(gatshme)} kopje te {LOKAL}")
        print("KUJDES: rrijne ne te njejten disk si origjinali - "
              "pra nuk mbrojne nga humbja e diskut.")
        return 0

    print(f"\n--- te serveri ({SERVER_DOSJE}) ---")
    prova = ne_server(f"mkdir -p {SERVER_DOSJE} && echo ok")
    if prova.returncode != 0 or "ok" not in prova.stdout:
        print(f"NDALIM: dosja te serveri nuk u krijua.\n"
              f"        {(prova.stderr or prova.stdout).strip()[:200]}\n"
              f"        Kopjet lokale rrijne te {LOKAL}.")
        return 1

    for kopja, suma in gatshme:
        kopjuar = subprocess.run(
            ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20",
             str(kopja), f"{SERVER}:{SERVER_DOSJE}/"],
            capture_output=True, text=True, timeout=600)
        if kopjuar.returncode != 0:
            print(f"NDALIM: {kopja.name} nuk u kopjua.\n"
                  f"        {kopjuar.stderr.strip()[:200]}")
            return 1
        # Nachgerechnet DORT: eine Datei, die unterwegs abgeschnitten
        # wurde, sieht hier fertig aus.
        kontroll = ne_server(
            f"sha256sum {SERVER_DOSJE}/{kopja.name} 2>/dev/null || "
            f"shasum -a 256 {SERVER_DOSJE}/{kopja.name}")
        larg = (kontroll.stdout or "").split()[0] if kontroll.stdout else ""
        if larg != suma:
            print(f"NDALIM: {kopja.name} - summa te serveri nuk perputhet.\n"
                  f"        ketu {suma[:16]}... | atje {larg[:16] or '(pa dalje)'}...\n"
                  f"        Kopja atje NUK vlen si ruajtje.")
            return 1
        print(f"  {kopja.name}: u kopjua, summa perputhet")

    sa = ne_server(f"ls -1 {SERVER_DOSJE} | wc -l")
    print(f"\nGATI dhe i provuar: {len(gatshme)} kopje te serveri, "
          f"summat e kontrolluara atje.")
    print(f"  {SERVER_DOSJE} mban tash {(sa.stdout or '?').strip()} skedare "
          f"(asgje nuk u fshi).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
