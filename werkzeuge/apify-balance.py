#!/usr/bin/env python3
"""How much the Apify cycle has used, and how much room is left to the limit.

    .venv/bin/python werkzeuge/apify-balance.py            readable line
    .venv/bin/python werkzeuge/apify-balance.py --room     only the room in $

Read only (GET /v2/users/me/limits): starts nothing, costs nothing.
werkzeuge/zones-run.sh asks it before every zone, so that no Maps run hits
the limit half-way. Needs APIFY_API_KEY in the environment (.env).
"""
import os
import sys
import time

import requests


def main() -> int:
    token = os.environ["APIFY_API_KEY"]
    error = None
    for attempt in range(1, 6):
        try:
            data = requests.get(
                f"https://api.apify.com/v2/users/me/limits?token={token}",
                timeout=60).json()["data"]
        except Exception as exc:      # noqa: BLE001 - retried, then loud
            error = exc
            time.sleep(3 * attempt)
            continue
        limit = data["limits"]["maxMonthlyUsageUsd"]
        used = data["current"]["monthlyUsageUsd"]
        if sys.argv[1:] == ["--room"]:
            print(f"{limit - used:.2f}")
        else:
            print(f"limit {limit} $ | used {used:.2f} $ | "
                  f"room {limit - used:.2f} $")
        return 0
    print(f"STOP: Apify state not read after 5 attempts: {error}",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
