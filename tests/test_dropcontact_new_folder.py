"""`--new-folder` for werkzeuge/zona32-dropcontact.py (01.12.2026).

Dropcontact keeps the answers of a batch only for some weeks. On 01.12.2026
it answered "Request not ready yet" without end for the batches of October,
and a run in a zone's OLD folder fetches that folder's paid batches again
before it asks anyone - so the IT run waited 15 minutes on zone 30 and
would have stopped there, and in 21 more zones after it. It was stopped
before anything was sent.

With `--new-folder` the run writes into a folder of its own: the name of
the zone's folder, today's date. The old folder is then simply part of the
register - its answers come from disk - and only new people are asked. The
final list joins every Dropcontact folder of the zone.

Nothing is sent to Dropcontact here; the register is read from folders
built in a temporary directory.
"""
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
TODAY = date.today().isoformat()


def load_tool(monkeypatch, *flags):
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    # Whether the source data of a zone is on this machine is another gate.
    monkeypatch.setattr("pipeline.zone_sources.fehlende_quellen",
                        lambda *args, **kwargs: [])
    spec = importlib.util.spec_from_file_location(
        "tool_zone_dropcontact_new_folder",
        PROJECT / "werkzeuge/zona32-dropcontact.py")
    module = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = ["zona32-dropcontact.py", *flags]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = old
    return module


def test_without_the_switch_the_zone_folder_stays(monkeypatch):
    tool = load_tool(monkeypatch, "--zone=30", "--zielgruppe=it")
    assert tool.LAUF.name == tool.ZONEN["30"]["lauf"]


@pytest.mark.parametrize("group, zone, prefix", [
    ("it", "30", "zona30-dropcontact-"),
    ("unternehmensberater", "30", "zona30-ub-dropcontact-"),
    # A corner keeps the name of its main zone, whose list takes it in.
    ("it", "414", "zona41-dropcontact-cep-"),
])
def test_with_the_switch_only_the_date_changes(monkeypatch, group, zone,
                                               prefix):
    tool = load_tool(monkeypatch, f"--zone={zone}", f"--zielgruppe={group}",
                     "--new-folder")
    assert tool.LAUF.name == prefix + TODAY
    assert tool.LAUF.parent.name == "leadquellen"


def contact(first, last):
    domain = f"{last.lower()}.de"
    return {"firma": {"name": f"{last} GmbH", "website": f"https://{domain}/",
                      "domain": domain},
            "person": {"vorname": first, "nachname": last}}


def test_an_answer_in_the_zones_old_folder_is_not_asked_again(
        monkeypatch, tmp_path):
    # Zone 30's folder of October: Anna Alt was asked 41 days ago and found.
    old = tmp_path / "laeufe/leadquellen/zona30-dropcontact-2026-10-21"
    old.mkdir(parents=True)
    asked_on = (date.today() - timedelta(days=41)).isoformat()
    (old / "request-id.json").write_text(json.dumps({
        "request_id": "old", "zeit": f"{asked_on}T09:02:28",
        "gesendet": [{"first_name": "Anna", "last_name": "Alt",
                      "website": "https://alt.de/"}]}), encoding="utf-8")
    (old / "ergebnisse.json").write_text(json.dumps([{
        "website": "https://alt.de/",
        "leads": [{"first_name": "Anna", "last_name": "Alt",
                   "email": "anna@alt.de"}]}]), encoding="utf-8")

    def asked(tool, folder):
        tool.PROJEKT = tmp_path
        tool.LAUF = tmp_path / "laeufe/leadquellen" / folder
        tool.log = lambda *parts: None
        to_ask, _ = tool.register_pruefen(
            [contact("Anna", "Alt"), contact("Bernd", "Neu")])
        return [c["person"]["nachname"] for c in to_ask]

    tool = load_tool(monkeypatch, "--zone=30", "--zielgruppe=it",
                     "--no-refresh", "--new-folder")
    # In a new folder Anna's answer is read from disk; only Bernd is asked.
    assert asked(tool, f"zona30-dropcontact-{TODAY}") == ["Neu"]
    # In the old folder she would be asked - and her batch fetched from
    # Dropcontact first, which no longer has it.
    assert asked(tool, "zona30-dropcontact-2026-10-21") == ["Alt", "Neu"]
