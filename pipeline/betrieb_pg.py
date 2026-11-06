"""What every Postgres store in the `betrieb` schema needs: the URL, a
connection that fails loudly, and a schema name that cannot inject SQL.

Phase 6, step 6b onwards (05.11.2026). The earlier steps (CRM, history,
identity, companies, blocklist) each carry their own copy of these three
pieces; they are left as they are - changing proven code to tidy it up is
not what this phase is for. The stores added from here on share this one.

Each store keeps its own module-level ABLAGE / SCHEMA / URL so that tests
can switch exactly one store without touching the others, the same way
tests/conftest.py does for the earlier steps.
"""
from __future__ import annotations

import os

DATEI = "datei"
POSTGRES = "postgres"


class NichtErreichbar(RuntimeError):
    """Postgres does not answer.

    Never turned into an empty result: an empty user list, an empty set
    of drafts or an empty judgement pool all look like a real state, and
    the system would carry on under that wrong state.
    """


def schema_pruefen(schema: str) -> str:
    if not schema or not schema.replace("_", "").isalnum():
        raise ValueError(f"Kein gueltiger Schemaname: {schema!r}")
    return schema


def ablage_pruefen(ablage: str) -> str:
    if ablage not in (DATEI, POSTGRES):
        raise ValueError(f"Unbekannte Ablage: {ablage!r}")
    return ablage


def url(fest: str | None, was: str) -> str:
    """The URL a store was given, or the one from the environment.

    `was` names the store in the error, so the message says which part of
    the system stopped and why - not just "no URL".
    """
    if fest:
        return fest
    gefunden = (os.environ.get("POSTGRES_SYNC_URL")
                or os.environ.get("POSTGRES_URL"))
    if not gefunden:
        raise NichtErreichbar(
            f"{was} liegt seit dem 05.11.2026 in Postgres, aber weder "
            f"POSTGRES_SYNC_URL noch POSTGRES_URL ist gesetzt.")
    return gefunden


def verbindung(fest_url: str | None, was: str):
    import psycopg

    try:
        return psycopg.connect(url(fest_url, was), connect_timeout=5)
    except psycopg.OperationalError as fehler:
        raise NichtErreichbar(
            f"{was}: Postgres ist nicht erreichbar ({fehler})") from fehler
