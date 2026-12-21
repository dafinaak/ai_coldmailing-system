#!/usr/bin/env python3
"""Phase 3: the free sources into the Lead Engine database, and the report
of gaps.

    .venv/bin/python werkzeuge/lead-engine-discover.py overture --dry-run
    .venv/bin/python werkzeuge/lead-engine-discover.py overture
    .venv/bin/python werkzeuge/lead-engine-discover.py common-crawl \
        --crawl CC-MAIN-2026-47
    .venv/bin/python werkzeuge/lead-engine-discover.py osm \
        --file laeufe/lead-engine/osm/germany-latest.osm.pbf
    .venv/bin/python werkzeuge/lead-engine-discover.py gap-report --zone 30

Needs the running Lead Engine database (werkzeuge/lead-engine-stack.sh up
db), except with --dry-run. Nothing is paid, nothing is sent. How it works
is described in lead_engine/discover_command.py and lead_engine/discovery.py.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import discover_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(discover_command.main())
