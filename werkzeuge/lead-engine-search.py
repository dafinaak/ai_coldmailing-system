#!/usr/bin/env python3
"""Phase 7 of the Lead Engine: the searches and the lists - the table of
postcodes behind a region, a search with its exclusions, a list written for
the team, the saved searches. No mail is sent.

    .venv/bin/python werkzeuge/lead-engine-search.py postcodes \\
        --plz-koordinaten
    .venv/bin/python werkzeuge/lead-engine-search.py find --profile it \\
        --zone 30 --show 20
    .venv/bin/python werkzeuge/lead-engine-search.py export --profile it \\
        --zone 30 --name "Zona 30"
    .venv/bin/python werkzeuge/lead-engine-search.py searches

What it does and its exit codes: lead_engine/search_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import search_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(search_command.main())
