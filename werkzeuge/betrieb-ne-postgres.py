#!/usr/bin/env python3
"""Phase 6, steps 6b onwards: the working state from files into Postgres.

    .venv/bin/python werkzeuge/betrieb-ne-postgres.py --nur-schauen
    .venv/bin/python werkzeuge/betrieb-ne-postgres.py
    .venv/bin/python werkzeuge/betrieb-ne-postgres.py guthaben

Without a part name every part runs, in the order below. With names,
only those.

Every part follows the rules of the earlier steps (crm-, identiteti-,
sperrliste-ne-postgres.py):

- **No file is deleted.** It stays as the checked original. Deleting is
  Dafina's decision, not the script's.
- **Only what is checked counts as moved.** After writing, every entry is
  read back THROUGH THE STORE (the same code the system uses) and
  compared with what the file said.
- **A second run does no harm.** A part that finds Postgres already
  holding exactly the file's content says so and writes nothing. A part
  that finds something ELSE there stops - that needs a human, not a
  guess about which side is right.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import betrieb_pg  # noqa: E402
from pipeline.env import lade_dotenv  # noqa: E402
from pipeline.orte import daten_dir, env_datei, woher  # noqa: E402

DATEN = daten_dir()
ARGUMENTE = [a for a in sys.argv[1:] if not a.startswith("--")]
NUR_SCHAUEN = "--nur-schauen" in sys.argv[1:]


class Ndalim(Exception):
    """Stop this part, write nothing more, say why."""


# ------------------------------------------------------------------ parts
#
# Each part returns a short result line, or raises Ndalim.

def guthaben() -> str:
    from pipeline import guthaben as g

    g.ABLAGE = betrieb_pg.DATEI
    aus_datei = g.verlauf(DATEN)
    letzter = g.stand(DATEN)
    if letzter and aus_datei and (
            letzter["credits_left"] != aus_datei[-1]["credits_left"]
            or letzter["stand"] != aus_datei[-1]["zeit"]):
        # In Postgres the last balance IS the last history row. If the
        # two files disagree, moving would silently pick one of them.
        raise Ndalim(
            f"{g.DATEINAME} ({letzter['credits_left']}, {letzter['stand']}) "
            f"nuk perputhet me rreshtin e fundit te {g.VERLAUF} "
            f"({aus_datei[-1]['credits_left']}, {aus_datei[-1]['zeit']})")

    g.ABLAGE = betrieb_pg.POSTGRES
    drueben = g._pg_lesen()
    if drueben[:len(aus_datei)] == aus_datei and drueben:
        return (f"tashme te Postgres: {len(aus_datei)} rreshta nga skedari "
                f"(+{len(drueben) - len(aus_datei)} te shkruar pas zhvendosjes)")
    if drueben:
        raise Ndalim(f"Postgres ka {len(drueben)} rreshta qe nuk perputhen "
                     f"me skedarin ({len(aus_datei)}) - duhet pare me dore")
    if NUR_SCHAUEN:
        return f"do te zhvendoseshin {len(aus_datei)} rreshta"

    g.pg_uebernehmen(aus_datei)
    kontrolle = g.verlauf(DATEN)
    if kontrolle != aus_datei:
        raise Ndalim(f"gegenrechnung: {len(aus_datei)} ne skedar, "
                     f"{len(kontrolle)} te Postgres, ose permbajtja ndryshon")
    stand_pg = g.stand(DATEN)
    if letzter and stand_pg["credits_left"] != letzter["credits_left"]:
        raise Ndalim("gegenrechnung: gjendja e fundit ndryshon")
    return (f"u zhvendosen {len(aus_datei)} rreshta; gjendja e fundit "
            f"{stand_pg['credits_left'] if stand_pg else '-'} kredite")


def benutzer() -> str:
    from pipeline import benutzer_speicher as b

    b.ABLAGE = betrieb_pg.DATEI
    if not (DATEN / b.DATEINAME).exists():
        # Not a stop: a machine without users.yaml (the Lenovo, 05.11.2026)
        # simply has nothing to move. Said out loud, so it is not mistaken
        # for "moved".
        return f"{b.DATEINAME} nuk ekziston ketu - asgje per te zhvendosur"
    aus_datei = b.laden(DATEN)

    b.ABLAGE = betrieb_pg.POSTGRES
    drueben = b.laden(DATEN)
    if drueben == aus_datei:
        return f"tashme te Postgres: {len(aus_datei)} perdorues"
    if drueben:
        # Someone already changed a password in Postgres. Overwriting it
        # with the file would put an old password back.
        raise Ndalim(f"Postgres ka {len(drueben)} perdorues qe ndryshojne "
                     f"nga skedari ({len(aus_datei)}) - duhet pare me dore")
    if NUR_SCHAUEN:
        return f"do te zhvendoseshin {len(aus_datei)} perdorues"

    b.speichern(DATEN, aus_datei)
    if b.laden(DATEN) != aus_datei:
        raise Ndalim("gegenrechnung: lista te Postgres ndryshon nga skedari")
    return (f"u zhvendosen {len(aus_datei)} perdorues "
            f"({', '.join(e['name'] for e in aus_datei)})")


def entwuerfe() -> str:
    import json

    from pipeline import assistent_entwurf as e

    e.ABLAGE = betrieb_pg.DATEI
    ordner = DATEN / e.ORDNER
    if not ordner.exists():
        return f"{e.ORDNER}/ nuk ekziston ketu - asgje per te zhvendosur"
    aus_datei = e.alle(DATEN)
    gelesen = {x["kennung"] for x in aus_datei}

    # Every other .json there is named, not silently dropped: the company
    # lists of runs (they stay files, on purpose) and anything unreadable.
    listen, kaputt = [], []
    for pfad in sorted(ordner.glob("*.json")):
        if pfad.stem in gelesen:
            continue
        try:
            inhalt = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kaputt.append(pfad.name)
            continue
        (listen if isinstance(inhalt, list) else kaputt).append(pfad.name)
    if kaputt:
        # A draft the file storage cannot read counts as gone there too;
        # moving it would not save it. Named so a human can look.
        print(f"               (te palexueshem, nuk zhvendosen: "
              f"{', '.join(kaputt)})")

    e.ABLAGE = betrieb_pg.POSTGRES
    drueben = {x["kennung"]: x for x in e.alle(DATEN)}
    fehlt = [x for x in aus_datei if x["kennung"] not in drueben]
    gleich = sum(1 for x in aus_datei if drueben.get(x["kennung"]) == x)
    # Different in Postgres = someone kept working on the draft after the
    # move. Postgres is the live one then; the file is the old state.
    spaeter = len(aus_datei) - len(fehlt) - gleich
    zusatz = (f"; {len(listen)} lista firmash mbeten skedare"
              + (f"; {spaeter} te ndryshuar te Postgres pas zhvendosjes "
                 f"(nuk preken)" if spaeter else ""))
    if not fehlt:
        return f"tashme te Postgres: {gleich} drafte{zusatz}"
    if NUR_SCHAUEN:
        return f"do te zhvendoseshin {len(fehlt)} drafte{zusatz}"

    e.pg_uebernehmen(fehlt)
    for x in fehlt:
        if e.laden(DATEN, x["kennung"]) != x:
            raise Ndalim(f"gegenrechnung: drafti {x['kennung']} ndryshon "
                         f"te Postgres")
    return f"u zhvendosen {len(fehlt)} drafte{zusatz}"


def automation() -> str:
    from pipeline import automation_klassifikation as k

    if not (DATEN / k.DATEI).exists():
        return f"{k.DATEI} nuk ekziston ketu - asgje per te zhvendosur"
    k.ABLAGE = betrieb_pg.DATEI
    aus_datei = k.laden(DATEN)
    if not aus_datei:
        # The file storage answers {} for a broken file as well. Moving
        # "nothing" would look like success.
        raise Ndalim(f"{k.DATEI} ekziston po nuk lexohet (ose eshte bosh)")
    # Postgres keeps exactly the five fields; anything else in the file
    # would be lost on the way. Checked, not assumed.
    andere = {f for u in aus_datei.values() for f in u} - set(k.FELDER)
    if andere:
        raise Ndalim(f"skedari ka fusha qe Postgres nuk i mban: {sorted(andere)}")
    roh = {kennung: {f: str(u.get(f) or "") for f in k.FELDER}
           for kennung, u in aus_datei.items()}

    k.ABLAGE = betrieb_pg.POSTGRES
    drueben = k.laden(DATEN)
    fehlt = {kennung: u for kennung, u in roh.items() if kennung not in drueben}
    gleich = sum(1 for kennung, u in roh.items() if drueben.get(kennung) == u)
    # Different in Postgres = judged again after the move. The newer
    # judgement is the one that counts; the file is the old state.
    spaeter = len(roh) - len(fehlt) - gleich
    zusatz = (f"; {spaeter} te rigjykuar te Postgres pas zhvendosjes "
              f"(nuk preken)" if spaeter else "")
    if not fehlt:
        return f"tashme te Postgres: {gleich} gjykime{zusatz}"
    if NUR_SCHAUEN:
        return f"do te zhvendoseshin {len(fehlt)} gjykime{zusatz}"

    k._pg_speichern(fehlt)
    kontrolle = k.laden(DATEN)
    falsch = [kennung for kennung, u in fehlt.items()
              if kontrolle.get(kennung) != u]
    if falsch:
        raise Ndalim(f"gegenrechnung: {len(falsch)} gjykime ndryshojne, "
                     f"p.sh. {falsch[:3]}")
    zahlen = {}
    for u in kontrolle.values():
        wert = u["offers_automation_services"]
        zahlen[wert] = zahlen.get(wert, 0) + 1
    return (f"u zhvendosen {len(fehlt)} gjykime{zusatz} - te Postgres tash: "
            f"{zahlen.get('yes', 0)} yes, {zahlen.get('no', 0)} no, "
            f"{zahlen.get('uncertain', 0)} uncertain")


def bundesland() -> str:
    from pipeline import bundesland as b

    if not (DATEN / b.SPEICHER_NAME).exists():
        return f"{b.SPEICHER_NAME} nuk ekziston ketu - asgje per te zhvendosur"
    b.ABLAGE = betrieb_pg.DATEI
    aus_datei = b.speicher_lesen(DATEN)
    if not aus_datei:
        raise Ndalim(f"{b.SPEICHER_NAME} ekziston po nuk lexohet (ose eshte bosh)")
    schlecht = [p for p in aus_datei if not b.plz_normal(p)]
    if schlecht:
        raise Ndalim(f"kode postare jo me 5 shifra: {schlecht[:5]}")

    b.ABLAGE = betrieb_pg.POSTGRES
    drueben = b.speicher_lesen(DATEN)
    fehlt = {p: w for p, w in aus_datei.items() if p not in drueben}
    anders = [p for p, w in aus_datei.items()
              if p in drueben and drueben[p] != w]
    if anders:
        # The register does not change a postal code's state between two
        # runs; a difference means one side is wrong. A human decides.
        raise Ndalim(f"{len(anders)} kode kane Bundesland tjeter te Postgres, "
                     f"p.sh. {anders[:3]}")
    if not fehlt:
        return f"tashme te Postgres: {len(aus_datei)} kode postare"
    if NUR_SCHAUEN:
        return f"do te zhvendoseshin {len(fehlt)} kode postare"

    b.speicher_schreiben(DATEN, fehlt)
    kontrolle = b.speicher_lesen(DATEN)
    falsch = [p for p, w in aus_datei.items() if kontrolle.get(p) != w]
    if falsch:
        raise Ndalim(f"gegenrechnung: {len(falsch)} kode ndryshojne")
    leer = sum(1 for w in aus_datei.values() if not w)
    return (f"u zhvendosen {len(fehlt)} kode postare "
            f"({leer} me qellim pa Bundesland: kufi mes dy landeve)")


def _laufordner() -> list:
    """Every folder that can hold a run's state: laeufe/<kunde>/<lauf> and
    the test-mail jobs ansichts-proben/<kennung>."""
    ordner = []
    laeufe = DATEN / "laeufe"
    if laeufe.is_dir():
        ordner += [lauf for kunde in sorted(laeufe.iterdir()) if kunde.is_dir()
                   for lauf in sorted(kunde.iterdir()) if lauf.is_dir()]
    proben = DATEN / "ansichts-proben"
    if proben.is_dir():
        ordner += [p for p in sorted(proben.iterdir()) if p.is_dir()]
    return ordner


def lauf_zustand() -> str:
    """Approval and dispatch state of every run (step 7, version 15).

    The most careful part: this state decides whether anything goes out.
    Per run, ONE transaction writes all its states plus the mark that it
    moved. A run that cannot be read cleanly is named and left alone - it
    stays behind the safety net of pipeline/lauf_zustand.py, which stops
    the system loudly instead of treating the run as "never sent".
    """
    from pipeline import lauf_zustand as z

    gesehen = bewegt = schon = 0
    zahl = {}
    probleme = []
    for ordner in _laufordner():
        dateien = sorted(n for n, (d, _) in z.DATEIEN.items()
                         if (ordner / d).exists())
        if not dateien:
            continue
        gesehen += 1
        try:
            kennung = z.lauf_kennung(ordner)
        except ValueError as fehler:
            probleme.append(f"{ordner}: {fehler}")
            continue

        aus_datei = {}
        for name in dateien:
            try:
                aus_datei[name] = z.datei_lesen(ordner, name)
            except z.ZustandUnlesbar as fehler:
                if name == "abgelehnt":
                    # A veto file that cannot be read was still a veto:
                    # the old code checked only that it exists.
                    aus_datei[name] = {"von": None, "am": None,
                                       "begruendung": f"(beim Umzug unlesbar: "
                                                      f"{fehler})"}
                else:
                    probleme.append(f"{kennung}: {fehler}")
                    aus_datei = None
                    break
        if aus_datei is None:
            continue
        for name in aus_datei:
            zahl[name] = zahl.get(name, 0) + 1

        drueben = z.pg_stand(ordner)
        if "_umgezogen" in drueben:
            schon += 1
            continue
        doppelt = [n for n in aus_datei if n in drueben]
        if doppelt:
            # Postgres already holds a state the file also holds, without
            # the mark: written by the new code before the move. Which one
            # is right is a human's call.
            probleme.append(f"{kennung}: te dyja anet kane {doppelt}")
            continue
        if NUR_SCHAUEN:
            bewegt += 1
            continue

        z.pg_umziehen(ordner, aus_datei)
        bewegt += 1

        # Gegenrechnung through the store, the way the system reads it.
        kontrolle = z.pg_stand(ordner)
        for name, inhalt in aus_datei.items():
            if kontrolle.get(name) != inhalt:
                probleme.append(f"{kennung}/{name}: gegenrechnung ndryshon")

    # The markers of used reply approvals: one row per used approval.
    verbraucht = DATEN / "postfach-antworten"
    marken = sorted(p.stem for p in verbraucht.glob("*.verbraucht")) \
        if verbraucht.is_dir() else []
    if marken and not NUR_SCHAUEN:
        db = betrieb_pg.verbindung(None, "Zhvendosja")
        with db, db.cursor() as c:
            c.executemany(
                "INSERT INTO betrieb.antwort_verbraucht (digest) VALUES (%s) "
                "ON CONFLICT (digest) DO NOTHING", [(m,) for m in marken])
        db.close()

    if probleme:
        for p in probleme[:20]:
            print(f"               ! {p}")
        raise Ndalim(f"{len(probleme)} vrapime s'u zhvendosen (shih lart). Ato "
                     f"mbeten pas rrjetes se sigurise: sistemi ndalet te to, "
                     f"nuk i trajton si te padërguara.")
    numra = ", ".join(f"{n} {zahl[n]}" for n in sorted(zahl))
    folje = "do te zhvendoseshin" if NUR_SCHAUEN else "u zhvendosen"
    return (f"{gesehen} vrapime me gjendje; {folje} {bewegt}, tashme {schon} "
            f"({numra or 'asnje gjendje'}); {len(marken)} antwort-freigabe")


def kunden() -> str:
    """The customers (step 8, version 16). Every file kunden/<name>.yaml
    becomes one row, with the file's sha256 - so a later hand edit of the
    old original is caught instead of silently ignored."""
    import json

    import yaml

    from pipeline import kunden_speicher as k
    from pipeline.config import kunde_aus_daten

    ordner = DATEN / k.ORDNER
    dateien = sorted(ordner.glob("*.yaml")) if ordner.is_dir() else []
    if not dateien:
        return f"{k.ORDNER}/ nuk ka skedare - asgje per te zhvendosur"

    bewegt = schon = 0
    ungueltig, probleme = [], []
    for datei in dateien:
        name = k.name_aus_pfad(datei)
        if name is None:
            probleme.append(f"{datei.name}: emer qe s'mund te jete celes")
            continue
        try:
            daten = yaml.safe_load(datei.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as fehler:
            probleme.append(f"{datei.name}: s'lexohet ({fehler})")
            continue
        if not isinstance(daten, dict):
            probleme.append(f"{datei.name}: s'eshte zuordnung fushash")
            continue
        # jsonb keeps JSON only. A YAML date or similar would come back as
        # something else - checked, not assumed.
        if json.loads(json.dumps(daten, default=str)) != daten:
            probleme.append(f"{datei.name}: ka vlera qe JSON s'i mban njesoj")
            continue
        try:
            kunde_aus_daten(daten, datei.name)
        except ValueError:
            # A customer the old code could not load either. Moved as it
            # is - the edit form shows its error, just like before.
            ungueltig.append(datei.name)

        stand = k.pg_stand(name)
        if stand is not None:
            if stand[1] == k._hash(datei):
                schon += 1
                continue
            probleme.append(f"{datei.name}: Postgres ka tashme kete klient "
                            f"me permbajtje tjeter")
            continue
        if NUR_SCHAUEN:
            bewegt += 1
            continue
        k.pg_umziehen(DATEN, name)
        kontrolle = k.pg_stand(name)
        if kontrolle is None or dict(kontrolle[0]) != daten:
            probleme.append(f"{datei.name}: gegenrechnung ndryshon")
            continue
        bewegt += 1

    if probleme:
        for p in probleme[:20]:
            print(f"               ! {p}")
        raise Ndalim(f"{len(probleme)} kliente s'u zhvendosen (shih lart). "
                     f"Ata mbeten pas rrjetes: sistemi ndalet te ta.")
    folje = "do te zhvendoseshin" if NUR_SCHAUEN else "u zhvendosen"
    shenim = (f"; {len(ungueltig)} s'kalojne kontrollin edhe me pare "
              f"({', '.join(ungueltig)})" if ungueltig else "")
    return f"{folje} {bewegt} kliente, tashme {schon}{shenim}"


PJESET = {
    "guthaben": (guthaben, 10),
    "benutzer": (benutzer, 11),
    "entwuerfe": (entwuerfe, 12),
    "automation": (automation, 13),
    "bundesland": (bundesland, 14),
    "lauf_zustand": (lauf_zustand, 15),
    "kunden": (kunden, 16),
}


def main() -> int:
    lade_dotenv(str(env_datei()))
    print(woher())

    zgjedhur = ARGUMENTE or list(PJESET)
    panjohur = [z for z in zgjedhur if z not in PJESET]
    if panjohur:
        print(f"NDALIM: pjese e panjohur {panjohur}. Ka: {', '.join(PJESET)}")
        return 2

    try:
        db = betrieb_pg.verbindung(None, "Zhvendosja")
    except betrieb_pg.NichtErreichbar as gabim:
        print(f"NDALIM: {gabim}")
        return 2
    with db, db.cursor() as c:
        c.execute("SELECT COALESCE(MAX(version), 0) FROM public.schema_version")
        version = c.fetchone()[0]
    db.close()
    print(f"Skema: version {version}")

    gabime = 0
    for emri in zgjedhur:
        funksioni, braucht = PJESET[emri]
        if version < braucht:
            print(f"  {emri:<12} NDALIM: duhet skema {braucht} "
                  f"(deploy/postgres/{braucht}-*.sql)")
            gabime += 1
            continue
        try:
            print(f"  {emri:<12} {funksioni()}")
        except Ndalim as arsye:
            print(f"  {emri:<12} NDALIM: {arsye}")
            gabime += 1

    print()
    if NUR_SCHAUEN:
        print("--nur-schauen: asgje nuk u shkrua.")
    else:
        print("Skedaret rrine te paprekur si origjinal. Fshirja e tyre eshte "
              "vendim i Dafines, jo i skriptit.")
    return 1 if gabime else 0


if __name__ == "__main__":
    raise SystemExit(main())
