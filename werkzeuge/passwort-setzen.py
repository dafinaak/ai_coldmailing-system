"""Set the password of an interface user.

Since 05.11.2026 (Phase 6, step 6c) the users live in Postgres
(betrieb.benutzer), before that in users.yaml. This tool writes through
pipeline.benutzer_speicher, so it changes the list the login really reads.

The list keeps bcrypt hashes only, so a forgotten password cannot be read
back - it can only be replaced. This tool writes a new hash with the same
CryptContext that web/auth.py uses to check it, so both always agree.

    python werkzeuge/passwort-setzen.py keti
    # asks for the password twice, without echoing it

Before anything is written the old list is kept - as users.yaml.bak-<date>
when the users are in the file, in memory when they are in Postgres - and
put back if the new hash does not verify: a wrong edit here locks everyone
out of the interface.
"""
from __future__ import annotations

import getpass
import shutil
import sys
from datetime import date
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import benutzer_speicher as speicher  # noqa: E402
from pipeline.env import lade_dotenv  # noqa: E402
from pipeline.orte import daten_dir, env_datei  # noqa: E402
from web.auth import _pwd_context  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    name = sys.argv[1]

    lade_dotenv(str(env_datei()))
    daten = daten_dir()
    try:
        nutzer = speicher.laden(daten)
    except speicher.NichtErreichbar as gabim:
        print(f"NDALIM: {gabim}")
        return 1
    treffer = [e for e in nutzer if e.get("name") == name]
    if not treffer:
        vorhanden = ", ".join(e.get("name", "?") for e in nutzer) or "asnje"
        print(f"Perdoruesi {name!r} nuk ekziston. Te lista jane: {vorhanden}")
        return 1

    if sys.stdin.isatty():
        passwort = getpass.getpass(f"Fjalekalimi i ri per {name}: ")
        if passwort != getpass.getpass("Edhe nje here: "):
            print("Nuk perputhen.")
            return 1
    else:
        # Pa terminal (p.sh. i nisur nga nje skript): lexohet nga stdin.
        passwort = sys.stdin.readline().rstrip("\n")
    if not passwort:
        print("Fjalekalim bosh - nuk vendoset.")
        return 1
    # Paralajmerim, jo ndalese: vendos njeriu, jo vegla.
    if len(passwort) < 10:
        print(f"KUJDES: {len(passwort)} shkronja - i shkurter. Interface-i "
              f"mund te nise fushata, prandaj ia vlen nje me i gjate kur "
              f"te dale jashte makines.")

    alt = [dict(e) for e in nutzer]
    kopje = None
    if speicher.ABLAGE == "datei":
        datei = daten / speicher.DATEINAME
        kopje = datei.with_name(f"{datei.name}.bak-{date.today().isoformat()}")
        if not kopje.exists():
            shutil.copy2(datei, kopje)

    treffer[0]["passwort_hash"] = _pwd_context.hash(passwort)
    speicher.speichern(daten, nutzer)

    # Prova: lexohet prapa nga e njejta ane qe e lexon hyrja, qe te mos
    # mbetet nje liste qe duket e rregullt po nuk hyn dot askush me te.
    eintrag = next(e for e in speicher.laden(daten) if e.get("name") == name)
    if not _pwd_context.verify(passwort, eintrag["passwort_hash"]):
        speicher.speichern(daten, alt)
        print("Prova deshtoi - lista u kthye si ishte.")
        return 1

    vend = f"Kopja e vjeter: {kopje.name}" if kopje else (
        "Lista rri te Postgres (betrieb.benutzer).")
    print(f"U vendos fjalekalimi i ri per {name}. {vend}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
