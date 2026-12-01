#!/usr/bin/env python3
"""Did the Overpass/OSM step of this zone fail? Exit 1 if yes, 0 if not.

    .venv/bin/python -I werkzeuge/osm-broken.py <zone> [<target group>]

Overpass answers 500/504 with ZERO firms without stopping the chain - the
error only sits in `quellen_fehler` of sammelbericht.json. A missing folder
or report counts as broken too. The folder name comes from the target
group (pipeline/zielgruppen.py). Read only.
"""
import glob
import json
import os
import sys

sys.path.insert(0, ".")
from pipeline.zielgruppen import zielgruppe  # noqa: E402


def main() -> int:
    zone = sys.argv[1]
    group = sys.argv[2] if len(sys.argv) > 2 else "it"
    folders = sorted(glob.glob("laeufe/leadquellen/"
                               + zielgruppe(group).lauf_glob(zone, "overpass")))
    if not folders:
        print("no folder")
        return 1
    folder = folders[-1]
    report = os.path.join(folder, "sammelbericht.json")
    if not os.path.exists(report):
        print(f"{folder}: no sammelbericht")
        return 1
    with open(report, encoding="utf-8") as f:
        errors = json.load(f).get("quellen_fehler") or {}
    with open(os.path.join(folder, "firmen.json"), encoding="utf-8") as f:
        firms = len(json.load(f))
    print(f"{os.path.basename(folder)}: {firms} firms, errors: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
