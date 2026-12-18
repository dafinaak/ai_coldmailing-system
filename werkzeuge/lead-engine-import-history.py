#!/usr/bin/env python3
"""Phase 2: the old chain's data into the Lead Engine database.

    .venv/bin/python werkzeuge/lead-engine-import-history.py --dry-run
                                    read and plan: the numbers, nothing written
    .venv/bin/python werkzeuge/lead-engine-import-history.py
                                    back up, import, check

Reads the old chain's Postgres only with its read-only role
(POSTGRES_READ_URL in .env), and the Dropcontact register and Oliver's list
from laeufe/. Needs the running Lead Engine database
(werkzeuge/lead-engine-stack.sh up db). Nothing is paid, nothing is sent.
How it works is described in lead_engine/history_import.py.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import history_import  # noqa: E402

if __name__ == "__main__":
    sys.exit(history_import.main())
