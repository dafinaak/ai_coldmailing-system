#!/usr/bin/env python3
"""Phase 4 of the Lead Engine: the Impressum pages, read with rules.

    .venv/bin/python werkzeuge/lead-engine-impressum.py fetch --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py read --zone 30
    .venv/bin/python werkzeuge/lead-engine-impressum.py compare --zone 30

What it does and its exit codes: lead_engine/impressum_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import impressum_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(impressum_command.main())
