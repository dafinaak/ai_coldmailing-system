#!/usr/bin/env python3
"""Phase 7: te dhenat e kesaj makine shkojne te serveri - vete.

    .venv/bin/python werkzeuge/ne-server.py --nur-shiko
    .venv/bin/python werkzeuge/ne-server.py

Dafina, 06.11.2026: "duhet ta besh qe cdo e dhene qe ruhen lokalisht ne
postgres te ruhet automatikisht edhe te serveri vet pa pas nevoj me shtu
na me tunel gjithmone".

## Pa tunel

Der Postgres-Port des Servers ist mit Absicht zu (nur 127.0.0.1 dort).
Statt einen Tunnel zu verlangen, baut dieses Werkzeug seine EIGENE
ssh-Verbindung auf, schiebt die Zeilen hindurch und schliesst sie
wieder. Niemand muss vorher etwas aufmachen, und nichts bleibt offen.

## Nicht alles geht hinueber

Zwei Datenbanken, nicht eine: hier laeuft der Zinxhir (Firmen,
Identitaet, Urteile), drueben liegt die Arbeit des Teams (Benutzer,
Kunden, Entwuerfe, CRM). Ein blindes "alles kopieren" wuerde die zwei
Team-Konten durch das eine hiesige ersetzen - und niemand kaeme mehr in
die Oberflaeche.

Welche Tabelle welche Regel hat, steht in pipeline/server_sync, mit
Tests daneben. Kurz, drei Gruppen:

    NUR NEUE       Firmen, Entscheider, Quellen, Identitaet, Urteile,
                   PLZ, Sperrliste, Historie, antwort_verbraucht
    BLEIBT HIER    Dropcontact-Guthaben - unsere Buchhaltung, drueben
                   liest sie niemand (Dafina, 10.11.2026)
    NICHT ANFASSEN Benutzer, Kunden, Entwuerfe, Lauf-Zustand, CRM -
                   die Arbeit des Teams

**Nichts, was drueben steht, wird geaendert oder geloescht** - es kommt
nur dazu, was dort fehlt (Entscheidung Dafina, 06.11.2026 nachmittags:
"te dhenat ne server nuk duhet prekur"). Bis mittags gab es eine Gruppe
"ersetzen"; die ist weg.

Der Preis, den sie kennt: eine Firma, die HIER besser wird, behaelt
drueben ihren alten Stand, und ein hier entfernter Sperrlisten-Eintrag
kommt von drueben zurueck - Entfernen muss auf beiden Seiten passieren.

## Der Weg

    1. beide Schema-Versionen vergleichen - ungleich heisst Abbruch
    2. hier ein Zwischenschema bauen (Kopie der zu sendenden Tabellen)
    3. es per pg_dump durch ssh schieben und drueben einspielen
    4. drueben nach den Regeln zusammenfuehren
    5. nachzaehlen
    6. Zwischenschema auf beiden Seiten weg

Bricht etwas in der Mitte ab, bleibt drueben hoechstens ein
Zwischenschema stehen - die echten Tabellen sind erst in Schritt 4 dran,
und der laeuft in EINER Transaktion.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import server_sync  # noqa: E402
from pipeline.orte import env_laden, woher  # noqa: E402

NUR_SHIKO = "--nur-shiko" in sys.argv[1:] or "--nur-schauen" in sys.argv[1:]

SERVER = os.environ.get("COLDMAIL_SERVER", "admin@178.104.175.42")
FERN_PSQL = ("sudo docker exec -i coldmail-postgres "
             "psql -U coldmail -d coldmail -v ON_ERROR_STOP=1 -q")
HIER_DOCKER = ["docker", "exec", "-i", "coldmail-postgres"]


def _hier_psql(sql: str) -> str:
    r = subprocess.run(
        HIER_DOCKER + ["psql", "-U", "coldmail", "-d", "coldmail",
                       "-v", "ON_ERROR_STOP=1", "-t", "-A", "-c", sql],
        capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"psql ketu deshtoi: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def _fern(befehl: str, eingabe: bytes | None = None) -> str:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", SERVER, befehl],
                       input=eingabe, capture_output=True)
    if r.returncode:
        raise RuntimeError(
            f"komanda te serveri deshtoi: "
            f"{r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout.decode("utf-8", "replace").strip()


def _fern_psql(sql: str) -> str:
    return _fern(f"{FERN_PSQL} -t -A -c {sql!r}")


def main() -> int:
    env_laden()
    print(woher())

    # ---- 1. Versionet
    hier_v = _hier_psql("select max(version) from public.schema_version")
    fern_v = _fern_psql("select max(version) from public.schema_version")
    print(f"Skema: ketu {hier_v}, te serveri {fern_v}")
    if hier_v != fern_v:
        print("NDALIM: versionet e skemes ndryshojne. Zbato migrimet te "
              "serveri (shih deploy/DEPLOY.md) para se te dergosh te dhena - "
              "kolonat e njeres ane nuk perkojne me te tjetres.")
        return 2

    tabellen = server_sync.zu_uebertragen()
    print(f"Tabela per dergim: {len(tabellen)}")

    # ---- 2. Zwischenschema hier
    zw = "zwischen_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    teile = [f"CREATE SCHEMA {zw};"]
    for t in tabellen:
        teile.append(f"CREATE TABLE {zw}.{server_sync.zwischenname(t)} "
                     f"AS SELECT * FROM {t};")
    _hier_psql(" ".join(teile))
    try:
        zahlen = {}
        for t in tabellen:
            n = _hier_psql(f"select count(*) from "
                           f"{zw}.{server_sync.zwischenname(t)}")
            zahlen[t] = int(n or 0)
            if zahlen[t]:
                print(f"  {t:<30} {zahlen[t]:>7}")

        if NUR_SHIKO:
            print("--nur-shiko: asgje nuk u dergua.")
            return 0

        # ---- 3. Durch ssh schieben
        dump = subprocess.run(
            HIER_DOCKER + ["pg_dump", "-U", "coldmail", "-d", "coldmail",
                           "-n", zw, "-Fc", "-Z9"],
            capture_output=True)
        if dump.returncode:
            raise RuntimeError(
                f"pg_dump deshtoi: {dump.stderr.decode()[:300]}")
        print(f"--- derguar: {len(dump.stdout) / 1_048_576:.1f} MB ---")
        _fern("sudo docker exec -i coldmail-postgres pg_restore "
              "-U coldmail -d coldmail --no-owner", eingabe=dump.stdout)

        # ---- 4. Zusammenfuehren, in EINER Transaktion
        import psycopg
        with psycopg.connect(os.environ["POSTGRES_URL"]) as l:
            befehle = server_sync.anweisungen(l, zw, tabellen)
        sql = "BEGIN;\n" + "\n".join(befehle) + "\nCOMMIT;"
        _fern(f"{FERN_PSQL}", eingabe=sql.encode())
        print("--- u bashkuan sipas rregullave ---")

        # ---- 5. Nachzaehlen
        gjetje = []
        for t in tabellen:
            if not zahlen[t]:
                continue
            drueben = int(_fern_psql(f"select count(*) from {t}") or 0)
            if drueben < zahlen[t]:
                gjetje.append(f"{t}: ketu {zahlen[t]}, te serveri {drueben}")
            # "Me shume drueben" ist normal (Firmen fallen nie weg),
            # aber GENAU das Doppelte ist kein Zufall: dann hat ON
            # CONFLICT nicht gegriffen und jede Zeile kam noch einmal
            # dazu. Am 06.11.2026 ist das bei dropcontact_guthaben
            # passiert (178 -> 356) und waere beim naechsten Lauf
            # weitergewachsen.
            elif zahlen[t] and drueben % zahlen[t] == 0 and \
                    drueben // zahlen[t] >= 2:
                gjetje.append(
                    f"{t}: te serveri {drueben} = {drueben // zahlen[t]}x "
                    f"{zahlen[t]} - duket si dyfishim, jo si shtese")
            print(f"  {t:<30} ketu {zahlen[t]:>7}   serveri {drueben:>7}")
        if gjetje:
            print("KUJDES: te serveri ka ME PAK se ketu:")
            for g in gjetje:
                print(f"   {g}")
            return 1
        print("  pa mospërputhje (me shume te serveri eshte ne rregull: "
              "firmat nuk fshihen kurre)")
    finally:
        # ---- 6. Pastrimi, edhe nese deshtoi
        _hier_psql(f"DROP SCHEMA IF EXISTS {zw} CASCADE")
        try:
            _fern_psql(f"DROP SCHEMA IF EXISTS {zw} CASCADE")
        except RuntimeError:
            print(f"  (skema e ndermjetme {zw} mbeti te serveri - hiqe me "
                  f"dore nese nuk u hoq)")
    print()
    print("Gati. Asnje tabele e serverit (perdorues, kliente, drafte, "
          "CRM) nuk u prek.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
