#!/usr/bin/env python3
"""Phase 9 of the Lead Engine: the monthly refresh and the regular work.
Only free work that touches nobody outside; everything that costs money or
reaches somebody waits for Dafina's word.

    .venv/bin/python werkzeuge/lead-engine-monthly.py plan --offline
    .venv/bin/python werkzeuge/lead-engine-monthly.py tick
    .venv/bin/python werkzeuge/lead-engine-monthly.py status
    .venv/bin/python werkzeuge/lead-engine-monthly.py resume --by Dafina
    .venv/bin/python werkzeuge/lead-engine-monthly.py monitor --notify

What it does and its exit codes: lead_engine/monthly_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import monthly_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(monthly_command.main())
