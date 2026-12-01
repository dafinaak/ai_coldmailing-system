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
    ... --zonat=8,30,32    vetem keto zona (pa te: te gjitha zonat e grupit)
    ... --impressum        hiq edhe leximet e Impressum-it PA PERSON te
                           kandidateve te sotem, qe zinxhiri t'i lexoje prap

Pa `--te-gjitha` hiqen VETEM gjykimet e dështuara nga mungesa e
kredit/çelesit (pipeline/ki_fehler.py). Me `--te-gjitha` hiqen te gjitha
- kjo duhet kur don te njejtin gjykues per tere listen.

`--zonat` dhe `--impressum` (26.11.2026, Dafina): profili i trete merr nje
gjykues te vetem (Claude Haiku 5.5), dhe faqet e Impressum-it pa person
lexohen prap me udhezimin e ri (drejtuesit ne krye, firmat me nje person).
`--zonat` e ndal veglen te zonat e vjetra, qe zonat qe Haiku i gjykoi
para nje ore te mos gjykohen (e paguhen) dy here. `--impressum` heq vetem
leximin e firmes qe SOT eshte kandidate (profil po, automatizim i paster,
me faqe) dhe qe s'dha asnje person. Kandidatet merren PARA se te hiqen
gjykimet, qe `--te-gjitha --impressum` te punoje ne nje vrapim.

Cdo skedar i prekur ruhet si `<emri>.para-<stempel>` PARA se te
ndryshohet; nese ajo kopje ekziston, merr prapashtese (-2, -3 ...), qe dy
vrapime ne te njejten minute te mos e mbishkruajne kopjen e pare. Asgje
nuk fshihet pa kopje.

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

LEADQUELLEN = PROJEKT / "laeufe/leadquellen"

# Te dyja dosjet e gjykimit. Secila ka formen e vet, prandaj arsyeja
# merret me funksion te vecante.
SKEDARET = (
    ("02-profil.json", lambda u: str(u.get("grund") or "")),
    ("03-automation.json", lambda u: str(u.get("belege")
                                        or u.get("grund") or "")),
)
IMPRESSUM = "04-impressum.json"


def stempel() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M")


def argumentet(argv) -> dict:
    """Nje gabim shkrimi ndalet: "--te-gjith" do te vraponte ndryshe
    rrugen e parazgjedhur, pa e vene re askush."""
    a = {"zielgruppe": "it", "te_gjitha": False, "vetem_shiko": False,
         "impressum": False, "zonat": None}
    for x in argv:
        if x.startswith("--zielgruppe="):
            a["zielgruppe"] = x.split("=", 1)[1]
        elif x.startswith("--zonat="):
            a["zonat"] = [z.strip() for z in x.split("=", 1)[1].split(",")
                          if z.strip()]
        elif x == "--te-gjitha":
            a["te_gjitha"] = True
        elif x == "--vetem-shiko":
            a["vetem_shiko"] = True
        elif x == "--impressum":
            a["impressum"] = True
        else:
            sys.exit(f"NDALIM: argument i panjohur {x!r}")
    return a


def dosjet_e_grupit(zg, zonat=None, leadquellen=None) -> list:
    """Dosjet e mbledhjes qe i takojne KETIJ grupi, jo te tjereve."""
    te_grupit = ZONEN_JE_ZIELGRUPPE[zg.schluessel]
    if zonat is not None:
        jashte = [z for z in zonat if z not in te_grupit]
        if jashte:
            sys.exit(f"NDALIM: keto zona nuk i takojne grupit "
                     f"{zg.schluessel!r}: {jashte}")
        te_grupit = zonat
    gjetur = []
    for d in sorted((leadquellen or LEADQUELLEN).iterdir()):
        if not d.is_dir() or "-dropcontact" in d.name:
            continue
        if any(gehoert_zu(d.name, z, zg.schluessel) for z in te_grupit):
            gjetur.append(d)
    return gjetur


def _lexo(p: Path, standard):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return standard


