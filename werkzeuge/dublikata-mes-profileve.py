#!/usr/bin/env python3
"""A ka te njejtin njeri ne dy profile synimi te ndryshme?

Cdo profil ka listat e veta dhe porten e vet te dublikatave. Mes
profileve nuk kontrollonte asnje vegel: `listen-pruefung.py` shikon
vetem brenda njeri profili. Po dergohen te tre, i njejti njeri mund te
marre dy a tri email nga e njejta firme jone - pikerisht gabimi i
17.08.2026, tash mes profileve.

Perdorimi:
    .venv/bin/python werkzeuge/dublikata-mes-profileve.py

Numerohet vetem fleta "Versandfertig": "IT - hequr" nuk dergohet.
Krahasohet email-i dhe cifti njeri+firme - i njejti njeri me dy adresa
po prape ne dy lista eshte dy email per te njejtin njeri.

Nga 22.12.2026 (faza 8, V11) lexohen edhe listat e Lead Engine-it, te
laeufe/lead-engine/exports/ ("...-LE-....xlsx"): secila liste me vete,
sic e ka lene njeriu qe e kontrolloi. Ato kane 24 kolonat pa "Zona";
te gjetjet dalin me zonen "LE".

Vetem lexon. Asgje nuk ndryshohet, asnje email nuk dergohet.
Dalja: 0 pa perplasje, 1 me perplasje.
"""
import glob
import os
import sys
from pathlib import Path

import openpyxl

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.zielgruppen import ZIELGRUPPEN  # noqa: E402

# Kolonat e listave te gatshme (shih zona32-itliste-final.py).
FIRMA, PERSON, EMAIL, ZONA = 2, 3, 5, 25
# Lexohen sipas numrit, prandaj kontrollohet koka. Pa kete, njeri
# kolone e shtuar ne liste do ta bente kete vegel te krahasoje fusha
# bosh - dhe te thote "pa perplasje" per cdo liste. Nje kalim i rreme
# ne heshtje eshte me keq se asnje kontroll.
KOKA = {FIRMA: "Firma", PERSON: "Person", EMAIL: "E-Mail", ZONA: "Zona"}
# Listat e Lead Engine-it (faza 8, V11): te njejtat kolona, pa "Zona".
# Brenda PROJEKT-it, e llogaritur kur lexohet (testet e zhvendosin).
LE_DOSJA = Path("laeufe") / "lead-engine" / "exports"
KOKA_LE = {FIRMA: "Firma", PERSON: "Person", EMAIL: "E-Mail"}


def koka_e_pritur(ws, skedari: str, koka_e_duhur=None) -> None:
    """Ndalet me ze nese kolonat nuk rrine ku i presim."""
    koka = [c.value for c in next(ws.iter_rows(max_row=1))]
    for nr, emri in (koka_e_duhur or KOKA).items():
        ka = koka[nr - 1] if len(koka) >= nr else None
        if ka != emri:
            sys.exit(f"{skedari}: kolona {nr} duhet te jete {emri!r}, "
                     f"po eshte {ka!r}. Formati i listes ndryshoi - "
                     f"ndreqe KOKA te kjo vegel para se t'i besohet.")


def listat(prefix: str) -> list:
    """Nje skedar per dhjeteshe, me i riu."""
    me_i_riu = {}
    for f in glob.glob(str(PROJEKT / f"{prefix}Zonat-*.xlsx")):
        dekade = "-".join(os.path.basename(f).split("-")[4:6])
        if dekade not in me_i_riu or f > me_i_riu[dekade]:
            me_i_riu[dekade] = f
    return [me_i_riu[k] for k in sorted(me_i_riu)]


def listat_le(prefix: str) -> list:
    """Listat e Lead Engine-it te ketij profili: secila me vete."""
    return sorted(glob.glob(str(PROJEKT / LE_DOSJA /
                                f"{prefix}*-LE-*.xlsx")))


def kontaktet(prefix: str) -> tuple:
    """({email: rreshti}, {(njeri, firma): rreshti}, numri i rreshtave)"""
    sipas_email, sipas_njeri, n = {}, {}, 0
    skedaret = ([(f, KOKA, False) for f in listat(prefix)]
                + [(f, KOKA_LE, True) for f in listat_le(prefix)])
    for f, koka_e_duhur, nga_le in skedaret:
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        if "Versandfertig" not in wb.sheetnames:
            continue
        koka_e_pritur(wb["Versandfertig"], os.path.basename(f), koka_e_duhur)
        for r in wb["Versandfertig"].iter_rows(min_row=2, values_only=True):
            if not r or not r[EMAIL - 1]:
                continue
            n += 1
            zona = ("LE" if nga_le else
                    r[ZONA - 1] if len(r) >= ZONA else "?")
            vlera = (r[FIRMA - 1], r[PERSON - 1], zona,
                     os.path.basename(f))
            sipas_email.setdefault(str(r[EMAIL - 1]).strip().casefold(), vlera)
            njeri = str(r[PERSON - 1] or "").strip().casefold()
            firma = str(r[FIRMA - 1] or "").strip().casefold()
            if njeri and firma:
                sipas_njeri.setdefault((njeri, firma), vlera)
    return sipas_email, sipas_njeri, n


def main() -> int:
    te_gjitha = {}
    for k, zg in ZIELGRUPPEN.items():
        em, nj, n = kontaktet(zg.listen_prefix)
        te_gjitha[k] = (em, nj)
        print(f"{zg.name:<34} {n:>5} kontakte  "
              f"({len(listat(zg.listen_prefix))} lista, "
              f"{len(listat_le(zg.listen_prefix))} nga Lead Engine)")
    print()

    gjetje = 0
    celesat = sorted(te_gjitha)
    for i, a in enumerate(celesat):
        for b in celesat[i + 1:]:
            for emri, idx in (("i njejti email", 0),
                              ("i njejti njeri te e njejta firme", 1)):
                perbashket = set(te_gjitha[a][idx]) & set(te_gjitha[b][idx])
                if not perbashket:
                    continue
                gjetje += len(perbashket)
                print(f"!! {a} <-> {b}: {len(perbashket)} x {emri}")
                for c in sorted(perbashket, key=str)[:20]:
                    va, vb = te_gjitha[a][idx][c], te_gjitha[b][idx][c]
                    print(f"   {str(c)[:44]:<46} {va[0]} (zona {va[2]}) | "
                          f"{vb[0]} (zona {vb[2]})")

    print()
    if gjetje:
        print(f"GJETJE: {gjetje} perplasje mes profileve - duhen hequr "
              f"para dergimit")
        return 1
    print("Pa perplasje: asnje njeri nuk eshte ne dy profile.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
