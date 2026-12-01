"""`--no-refresh` for werkzeuge/zona32-dropcontact.py (27.11.2026).

An answer of Dropcontact counts for 90 days (Dafina, 10.09.2026); an older
one is asked again, so that every address is checked again before anyone
writes to it. That rule is about SENDING. On 27.11.2026 the zone tool had
to run again for 28 IT zones only to ask new names (62 found that day in
the Impressum, 126 never asked since September) - and without a switch it
would also have paid again for 178 people whose address from August is
already in the lists, though no campaign was being sent.

With `--no-refresh` a person whose old answer is older than 90 days is not
asked now: the old answer stays where it is, and the refresh happens before
a campaign. People never asked are asked as always; fresh answers are
reused as always. Without the switch nothing changes.

Nothing is sent to Dropcontact here; the register is built in the test.
"""
import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from pipeline.dropcontact_register import Register, person_key

PROJECT = Path(__file__).resolve().parent.parent
TODAY = date.today()


def load_tool(monkeypatch, *flags):
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    spec = importlib.util.spec_from_file_location(
        "tool_zone_dropcontact", PROJECT / "werkzeuge/zona32-dropcontact.py")
    module = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = ["zona32-dropcontact.py", "--zone=32", *flags]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = old
    return module


def contact(first, last):
    domain = f"{last.lower()}.de"
    return {"firma": {"name": f"{last} GmbH", "website": f"https://{domain}/",
                      "domain": domain},
            "person": {"vorname": first, "nachname": last}}


@pytest.fixture
def register():
    reg = Register()

    def add(first, last, days_ago, email):
        reg.add(person_key(first, last, f"https://{last.lower()}.de/"),
                TODAY - timedelta(days=days_ago), email,
                "zona33-dropcontact-2026-08-28")
    add("Anna", "Alt", 100, "anna@alt.de")       # found, too old
    add("Olaf", "Ohne", 120, None)               # asked, no result, too old
    add("Clara", "Frisch", 10, "clara@frisch.de")  # found, fresh
    return reg


def run(tool, monkeypatch, register, lines):
    monkeypatch.setattr(tool, "load_register", lambda *a, **k: register)
    monkeypatch.setattr(tool, "log", lambda text="": lines.append(str(text)))
    asked, reused = tool.register_pruefen([
        contact("Anna", "Alt"), contact("Olaf", "Ohne"),
        contact("Clara", "Frisch"), contact("Bernd", "Neu")])
    return ([c["person"]["nachname"] for c in asked],
            [c["person"]["nachname"] for c, _ in reused])


def test_without_the_switch_old_answers_are_asked_again(
        monkeypatch, register):
    tool = load_tool(monkeypatch)
    asked, reused = run(tool, monkeypatch, register, [])

    assert asked == ["Alt", "Ohne", "Neu"]
    assert reused == ["Frisch"]


def test_with_the_switch_only_people_never_asked_are_asked(
        monkeypatch, register):
    tool = load_tool(monkeypatch, "--no-refresh")
    lines = []
    asked, reused = run(tool, monkeypatch, register, lines)

    assert asked == ["Neu"]
    assert reused == ["Frisch"]
    # The two skipped people are named in the log - nobody vanishes quietly.
    skipped = [line for line in lines if "not refreshed now" in line]
    assert len(skipped) == 2
    assert any("Anna Alt" in line for line in skipped)
    assert any("Olaf Ohne" in line for line in skipped)


def test_the_register_knows_an_answer_of_any_age(register):
    assert register.asked_before("Anna", "Alt", "https://alt.de/")
    assert register.asked_before("Olaf", "Ohne", "ohne.de")
    assert not register.asked_before("Bernd", "Neu", "https://neu.de/")
    # lookup() keeps the 90 days: the old answer does not count there.
    assert register.lookup("Anna", "Alt", "https://alt.de/") is None
