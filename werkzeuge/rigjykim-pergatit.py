#!/usr/bin/env python3
"""Hiq gjykimet e vjetra, qe zinxhiri t'i gjykoje firmat prap.

Pse nuk shkruhet gjykues i dyte: gjykimi rri te `zona32-lauf.py` bashke
me bashkimin te `firmen.json`. Nje vegel paralele do t'i kopjonte te dyja
dhe do te shmangej nga origjinali ne heshtje. Kjo vegel vetem i heq
gjykimet; pastaj niset zinxhiri, i cili gjykon vetem ate qe mungon.

Perdorimi:
    .venv/bin/python werkzeuge/rigjykim-pergatit.py --zielgruppe=unternehmensberater
    .venv/bin/python werkzeuge/rigjykim-pergatit.py --zielgruppe=unternehmensberater --te-gjitha
    ... --vetem-shiko      vetem trego, mos prek asgje

Pa `--te-gjitha` hiqen VETEM gjykimet e dështuara nga mungesa e
kredit/çelesit (pipeline/ki_fehler.py). Me `--te-gjitha` hiqen te gjitha
- kjo duhet kur don te njejtin gjykues per tere listen.

Cdo skedar i prekur ruhet si `<emri>.para-<stempel>` PARA se te
ndryshohet. Asgje nuk fshihet pa kopje.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.ki_fehler import ist_infrastruktur_fehler  # noqa: E402
from pipeline.lauf_ordner import gehoert_zu  # noqa: E402
from pipeline.zielgruppen import zielgruppe  # noqa: E402
from pipeline.zonen import ZONEN_JE_ZIELGRUPPE  # noqa: E402

ZG = zielgruppe(next((a.split("=", 1)[1] for a in sys.argv[1:]
                      if a.startswith("--zielgruppe=")), "it"))
TE_GJITHA = "--te-gjitha" in sys.argv[1:]
VETEM_SHIKO = "--vetem-shiko" in sys.argv[1:]
STEMPEL = datetime.now().strftime("%Y%m%d-%H%M")
LEADQUELLEN = PROJEKT / "laeufe/leadquellen"

# Te dyja dosjet e gjykimit. Secila ka formen e vet, prandaj arsyeja
# merret me funksion te vecante.
SKEDARET = (
    ("02-profil.json", lambda u: str(u.get("grund") or "")),
    ("03-automation.json", lambda u: str(u.get("belege")
                                        or u.get("grund") or "")),
)


def dosjet_e_grupit() -> list:
    """Dosjet e mbledhjes qe i takojne KETIJ grupi, jo te tjereve."""
    zonat = ZONEN_JE_ZIELGRUPPE[ZG.schluessel]
    gjetur = []
    for d in sorted(LEADQUELLEN.iterdir()):
        if not d.is_dir() or "-dropcontact" in d.name:
            continue
        if any(gehoert_zu(d.name, z, ZG.schluessel) for z in zonat):
            gjetur.append(d)
    return gjetur


def main() -> int:
    dosjet = dosjet_e_grupit()
    if not dosjet:
        print(f"Asnje dosje per grupin {ZG.schluessel!r}.")
        return 1
    print(f"Grupi: {ZG.name}")
    print(f"Dosje: {len(dosjet)}")
    print("Modaliteti: " + ("TE GJITHA gjykimet hiqen" if TE_GJITHA
                            else "vetem gjykimet e deshtuara (kredit/celes)"))
    if VETEM_SHIKO:
        print("--vetem-shiko: asgje nuk ndryshohet\n")
    else:
        print()

    gjith_hequr = gjith_mbetur = prekur = 0
    for d in dosjet:
        for emri, arsyeja_e in SKEDARET:
            p = d / emri
            if not p.exists():
                continue
            try:
                urteile = json.loads(p.read_text(encoding="utf-8"))
            except Exception as gabim:            # noqa: BLE001
                print(f"  !! {d.name}/{emri}: nuk lexohet ({gabim})")
                continue
            if not isinstance(urteile, dict):
                continue
            if TE_GJITHA:
                hiq = list(urteile)
            else:
                hiq = [k for k, u in urteile.items()
                       if isinstance(u, dict)
                       and ist_infrastruktur_fehler(
                           RuntimeError(arsyeja_e(u)))[0]]
            if not hiq:
                gjith_mbetur += len(urteile)
                continue
            prekur += 1
            gjith_hequr += len(hiq)
            gjith_mbetur += len(urteile) - len(hiq)
            print(f"  {d.name}/{emri}: hiqen {len(hiq)} nga {len(urteile)}")
            if VETEM_SHIKO:
                continue
            # Kopja e ruajtjes PARA ndryshimit - pa te, nje gabim i kesaj
            # vegle do t'i humbte gjykimet pa kthim.
            shutil.copy2(p, p.with_name(f"{emri}.para-{STEMPEL}"))
            for k in hiq:
                del urteile[k]
            p.write_text(json.dumps(urteile, ensure_ascii=False, indent=2),
                         encoding="utf-8")

    print(f"\nskedare te prekur : {prekur}")
    print(f"gjykime te hequra : {gjith_hequr}")
    print(f"gjykime te mbetura: {gjith_mbetur}")
    if VETEM_SHIKO:
        print("\n(asgje nuk u ndryshua)")
    elif gjith_hequr:
        print(f"\nKopjet e ruajtjes: *.para-{STEMPEL}")
        print("Hapi tjeter: nis zinxhirin per keto zona - ai gjykon vetem "
              "ate qe mungon.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