def impressum_pa_person(d: Path) -> list:
    """Domain-et e kandidateve te sotem qe leximi i Impressum-it s'i dha
    asnje person. Kandidat - si te zona32-lauf.py: profil po, automatizim
    pa konkurrent e pa "te pasigurt", dhe faqe interneti."""
    impressum = _lexo(d / IMPRESSUM, None)
    if not isinstance(impressum, dict) or not impressum:
        return []
    # Dosjet e vjetra (gusht) s'e kane listen e papere; firmen.json ka te
    # njejtat firma, me fushat e gjykimit shtuar.
    firmen = (_lexo(d / "00-firmen-roh.json", None)
              or _lexo(d / "firmen.json", []))
    profil = _lexo(d / "02-profil.json", {})
    automation = _lexo(d / "03-automation.json", {})
    hiq = []
    for firma in firmen:
        domain = firma.get("domain") or ""
        celes = domain or (firma.get("name") or "").lower()
        p = profil.get(celes) or {}
        a = automation.get(celes) or {}
        kandidat = (p.get("passt") and not a.get("wettbewerber")
                    and not a.get("unsicher") and firma.get("website"))
        if not kandidat:
            continue
        lexim = impressum.get(domain)
        if isinstance(lexim, dict) and not lexim.get("personen") \
                and domain not in hiq:
            hiq.append(domain)
    return hiq


def _kopje(p: Path, vula: str) -> None:
    """Kopja e ruajtjes PARA ndryshimit - pa te, nje gabim i kesaj vegle do
    t'i humbte gjykimet pa kthim. Kopja e pare nuk mbishkruhet kurre."""
    cak = p.with_name(f"{p.name}.para-{vula}")
    numri = 2
    while cak.exists():
        cak = p.with_name(f"{p.name}.para-{vula}-{numri}")
        numri += 1
    shutil.copy2(p, cak)


def _shkruaj(p: Path, te_dhenat: dict) -> None:
    p.write_text(json.dumps(te_dhenat, ensure_ascii=False, indent=2),
                 encoding="utf-8")


def main(argv=None) -> int:
    a = argumentet(sys.argv[1:] if argv is None else argv)
    zg = zielgruppe(a["zielgruppe"])
    vula = stempel()
    dosjet = dosjet_e_grupit(zg, a["zonat"])
    if not dosjet:
        print(f"Asnje dosje per grupin {zg.schluessel!r}.")
        return 1
    print(f"Grupi: {zg.name}")
    print(f"Dosje: {len(dosjet)}"
          + (f" (zonat: {', '.join(a['zonat'])})" if a["zonat"] else ""))
    print("Modaliteti: " + ("TE GJITHA gjykimet hiqen" if a["te_gjitha"]
                            else "vetem gjykimet e deshtuara (kredit/celes)")
          + (" + Impressum-i pa person i kandidateve" if a["impressum"]
             else ""))
    print("--vetem-shiko: asgje nuk ndryshohet\n" if a["vetem_shiko"]
          else "")

    gjith_hequr = gjith_mbetur = prekur = impressum_hequr = 0
    for d in dosjet:
        # 1) Impressum-i PARE: kandidatet duan gjykimet e sotme, qe hapi 2
        #    mund t'i heqe.
        if a["impressum"]:
            hiq = impressum_pa_person(d)
            if hiq:
                p = d / IMPRESSUM
                lexime = _lexo(p, {})
                prekur += 1
                impressum_hequr += len(hiq)
                print(f"  {d.name}/{IMPRESSUM}: hiqen {len(hiq)} pa person "
                      f"nga {len(lexime)}")
                if not a["vetem_shiko"]:
                    _kopje(p, vula)
                    for domain in hiq:
                        del lexime[domain]
                    _shkruaj(p, lexime)

        # 2) Gjykimet.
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
            if a["te_gjitha"]:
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
            if a["vetem_shiko"]:
                continue
            _kopje(p, vula)
            for k in hiq:
                del urteile[k]
            _shkruaj(p, urteile)

    print(f"\nskedare te prekur : {prekur}")
    print(f"gjykime te hequra : {gjith_hequr}")
    print(f"gjykime te mbetura: {gjith_mbetur}")
    if a["impressum"]:
        print(f"lexime Impressum-i pa person te hequra: {impressum_hequr}")
    if a["vetem_shiko"]:
        print("\n(asgje nuk u ndryshua)")
    elif gjith_hequr or impressum_hequr:
        print(f"\nKopjet e ruajtjes: *.para-{vula}")
        print("Hapi tjeter: nis zinxhirin per keto zona - ai gjykon dhe "
              "lexon vetem ate qe mungon.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
