#!/usr/bin/env python3
"""Phase 7: te dhenat e kesaj makine shkojne te serveri - vete.

    .venv/bin/python werkzeuge/ne-server.py --nur-shiko
    .venv/bin/python werkzeuge/ne-server.py

    # one time only, Dafina 17.12.2026 - see "The judgement fix" below
    .venv/bin/python werkzeuge/ne-server.py --fix-judgements --nur-shiko
    .venv/bin/python werkzeuge/ne-server.py --fix-judgements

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

## The judgement fix (--fix-judgements, Dafina 17.12.2026)

The one exception to "nothing over there changes", once: firms the
server has get the corrected IT judgement, "gati" and the automation
judgement, people the server has get their empty fields filled, people
and sources a known firm is missing are added (a source the server has
is never added a second time).

The server must be on the same schema version first - see "Auf den
Server bringen" for version 19 in deploy/DEPLOY.md, step 1 (schema). The rules and their tests: pipeline/server_sync.py and
tests/postgres/test_server_fix_judgements.py.

    with --nur-shiko   it only reads the server and counts what would
                       change - nothing is written there
    without            1. counts, as above
                       2. copies the server's whole database to this
                          Mac (laeufe/backups-server/) and checks that
                          every table is in the copy - no copy, no fix
                       3. the ordinary steps, plus the fix in the same
                          transaction
                       4. counts again: nothing may be left to change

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

FIX_FLAG = "--fix-judgements"
# Where the copy of the server goes before the judgement fix writes.
# laeufe/ is not in git - the copy holds the team's data too.
SICHERUNG = PROJEKT / "laeufe" / "backups-server"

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


def _hier_roh(sql: str) -> bytes:
    """Raw output here - for COPY ... TO STDOUT, which must not be
    stripped."""
    r = subprocess.run(
        HIER_DOCKER + ["psql", "-U", "coldmail", "-d", "coldmail", "-q",
                       "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True)
    if r.returncode:
        raise RuntimeError(f"psql ketu deshtoi: "
                           f"{r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout


def _fern_roh(befehl: str, eingabe: bytes | None = None) -> bytes:
    """THE one place where a command reaches the server."""
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", SERVER, befehl],
                       input=eingabe, capture_output=True)
    if r.returncode:
        raise RuntimeError(
            f"komanda te serveri deshtoi: "
            f"{r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout


def _fern(befehl: str, eingabe: bytes | None = None) -> str:
    return _fern_roh(befehl, eingabe).decode("utf-8", "replace").strip()


def _fern_psql(sql: str) -> str:
    return _fern(f"{FERN_PSQL} -t -A -c {sql!r}")


def _fern_lesen(sql: str) -> bytes:
    """Reads on the server inside a READ ONLY transaction - the server
    itself refuses any write in it."""
    skript = f"BEGIN TRANSACTION READ ONLY;\n{sql};\nCOMMIT;\n"
    return _fern_roh(f"{FERN_PSQL} -t -A", eingabe=skript.encode())


# ---- the judgement fix (Dafina, 17.12.2026)

def _vorschau(zw: str) -> dict:
    """What the fix would change - both sides read, nothing written."""
    hier = server_sync.preview_queries(
        f"{zw}.{server_sync.zwischenname('kern.firma')}",
        f"{zw}.{server_sync.zwischenname('kern.entscheider')}",
        f"{zw}.{server_sync.zwischenname('kern.firma_quelle')}")
    dort = server_sync.preview_queries(
        "kern.firma", "kern.entscheider", "kern.firma_quelle")
    firmen, leute, quellen = [
        (server_sync.read_csv(_hier_roh(h)),
         server_sync.read_csv(_fern_lesen(d))) for h, d in zip(hier, dort)]
    return server_sync.judgement_fix_preview(
        firmen[0], firmen[1], leute[0], leute[1], quellen[0], quellen[1])


def _vorschau_zeigen(r: dict, titel: str) -> None:
    print(titel)
    print(f"  firms on both sides              {r['firms_on_both']:>7}")
    print(f"  firms only here (they are added) {r['firms_only_here']:>7}")
    print(f"  firms only on the server         {r['firms_only_server']:>7}"
          f"   (left as they are)")
    print(f"  firms whose judgement changes    {r['firms_changed']:>7}")
    for spalte, n in r["column_changes"].items():
        print(f"     {spalte:<28}  {n:>7}")
    print(f"  \"gati\" on the server: {r['gati_now']} now -> "
          f"{r['gati_after']} after (in {r['gati_in']}, "
          f"out {r['gati_out']}, plus new firms)")
    print(f"  people whose empty fields get filled {r['people_filled']:>7}")
    print("     " + ", ".join(f"{s} {n}" for s, n in r["field_fills"].items()))
    print(f"     of them: email filled, a different status stays "
          f"{r['status_kept']:>5}")
    print(f"  people added to firms the server has {r['people_added']:>7}"
          f"   (in {r['firms_with_people_added']} firms)")
    print(f"  sources added to firms the server has {r['sources_added']:>6}"
          f"   (in {r['firms_with_sources_added']} firms)")


def _server_kopie() -> Path:
    """The whole server database, copied to this Mac and checked.

    Written under another name first, like werkzeuge/backup-datenbank.sh
    does: a half copy must never look like a backup. Every table the
    server has must be in the copy - otherwise no copy, and no fix.
    """
    SICHERUNG.mkdir(parents=True, exist_ok=True)
    stempel = datetime.now().strftime("%Y%m%d-%H%M%S")
    fertig = SICHERUNG / f"coldmail-server-{stempel}.dump"
    halb = fertig.with_name(fertig.name + ".unfertig")
    kopie = _fern_roh("sudo docker exec -i coldmail-postgres "
                      "pg_dump -U coldmail -d coldmail -Fc -Z6")
    halb.write_bytes(kopie)
    liste = subprocess.run(HIER_DOCKER + ["pg_restore", "--list"],
                           input=kopie, capture_output=True)
    in_kopie = sum(1 for zeile in liste.stdout.decode("utf-8", "replace")
                   .splitlines() if " TABLE DATA " in zeile)
    auf_server = int(_fern_lesen(
        "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN "
        "('pg_catalog', 'information_schema')").decode().strip() or 0)
    if liste.returncode or in_kopie < auf_server or auf_server == 0:
        halb.unlink()
        raise RuntimeError(
            f"the copy of the server is not complete ({in_kopie} of "
            f"{auf_server} tables) - nothing was changed on the server")
    halb.rename(fertig)
    print(f"Copy of the server: {fertig} "
          f"({fertig.stat().st_size / 1_048_576:.1f} MB, {in_kopie} of "
          f"{auf_server} tables)")
    return fertig


def main(argv: list[str] | None = None) -> int:
    argumente = sys.argv[1:] if argv is None else argv
    nur_shiko = "--nur-shiko" in argumente or "--nur-schauen" in argumente
    fix = FIX_FLAG in argumente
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
    gesendet = False
    rest_offen = False
    try:
        zahlen = {}
        for t in tabellen:
            n = _hier_psql(f"select count(*) from "
                           f"{zw}.{server_sync.zwischenname(t)}")
            zahlen[t] = int(n or 0)
            if zahlen[t]:
                print(f"  {t:<30} {zahlen[t]:>7}")

        if fix:
            _vorschau_zeigen(_vorschau(zw),
                             "Judgement fix - what would change on the "
                             "server (read only):")

        if nur_shiko:
            print("--nur-shiko: asgje nuk u dergua.")
            return 0

        if fix:
            _server_kopie()

        # ---- 3. Durch ssh schieben
        dump = subprocess.run(
            HIER_DOCKER + ["pg_dump", "-U", "coldmail", "-d", "coldmail",
                           "-n", zw, "-Fc", "-Z9"],
            capture_output=True)
        if dump.returncode:
            raise RuntimeError(
                f"pg_dump deshtoi: {dump.stderr.decode()[:300]}")
        print(f"--- derguar: {len(dump.stdout) / 1_048_576:.1f} MB ---")
        gesendet = True
        _fern("sudo docker exec -i coldmail-postgres pg_restore "
              "-U coldmail -d coldmail --no-owner", eingabe=dump.stdout)

        # ---- 4. Zusammenfuehren, in EINER Transaktion
        import psycopg
        with psycopg.connect(os.environ["POSTGRES_URL"]) as l:
            befehle = server_sync.anweisungen(l, zw, tabellen)
            if fix:
                befehle += [sql for _, sql in
                            server_sync.judgement_fix_statements(l, zw)]
        sql = "BEGIN;\n" + "\n".join(befehle) + "\nCOMMIT;"
        _fern(f"{FERN_PSQL}", eingabe=sql.encode())
        print("--- u bashkuan sipas rregullave ---")

        if fix:
            # The proof the fix holds: counted again, nothing is left.
            rest = _vorschau(zw)
            _vorschau_zeigen(rest, "Judgement fix - what is left to change "
                                   "(must be 0):")
            rest_offen = any((rest["firms_changed"], rest["people_filled"],
                              rest["people_added"], rest["sources_added"],
                              rest["firms_only_here"]))
            if rest_offen:
                print("KUJDES: the fix left something unchanged - see "
                      "above.")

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
        if rest_offen:
            return 1
        print("  pa mospërputhje (me shume te serveri eshte ne rregull: "
              "firmat nuk fshihen kurre)")
    finally:
        # ---- 6. Pastrimi, edhe nese deshtoi
        _hier_psql(f"DROP SCHEMA IF EXISTS {zw} CASCADE")
        # Only if something went over: --nur-shiko sends the server
        # nothing at all, not even this.
        if gesendet:
            try:
                _fern_psql(f"DROP SCHEMA IF EXISTS {zw} CASCADE")
            except RuntimeError:
                print(f"  (skema e ndermjetme {zw} mbeti te serveri - hiqe "
                      f"me dore nese nuk u hoq)")
    print()
    print("Gati. Asnje tabele e serverit (perdorues, kliente, drafte, "
          "CRM) nuk u prek.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
