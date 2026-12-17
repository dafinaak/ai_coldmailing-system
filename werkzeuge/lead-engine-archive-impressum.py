#!/usr/bin/env python3
"""Lead Engine, phase 0, step 0.1d: zone 30 firms whose website the live
chain could not read - does the archive hold a readable Impressum for them?
(15.12.2026)

    .venv/bin/python werkzeuge/lead-engine-archive-impressum.py

Two groups, from the zone 30 run folders (postal code on the zone's list):
  A  passed the profile, but the live Impressum read failed
     ("impressum i palexueshem"): contacts lost outright;
  B  the live homepage gave no text, so the profile was judged from name
     and category only.

For each firm the newest good Impressum copy is taken from the index on
disk (the .de files, and the rows of other endings that step 0.1c fetched),
then its record is fetched with one range request: one at a time, 2 s
apart, slower after a refusal, and the run stops after three refusals in
a row (cc_index.Brake). "Readable" is the live chain's own rule (pipeline/sources/impressum.py):
at least 300 characters of text and the word "impressum". Free, nothing
paid, nobody contacted besides the archive.

Writes to laeufe/lead-engine/phase0/ (not in git):
  archive-impressum-<stamp>.json / .csv   numbers, one line per firm
  archive-impressum/<domain>.txt           the texts read (for phase 1 tests)
"""
import csv
import json
import re
import sys
import time
import zlib
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb
import requests

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from lead_engine import cc_index  # noqa: E402
from lead_engine import coverage as cov  # noqa: E402
from lead_engine import warc  # noqa: E402
from pipeline.sources.impressum import MIN_TEXTLAENGE, _html_zu_text  # noqa: E402

LEADQUELLEN = PROJEKT / "laeufe" / "leadquellen"
OUT = PROJEKT / "laeufe" / "lead-engine" / "phase0"
INDEX = PROJEKT / "laeufe" / "lead-engine" / "cc-index" / "CC-MAIN-2026-47"
ROLES = re.compile(r"gesch[äa]ftsf[üu]hr|inhaber|vertreten durch|vorstand|gesch[äa]ftsleitung"
                   r"|\bceo\b|managing director|gesellschafter", re.I)


def groups(zone_codes):
    """group -> {domain: profile}."""
    found = {"A": {}, "B": {}}
    for folder in sorted(LEADQUELLEN.iterdir()):
        if not folder.name.startswith("zona30") or "dropcontact" in folder.name:
            continue
        profile = ("Prozess" if "prozess" in folder.name
                   else "UB" if "-ub-" in folder.name else "IT")
        texts = json.loads((folder / "01-webtext.json").read_text())
        for firm in json.loads((folder / "firmen.json").read_text()):
            raw = firm.get("domain") or firm.get("website") or ""
            domain = cov.registered_domain(raw)
            if not domain or str(firm.get("plz") or "") not in zone_codes:
                continue
            if firm.get("profil_passt") is True and \
                    firm.get("impressum_grund") == "impressum i palexueshem":
                found["A"].setdefault(domain, profile)
            key = firm.get("domain")
            if key in texts and len(str(texts[key] or "").strip()) < 80:
                found["B"].setdefault(domain, profile)
    return found


