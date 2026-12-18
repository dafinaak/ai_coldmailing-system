"""Print the source and enrichment report for every zone, or for one.

Jira AP-215 (which source brought which companies) and AP-216 (from the
companies down to the e-mails, with AI cost and Dropcontact credits). Since
10.12.2026 (Overture plan, C4) per profile, with Overture: what each source
shares with the others, each combination of sources, and which combination
found the firm of each contact on the zone's newest final list.

Usage:
    .venv/bin/python werkzeuge/zone-source-report.py
        every zone of every profile
    .venv/bin/python werkzeuge/zone-source-report.py --zone=36
        one zone, every profile
    .venv/bin/python werkzeuge/zone-source-report.py --zone=36 --zielgruppe=it
        one zone, one profile (it, prozess, unternehmensberater)

Read-only: it reads the folders under laeufe/leadquellen/, the final lists
in the project folder and the credit history, and changes nothing. What the
numbers mean: pipeline/zone_sources.py.
"""
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import zonen  # noqa: E402
from pipeline.zielgruppen import ZIELGRUPPEN  # noqa: E402
from pipeline.zone_sources import (  # noqa: E402
    NoFolders, final_contacts, format_enrichment, format_final_contacts,
    format_report, zone_enrichment_report, zone_source_report)

LEADQUELLEN = PROJEKT / "laeufe" / "leadquellen"
LISTS = PROJEKT    # the final lists lie in the project folder
DATEN = PROJEKT    # the credit history (pipeline.guthaben)


def main(argv=None) -> int:
    zone, profiles = None, list(ZIELGRUPPEN)
    for arg in sys.argv[1:] if argv is None else argv:
        if arg.startswith("--zone="):
            zone = arg.split("=", 1)[1].strip()
        elif arg.startswith("--zielgruppe="):
            key = arg.split("=", 1)[1].strip()
            if key not in ZIELGRUPPEN:
                sys.exit(f"Unknown profile {key!r} - known: "
                         f"{', '.join(ZIELGRUPPEN)}")
            profiles = [key]
        else:
            sys.exit(f"Unknown argument: {arg}")
    for profile in profiles:
        name = ZIELGRUPPEN[profile].name
        zones = [zone] if zone else sorted(zonen.ZONEN_JE_ZIELGRUPPE[profile])
        for number in zones:
            try:
                report = zone_source_report(number, LEADQUELLEN,
                                            profile=profile)
            except NoFolders:
                print(f"Zone {number} ({name}): no collection folder of this "
                      f"profile yet - nothing to count")
                print()
                continue
            print(format_report(report))
            print(format_final_contacts(final_contacts(
                number, LEADQUELLEN, profile=profile, lists_dir=LISTS)))
            print(format_enrichment(zone_enrichment_report(
                number, LEADQUELLEN, daten_dir=DATEN, profile=profile)))
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
