#!/usr/bin/env python3
"""Hiq firmat IT nga listat e nje grupi synimi.

Dafina, 15.10.2026: "qka tken zona IT largoj ne fund se sna duhen".

Perdorimi:
    .venv/bin/python werkzeuge/it-firmat-jashte.py --zielgruppe=prozess
    .venv/bin/python werkzeuge/it-firmat-jashte.py --zielgruppe=prozess --hiq

Pa `--hiq` vetem i tregon. Me `--hiq` i LEVIZ te nje flete e re
"IT - hequr" te po ai skedar - nuk i fshin. Nje rresht i fshire nuk
shihet me; nje rresht i levizur shihet, dhe mund te kthehet.

Gjykimi vjen nga `pipeline.it_erkennung`, qe lexon emrin, kategorite e
hartes dhe urtimin e faqes. Kategoria e Google-it nuk vendos vetvetiu -
rregulli i Dafines i 03.09.2026.
"""
import glob
import json
import re
import sys
from pathlib import Path

import openpyxl

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.it_erkennung import ist_it_firma  # noqa: E402
from pipeline.zielgruppen import zielgruppe  # noqa: E402

ZG = zielgruppe(next((a.split("=", 1)[1] for a in sys.argv[1:]
                      if a.startswith("--zielgruppe=")), "it"))
HIQ = "--hiq" in sys.argv[1:]


def domain(url) -> str:
    return re.sub(r"^https?://(www\.)?", "", str(url or "")).split("/")[0].lower()


def firmat_e_mbledhura() -> dict:
    """{domain: firma} nga te gjitha dosjet e mbledhjes se ketij grupi."""
    pjesa = "" if ZG.schluessel == "it" else f"-{ZG.schluessel}"
    gjetur = {}
    for d in glob.glob(str(PROJEKT / f"laeufe/leadquellen/zona*{pjesa}*/firmen.json")):
        for x in json.loads(Path(d).read_text(encoding="utf-8")):
            if x.get("domain"):
                gjetur[x["domain"]] = x
    return gjetur


def listat_e_fundit() -> list:
    """Nje skedar per dhjeteshe, me i riu."""
    fs = {}
    for f in glob.glob(str(PROJEKT / f"{ZG.listen_prefix}Zonat-*.xlsx")):
        emri = Path(f).name
        dekade = "-".join(emri.split("-")[4:6])
        if dekade not in fs or emri > Path(fs[dekade]).name:
            fs[dekade] = f
    return [fs[k] for k in sorted(fs)]


def main():
    if ZG.schluessel == "it":
        # The IT lists ARE the IT firms. Run on them, this tool moves every
        # row out of "Versandfertig" - on 01.12.2026 it would have moved
        # 1,244 of 1,244, the first time the IT lists were to go through
        # after-collection.sh. It is for the other groups only.
        sys.exit("STOP: --zielgruppe=it - the IT lists are the IT firms "
                 "themselves; this tool is for the other groups "
                 "(prozess, unternehmensberater). Nothing was changed.")
    firmat = firmat_e_mbledhura()
    gjithsej = 0
    for f in listat_e_fundit():
        wb = openpyxl.load_workbook(f)
        sh = wb["Versandfertig"]
        hdr = [c.value for c in sh[1]]
        iw, ifi = hdr.index("Webseite"), hdr.index("Firma")
        jashte = []
        for r in range(sh.max_row, 1, -1):
            vlera = [sh.cell(r, c).value for c in range(1, sh.max_column + 1)]
            if not any(vlera):
                continue
            x = firmat.get(domain(vlera[iw]))
            if not x:
                continue
            ja, arsye = ist_it_firma(x)
            if ja:
                jashte.append((vlera, arsye, str(x.get("profil_typ") or "")))
                if HIQ:
                    sh.delete_rows(r)
        if not jashte:
            print(f"{Path(f).name}: asnje firme IT")
            continue
        gjithsej += len(jashte)
        print(f"{Path(f).name}: {len(jashte)} firma IT")
        for vlera, _, typ in reversed(jashte):
            print(f"   {str(vlera[ifi])[:34]:<36} {typ[:46]}")
        if HIQ:
            emri = "IT - hequr"
            if emri in wb.sheetnames:
                fl = wb[emri]
            else:
                # A new sheet gets its header right away, on row 1. Until
                # 01.12.2026 this asked first whether cell A1 was empty -
                # which created A1, so append() wrote the header on row 2
                # and every "IT - hequr" sheet began with an empty row.
                fl = wb.create_sheet(emri)
                fl.append(hdr + ["Pse u hoq", "Gjykimi"])
            for vlera, arsye, typ in reversed(jashte):
                fl.append(list(vlera) + [arsye, typ])
            # Nr-at rinumerohen, qe lista te mos kete vrima.
            if hdr[:1] == ["Nr"]:
                for nr, r in enumerate(range(2, sh.max_row + 1), 1):
                    sh.cell(r, 1).value = nr
            wb.save(f)
    print(f"\ngjithsej {gjithsej} firma IT"
          + (" - u levizen te fleta 'IT - hequr'" if HIQ
             else " - asgje nuk u ndryshua (pa --hiq)"))


if __name__ == "__main__":
    main()
