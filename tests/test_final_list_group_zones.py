"""A zone that only the consultant groups have gets its final list (27.11.2026).

werkzeuge/zona32-itliste-final.py asked the IT table whether a zone exists,
and only then the table of the chosen group. The IT table has no "414"
(Neuss-Uedesheim) and no "452" (Essen-Kettwig), the consultant tables do -
so both zones stopped as "Unbekannte Zone", although Dropcontact had
already been paid for their people. The consultant lists of 27.11.2026
first came out without those two zones; the process consultant list of
20.10.2026 is still without zone 452.

Now a zone is unknown only when no group has it, and the check that the
zone belongs to the chosen group stays as it was.

For IT the two are corners, not zones with a list of their own: their
contacts go into the lists of zones 41 and 45. Since 01.12.2026 the tool
says so and ends without an error, instead of "nuk rri te grupi" - which a
routine over all IT zones would have counted as two failed zones.

The source folders are not looked at here: whether the data of a zone is
on this machine is the next gate of the tool, not the one under test.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
TOOL = PROJECT / "werkzeuge" / "zona32-itliste-final.py"


def load_tool(monkeypatch, *args):
    # The tool imports this function when it is loaded, so the stand-in
    # has to be in place before that.
    monkeypatch.setattr("pipeline.zone_sources.fehlende_quellen",
                        lambda *a, **k: [])
    spec = importlib.util.spec_from_file_location("tool_final_list", TOOL)
    module = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = ["zona32-itliste-final.py", *args]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = old
    return module


@pytest.mark.parametrize("group, zone", [
    ("unternehmensberater", "414"),
    ("unternehmensberater", "452"),
    ("prozess", "452"),
])
def test_a_zone_only_the_consultant_groups_have_is_not_unknown(
        monkeypatch, group, zone):
    tool = load_tool(monkeypatch, f"--zone={zone}", f"--zielgruppe={group}")

    assert tool.ZONE == zone
    assert tool.ZIELGRUPPE.schluessel == group


@pytest.mark.parametrize("zone, main_zone", [("414", "41"), ("452", "45")])
def test_for_it_the_two_corners_point_to_their_main_zone(
        monkeypatch, capsys, zone, main_zone):
    """For IT the two are corners: their contacts are in the lists of zones
    41 and 45 (01.12.2026). The tool says so and ends without an error, so a
    routine over all zones does not count them as failed."""
    with pytest.raises(SystemExit) as stop:
        load_tool(monkeypatch, f"--zone={zone}", "--zielgruppe=it")

    assert stop.value.code == 0
    assert f"is a corner of zone {main_zone}" in capsys.readouterr().out


@pytest.mark.parametrize("group", ["it", "unternehmensberater"])
def test_a_zone_no_group_has_still_stops(monkeypatch, group):
    with pytest.raises(SystemExit) as stop:
        load_tool(monkeypatch, "--zone=999", f"--zielgruppe={group}")
    assert "Unbekannte Zone '999'" in str(stop.value)
