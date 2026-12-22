#!/usr/bin/env python3
"""Phase 8 of the Lead Engine: a list a person has looked at, uploaded into
a campaign a person made in Instantly - and Dafina's word for the start,
written down. Starts no campaign: Dafina starts it in Instantly.

    .venv/bin/python werkzeuge/lead-engine-instantly.py review \\
        --export 12 --by Dafina
    .venv/bin/python werkzeuge/lead-engine-instantly.py push \\
        --review 3 --campaign <id> --by Dafina --dry-run
    .venv/bin/python werkzeuge/lead-engine-instantly.py send-approval \\
        --campaign <id> --by Dafina
    .venv/bin/python werkzeuge/lead-engine-instantly.py status

What it does and its exit codes: lead_engine/push_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import push_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(push_command.main())
