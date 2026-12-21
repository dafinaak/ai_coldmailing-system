#!/usr/bin/env python3
"""Phase 6 of the Lead Engine: the addresses of the heads - their mail
servers, the formats, the guesses, the checks, the fallback to Dropcontact
and what Instantly saw. No mail is sent.

    .venv/bin/python werkzeuge/lead-engine-emails.py mx --zone 30
    .venv/bin/python werkzeuge/lead-engine-emails.py learn
    .venv/bin/python werkzeuge/lead-engine-emails.py backtest
    .venv/bin/python werkzeuge/lead-engine-emails.py candidates --zone 30
    .venv/bin/python werkzeuge/lead-engine-emails.py verify --zone 30 \\
        --dry-run

What it does and its exit codes: lead_engine/emails_command.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine import emails_command  # noqa: E402

if __name__ == "__main__":
    sys.exit(emails_command.main())
