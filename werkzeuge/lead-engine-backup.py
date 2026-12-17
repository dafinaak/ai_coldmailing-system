#!/usr/bin/env python3
"""Back up the Lead Engine database and prove that the backup comes back.

    .venv/bin/python werkzeuge/lead-engine-backup.py
                                    make a backup and check it
    .venv/bin/python werkzeuge/lead-engine-backup.py --no-check
                                    only make it
    .venv/bin/python werkzeuge/lead-engine-backup.py --check FILE.dump
                                    check an older one

Needs the running database container (werkzeuge/lead-engine-stack.sh up db).
The backup goes to laeufe/lead-engine/backups/ (not in git); how it works
is described in lead_engine/backup.py.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import backup  # noqa: E402

if __name__ == "__main__":
    sys.exit(backup.main())
