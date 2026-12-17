"""werkzeuge/lead-engine-stack.sh starts the stack the one right way and
never deletes the database by accident.

Docker is not called here: LEAD_ENGINE_DOCKER=echo makes the script print
the command it would run.
"""
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "werkzeuge" / "lead-engine-stack.sh"
COMPOSE = ["compose", "-f", "deploy/docker-compose.lead-engine.yml",
           "--env-file", ".env"]


def _run(*words, cwd="/"):
    # cwd is NOT the project: the script has to find the project itself.
    return subprocess.run(
        ["sh", str(SCRIPT), *words], capture_output=True, text=True, cwd=cwd,
        env={**os.environ, "LEAD_ENGINE_DOCKER": "echo"})


def test_up_builds_starts_and_waits_until_the_services_are_healthy():
    done = _run("up")

    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == COMPOSE + ["up", "-d", "--build", "--wait"]


def test_an_unchanged_build_keeps_its_id_so_up_restarts_nothing(tmp_path):
    # Docker adds build notes (provenance) to every image by default, and
    # they carry the moment of the build: each build got a new id although
    # nothing had changed, and every "up" restarted the database
    # (15.12.2026). "provenance: false" in the stack file did not stop
    # Docker Compose 5.1 from adding them; this variable did.
    fake = tmp_path / "docker"
    fake.write_text('#!/bin/sh\necho "notes off: '
                    '${BUILDX_NO_DEFAULT_ATTESTATIONS:-no}"\n')
    fake.chmod(0o755)
    environ = {key: value for key, value in os.environ.items()
               if key != "BUILDX_NO_DEFAULT_ATTESTATIONS"}

    done = subprocess.run(
        ["sh", str(SCRIPT), "up"], capture_output=True, text=True, cwd="/",
        env={**environ, "LEAD_ENGINE_DOCKER": str(fake)})

    assert done.stdout.strip() == "notes off: 1", done.stderr


def test_up_can_be_limited_to_some_services():
    assert _run("up", "db", "redis").stdout.split() == COMPOSE + [
        "up", "-d", "--build", "--wait", "db", "redis"]


def test_down_stops_the_stack_and_says_nothing_about_volumes():
    assert _run("down").stdout.split() == COMPOSE + ["down"]


@pytest.mark.parametrize("words", [("down", "-v"), ("down", "--volumes"),
                                   ("down", "--rmi", "all", "-v"),
                                   ("rm", "-v")])
def test_it_refuses_what_would_delete_the_database(words):
    done = _run(*words)

    assert done.returncode != 0
    assert done.stdout == "", "Docker was called"
    assert "database" in done.stderr


def test_every_other_command_is_passed_on():
    assert _run("ps").stdout.split() == COMPOSE + ["ps"]
    assert _run("logs", "worker").stdout.split() == COMPOSE + [
        "logs", "worker"]


def test_without_a_command_it_shows_the_state():
    assert _run().stdout.split() == COMPOSE + ["ps"]
