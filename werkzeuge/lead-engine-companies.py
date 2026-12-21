#!/usr/bin/env python3
"""Phase 5 of the Lead Engine: the firms, their merges, their home pages and
their profiles.

    .venv/bin/python werkzeuge/lead-engine-companies.py profiles
    .venv/bin/python werkzeuge/lead-engine-companies.py create --zone 30
    .venv/bin/python werkzeuge/lead-engine-companies.py merge --dry-run
    .venv/bin/python werkzeuge/lead-engine-companies.py classify --zone 30 \\
        --dry-run

What it does and its exit codes: lead_engine/companies_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import companies_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(companies_command.main())
