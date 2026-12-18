"""Asking Reacher whether a mailbox exists - for now only about addresses
that cannot exist.

Reacher (service "reacher" of the stack) finds out whether a mailbox is
there by talking to the mail server of the address, without sending mail.

Until two things are settled, no real mail server is asked (phase 1 plan,
15.12.2026):

- a server with port 25 open and reverse DNS;
- Dafina's word.

(The third one, the licence, was settled on 16.12.2026: Reacher is under
the MIT licence, also the version we run, v0.11.11.)

So check() refuses every address that could exist. It passes on only
addresses ending in ".invalid": that ending is reserved and can never exist
(RFC 2606, RFC 6761), so Reacher finds no mail server and opens no
connection. The switch LEAD_ENGINE_REACHER_REAL_CHECKS lifts the refusal;
it is off unless somebody turns it on.

    python -m lead_engine.reacher selftest    ask about test@example.invalid
    python -m lead_engine.reacher version

Both are meant to run inside the stack, where Reacher is reachable:

    docker exec lead-engine-api python -m lead_engine.reacher selftest
"""
import json
import sys

import requests

from lead_engine import settings

RESERVED_ENDING = ".invalid"
SELFTEST_ADDRESS = "test@example.invalid"
# The throttled endpoint, on purpose: the ceiling set in the stack file is
# a second safety net under our own limits.
CHECK = "/v1/check_email"


class Refused(RuntimeError):
    """A real mail server would have been asked, and that is not allowed."""


class ReacherError(RuntimeError):
    """Reacher did not answer, or not in a way that can be used.

    Never to be read as "the address is invalid": an address would be
    thrown away because the service had a bad moment.
    """


def cannot_exist(address: str) -> bool:
    """An address in the reserved ".invalid" domain."""
    name, _, domain = address.strip().rpartition("@")
    return bool(name) and domain.lower().endswith(RESERVED_ENDING)


def _asked(http, method, url, timeout, **more):
    try:
        answer = getattr(http, method)(url, timeout=timeout, **more)
    except requests.RequestException as error:
        raise ReacherError(
            f"Reacher is not reachable at {url}: {type(error).__name__}"
        ) from error
    if answer.status_code != 200:
        raise ReacherError(
            f"Reacher answered {answer.status_code}: {answer.text[:200]}")
    try:
        return answer.json()
    except ValueError:
        raise ReacherError("the answer of Reacher was not understood: "
                           f"{answer.text[:200]}") from None


def check(address: str, *, loaded=None, http=requests, timeout=90) -> dict:
    """What Reacher says about an address: its status and the full answer.

    Refused, before anything is sent, for every address that could exist -
    unless the switch for real checks is on.
    """
    loaded = settings.load() if loaded is None else loaded
    address = address.strip()
    if not cannot_exist(address) and not loaded.reacher_real_checks:
        raise Refused(
            f"only addresses ending in {RESERVED_ENDING} may be checked: "
            "real mail servers are not asked while "
            f"{settings.PREFIX}REACHER_REAL_CHECKS is off")
    raw = _asked(http, "post", loaded.reacher_url + CHECK, timeout,
                 json={"to_email": address})
    if not isinstance(raw, dict) or "is_reachable" not in raw:
        raise ReacherError("the answer of Reacher was not understood: "
                           f"{str(raw)[:200]}")
    return {"address": address, "status": raw["is_reachable"], "raw": raw}


def version(*, loaded=None, http=requests, timeout=5) -> str:
    loaded = settings.load() if loaded is None else loaded
    raw = _asked(http, "get", loaded.reacher_url + "/version", timeout)
    if not isinstance(raw, dict) or "version" not in raw:
        raise ReacherError("the answer of Reacher was not understood: "
                           f"{str(raw)[:200]}")
    return raw["version"]


def selftest(*, loaded=None, http=requests) -> dict:
    """Ask about the reserved address. The only harmless answer: invalid,
    and no mail server known - so none can have been asked."""
    answer = check(SELFTEST_ADDRESS, loaded=loaded, http=http)
    raw = answer["raw"]
    if answer["status"] != "invalid":
        raise ReacherError(f"expected invalid for {SELFTEST_ADDRESS}, got "
                           f"{answer['status']!r}")
    mail_servers = (raw.get("mx") or {}).get("records") or []
    if mail_servers:
        raise ReacherError("Reacher names a mail server for a domain that "
                           f"cannot exist: {mail_servers}")
    smtp_step = (((raw.get("debug") or {}).get("smtp") or {})
                 .get("verif_method") or {}).get("type")
    return {"address": answer["address"], "status": answer["status"],
            "mail_servers": mail_servers, "smtp_step": smtp_step}


def main(argv=None, *, loaded=None, http=requests) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    try:
        if words == ["selftest"]:
            print(json.dumps(selftest(loaded=loaded, http=http), indent=2))
        elif words == ["version"]:
            print(version(loaded=loaded, http=http))
        else:
            print(__doc__)
            return 2
    except (ReacherError, Refused, settings.SettingsError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
