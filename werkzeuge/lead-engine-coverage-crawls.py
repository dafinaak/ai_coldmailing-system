#!/usr/bin/env python3
"""Lead Engine, phase 0, step 0.1c, second part: does the Impressum coverage
of the zone 30 firms grow when older crawls are added? (15.12.2026)

    .venv/bin/python werkzeuge/lead-engine-coverage-crawls.py \
        CC-MAIN-2026-47 CC-MAIN-2026-43 CC-MAIN-2026-39

Only the .de firms (three quarters of zone 30): their index files are on
disk (werkzeuge/lead-engine-cc-index.py --crawl X --fetch all), so this asks
the archive nothing. For each crawl, and for the crawls together: how many
firms have any page, an Impressum page, an Impressum or Kontakt page. The
test set is the one of werkzeuge/lead-engine-coverage.py (step 0.1c).

Writes to laeufe/lead-engine/phase0/ (not in git):
  coverage-crawls-<stamp>.json   the numbers
  coverage-crawls-<stamp>.csv    one line per domain: Impressum per crawl
"""
import argparse
import csv
import importlib.util
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import duckdb

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from lead_engine import coverage as cov  # noqa: E402

INDEX = PROJEKT / "laeufe" / "lead-engine" / "cc-index"
OUT = PROJEKT / "laeufe" / "lead-engine" / "phase0"


def coverage_tool():
    """werkzeuge/lead-engine-coverage.py, for its test set (same firms as 0.1c)."""
    spec = importlib.util.spec_from_file_location(
        "lead_engine_coverage_tool", PROJEKT / "werkzeuge" / "lead-engine-coverage.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def share(domains, found, key) -> list:
    hits = sum(1 for d in domains if d in found and (found[d][key] if key else True))
    return [hits, round(100 * hits / len(domains), 1) if domains else 0.0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("crawls", nargs="+", help="crawl ids, newest first")
    args = ap.parse_args()

    tool = coverage_tool()
    final, passed, every = tool.test_set()
    de = sorted(d for d in set(every) | {d for s in final.values() for d in s}
                if d.endswith(".de"))
    groups = {f"{p} (known)": sorted(d for d in final[p] | passed[p] if d.endswith(".de"))
              for p in tool.LISTS}
    groups.update({f"{p} (FERTIG only)": sorted(d for d in final[p] if d.endswith(".de"))
                   for p in tool.LISTS})
    groups["every zone 30 firm"] = sorted(d for d in every if d.endswith(".de"))
    print(f".de domains: {len(de)}")

    con = duckdb.connect()
    found = {}
    for crawl in args.crawls:
        files = [str(INDEX / crawl / Path(f["url"]).name)
                 for f in json.loads((INDEX / crawl / "de-files.json").read_text())]
        missing = [f for f in files if not Path(f).exists()]
        if missing:
            print(f"STOP: {crawl}: {len(missing)} of the .de index files are not on disk")
            return 1
        started = time.monotonic()
        found[crawl] = cov.archive_coverage(con, files, de)
        print(f"{crawl}: {len(files)} files, looked up in {time.monotonic() - started:.0f} s")
    together = cov.combine(found.values())

    result = {"when": datetime.now().isoformat(timespec="seconds"), "crawls": args.crawls,
              "groups": {}}
    for name, domains in groups.items():
        result["groups"][name] = {
            "firms": len(domains),
            "impressum": {c: share(domains, found[c], "impressum") for c in args.crawls},
            "together": {"in_archive": share(domains, together, None),
                         "impressum": share(domains, together, "impressum"),
                         "impressum_or_kontakt": share(
                             domains, {d: {"x": v["impressum"] or v["kontakt"]}
                                       for d, v in together.items()}, "x")}}

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (OUT / f"coverage-crawls-{stamp}.json").write_text(json.dumps(result, indent=1))
    with (OUT / f"coverage-crawls-{stamp}.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["domain"] + [f"impressum {c}" for c in args.crawls]
                        + ["impressum together", "in archive together"])
        for d in de:
            writer.writerow([d] + [bool(found[c].get(d, {}).get("impressum")) for c in args.crawls]
                            + [bool(together.get(d, {}).get("impressum")), d in together])

    short = [c.removeprefix("CC-MAIN-") for c in args.crawls]
    print("\nImpressum page, .de firms only")
    print(f"  {'group':22} {'firms':>5}  " + "  ".join(f"{s:>12}" for s in short)
          + f"  {'together':>12}  {'in archive':>12}  {'Imp.+Kontakt':>12}")
    for name, g in result["groups"].items():
        cells = [g["impressum"][c] for c in args.crawls] + [
            g["together"]["impressum"], g["together"]["in_archive"],
            g["together"]["impressum_or_kontakt"]]
        print(f"  {name:22} {g['firms']:5}  "
              + "  ".join(f"{k:5} {p:5.1f}%" for k, p in cells))
    print(f"written: {OUT / f'coverage-crawls-{stamp}.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
