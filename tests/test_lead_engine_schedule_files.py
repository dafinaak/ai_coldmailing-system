"""Phase 9: the files of the schedule (deploy/mac, deploy/server;
22.12.2026, V1, V6, V11).

What they promise: they are read by launchd and systemd as written, and
each starts the right command of werkzeuge/lead-engine-monthly.py - the
schedule every 15 minutes, the monitor every morning at 09:30. They are
only written here; nothing installs them.
"""
import configparser
from pathlib import Path
import plistlib
import shlex

import pytest

from lead_engine import monthly_command

PROJECT = Path(__file__).resolve().parent.parent
MAC = PROJECT / "deploy" / "mac"
SERVER = PROJECT / "deploy" / "server"
TOOL = "werkzeuge/lead-engine-monthly.py"


def _plist(name):
    path = MAC / f"de.polepositionautomation.lead-engine-{name}.plist"
    return path, plistlib.loads(path.read_bytes())


def _unit(name):
    found = configparser.ConfigParser(interpolation=None, strict=True)
    found.optionxform = str           # systemd's keys keep their case
    found.read_string((SERVER / name).read_text(encoding="utf-8"))
    return found


def _words_after_tool(command):
    words = shlex.split(command)
    return words[words.index(TOOL) + 1:]


@pytest.mark.parametrize("name, words, when", [
    ("refresh", ["tick"], {"StartInterval": 900}),
    ("monitor", ["monitor", "--notify"],
     {"StartCalendarInterval": {"Hour": 9, "Minute": 30}}),
])
def test_launchd_starts_the_right_command(name, words, when):
    path, found = _plist(name)
    assert found["Label"] == path.stem
    assert found["RunAtLoad"] is False
    for key, value in when.items():
        assert found[key] == value
    shell, flag, command = found["ProgramArguments"]
    assert (shell, flag) == ("/bin/sh", "-lc")
    assert command.startswith('cd "$HOME/Documents/AI Coldmailing system" '
                              '&& .venv/bin/python ' + TOOL)
    assert _words_after_tool(command) == words
    # The words are ones the command takes.
    asked = monthly_command.parser().parse_args(words)
    assert asked.command == words[0]


@pytest.mark.parametrize("name, words, calendar", [
    ("lead-engine-refresh", ["tick"], "*:0/15"),
    ("lead-engine-monitor", ["monitor"], "*-*-* 09:30:00 Europe/Berlin"),
])
def test_systemd_starts_the_right_command(name, words, calendar):
    service = _unit(f"{name}.service")
    assert service["Service"]["Type"] == "oneshot"
    start = service["Service"]["ExecStart"]
    assert shlex.split(start)[:2] == [
        "/opt/lead-engine/app/.venv/bin/python", TOOL]
    assert _words_after_tool(start) == words
    monthly_command.parser().parse_args(words)
    timer = _unit(f"{name}.timer")
    assert timer["Timer"]["OnCalendar"] == calendar
    assert timer["Timer"]["Unit"] == f"{name}.service"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_busy_is_no_failure_for_systemd():
    service = _unit("lead-engine-refresh.service")["Service"]
    assert service["SuccessExitStatus"] == str(monthly_command.BUSY)
    assert service["TimeoutStartSec"] == "infinity"


def test_the_files_say_they_are_not_installed():
    for path in [*MAC.glob("*lead-engine*.plist"), *SERVER.glob("*")]:
        assert "NOT installed" in path.read_text(encoding="utf-8"), path