def main() -> int:
    zone_codes = {line.strip() for line in
                  (LEADQUELLEN / "plz-liste-hannover-zona30.txt").read_text().splitlines()
                  if line.strip()}
    found = groups(zone_codes)
    domains = sorted(set(found["A"]) | set(found["B"]))
    files = [str(INDEX / Path(f["url"]).name)
             for f in json.loads((INDEX / "de-files.json").read_text())]
    if (INDEX / "other-tlds.parquet").exists():
        files.append(str(INDEX / "other-tlds.parquet"))
    copies = cov.impressum_copies(duckdb.connect(), files, domains)
    print(f"group A {len(found['A'])}, group B {len(found['B'])}; "
          f"{len(copies)} of {len(domains)} firms have an Impressum copy in the archive",
          flush=True)

    texts_dir = OUT / "archive-impressum"
    texts_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    # one record at a time: slower after a refusal, stop after three in a row
    brake = cc_index.Brake(wait=2, wait_after_failure=60, stop_after=3)
    results, seconds, stopped = {}, [], False
    for number, domain in enumerate(sorted(copies), 1):
        copy = copies[domain]
        started = time.monotonic()
        try:
            raw = warc.fetch_record(copy["warc_filename"], copy["warc_record_offset"],
                                    copy["warc_record_length"], session=session)
        except (RuntimeError, requests.RequestException) as error:
            results[domain] = {"fetched": False, "error": str(error)[-160:]}
            print(f"  FAILED {domain}: {str(error)[-160:]}", flush=True)
            wait = brake.failed()
            if wait is None:
                stopped = True
                print(f"  STOPPED after {brake.in_a_row} failed requests in a row: the archive "
                      f"refuses. {len(copies) - number} records not read; run again later.",
                      flush=True)
                break
            time.sleep(wait)
            continue
        seconds.append(time.monotonic() - started)
        try:
            page = warc.parse_record(raw)
        except (OSError, EOFError, ValueError, zlib.error) as error:
            # the archive answered; the record itself does not unpack
            results[domain] = {"fetched": False, "error": f"unreadable record: {error}"[:160]}
            time.sleep(brake.ok())
            continue
        text = _html_zu_text(page["html"])
        (texts_dir / f"{domain}.txt").write_text(text)
        results[domain] = {
            "fetched": page["status"] == 200, "status": page["status"],
            "chars": len(text),
            "readable": len(text) >= MIN_TEXTLAENGE and "impressum" in text.casefold(),
            "role_word": bool(ROLES.search(text)),
            "zone_code": any(code in text for code in zone_codes),
            "copy_date": copy["fetch_time"][:10], "path": copy["url_path"]}
        if number % 25 == 0:
            print(f"  {number}/{len(copies)} read", flush=True)
        time.sleep(brake.ok())

    summary = {"when": datetime.now().isoformat(timespec="seconds"),
               "seconds_per_record": round(sum(seconds) / len(seconds), 2) if seconds else None,
               "stopped_by_archive": stopped,
               "records_tried": len(results), "records_with_copy": len(copies),
               "groups": {}}
    for name, members in found.items():
        by_profile = defaultdict(int)
        for profile in members.values():
            by_profile[profile] += 1
        rows = [results.get(d) for d in members if d in copies]

        def count(key):
            return sum(1 for r in rows if r and r.get(key))
        summary["groups"][name] = {
            "firms": len(members), "by_profile": dict(by_profile),
            "impressum_copy": sum(1 for d in members if d in copies),
            "fetched": count("fetched"), "readable": count("readable"),
            "readable_with_role_word": sum(1 for r in rows if r and r.get("readable")
                                           and r.get("role_word")),
            "readable_with_zone_code": sum(1 for r in rows if r and r.get("readable")
                                           and r.get("zone_code"))}

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (OUT / f"archive-impressum-{stamp}.json").write_text(json.dumps(summary, indent=1))
    with (OUT / f"archive-impressum-{stamp}.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["domain", "group", "profile", "copy", "fetched", "readable",
                         "role_word", "zone_code", "copy_date", "path"])
        for domain in domains:
            r = results.get(domain, {})
            group = "+".join(g for g in ("A", "B") if domain in found[g])
            profile = found["A"].get(domain) or found["B"].get(domain)
            writer.writerow([domain, group, profile, domain in copies, r.get("fetched"),
                             r.get("readable"), r.get("role_word"), r.get("zone_code"),
                             r.get("copy_date"), r.get("path")])

    print(f"\nseconds per record: {summary['seconds_per_record']}")
    print("group  firms  Impressum copy  fetched  readable  +role word  +zone code")
    for name, g in summary["groups"].items():
        print(f"  {name}    {g['firms']:5}  {g['impressum_copy']:14}  {g['fetched']:7}  "
              f"{g['readable']:8}  {g['readable_with_role_word']:10}  "
              f"{g['readable_with_zone_code']:10}   {g['by_profile']}")
    print(f"written: {OUT / f'archive-impressum-{stamp}.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
