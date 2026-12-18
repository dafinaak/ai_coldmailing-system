"""The Lead Engine stack file keeps its promises, also with Docker off.

deploy/docker-compose.lead-engine.yml is only read here, never started, so
these checks run on every machine:

- reach:   what is published is published on 127.0.0.1 only, and Redis and
           Reacher (which have no password) are not published at all;
- secrets: no password is written in the file, and nothing starts without
           the one from .env;
- order:   the schema is migrated before the API and the worker start;
- pins:    no image floats on "latest";
- image:   nothing but the code and its package list can get into the
           application image, so .env and the run folders never can.
"""
from pathlib import Path
import re

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
STACK = DEPLOY / "docker-compose.lead-engine.yml"

# Ports that are taken next to this stack. 5433 and 8000: coldmail-postgres
# (deploy/docker-compose.postgres.yml) and the team interface, which keep
# running. 5434: another project's Postgres on the development Mac; the
# first start on 15.12.2026 failed on it. 5432, 8080, 8081: the usual
# Postgres port, Activepieces and the database viewer on the same Mac.
PORTS_TAKEN = {5432, 5433, 5434, 8000, 8080, 8081}


@pytest.fixture(scope="module")
def services():
    return yaml.safe_load(STACK.read_text(encoding="utf-8"))["services"]


def _host_port(published):
    """'127.0.0.1:${PORT:-5435}:5432' -> 5435."""
    host_part = str(published).rsplit(":", 1)[0].split(":", 1)[1]
    return int(re.search(r"(\d+)\}?$", host_part).group(1))


def test_the_stack_has_five_services_and_the_migration_step(services):
    assert set(services) == {"db", "redis", "reacher", "api", "worker",
                             "migrate"}


def test_what_is_published_is_reachable_from_this_machine_only(services):
    published = [(name, port) for name, service in services.items()
                 for port in service.get("ports", [])]

    assert published
    for name, port in published:
        assert str(port).startswith("127.0.0.1:"), (
            f"{name} publishes {port} on every network card")


def test_only_the_database_and_the_api_are_published(services):
    # Redis and Reacher answer anybody who reaches them: they stay inside
    # the stack's own network.
    assert {name for name, service in services.items()
            if service.get("ports")} == {"db", "api"}


def test_the_stack_takes_no_port_that_is_in_use_next_to_it(services):
    ours = {_host_port(port) for service in services.values()
            for port in service.get("ports", [])}

    assert ours == {5435, 8010}
    assert not ours & PORTS_TAKEN


def test_nothing_starts_without_the_database_password(services):
    required = "${LEAD_ENGINE_DB_PASSWORD:?"

    assert services["db"]["environment"]["POSTGRES_PASSWORD"].startswith(
        required)
    for name in ("api", "worker", "migrate"):
        assert services[name]["environment"][
            "LEAD_ENGINE_DB_PASSWORD"].startswith(required), name


def test_no_password_is_written_into_the_stack_file():
    for line in STACK.read_text(encoding="utf-8").splitlines():
        code = line.split("#", 1)[0]
        if "password" not in code.lower() or ":" not in code:
            continue
        value = code.split(":", 1)[1].strip()
        assert value.startswith("${"), f"a password in clear text: {line!r}"


def test_the_schema_is_migrated_before_api_and_worker_start(services):
    for name in ("api", "worker"):
        assert services[name]["depends_on"]["migrate"]["condition"] == (
            "service_completed_successfully"), name
    migrate = services["migrate"]
    assert migrate["depends_on"]["db"]["condition"] == "service_healthy"
    assert migrate["restart"] == "no"


def test_every_running_service_reports_its_health(services):
    for name in ("db", "redis", "reacher", "api", "worker"):
        assert "healthcheck" in services[name], name


def test_no_image_floats_on_latest(services):
    for name, service in services.items():
        image = service.get("image", "")
        assert ":" in image and not image.endswith(":latest"), (
            f"{name}: {image!r}")
    assert re.fullmatch(r"reacherhq/backend:v\d+\.\d+\.\d+",
                        services["reacher"]["image"])


def test_the_application_image_is_built_once_and_never_pulled(services):
    # Three services building the same image at the same moment collide on
    # its name ("image already exists", first start of 15.12.2026). So the
    # migration step builds it, and API and worker use what it built. Pulled
    # it cannot be: it exists nowhere but on this machine.
    app_services = ["migrate", "api", "worker"]
    images = {services[name]["image"] for name in app_services}

    assert images == {"lead-engine-app:local"}
    assert [name for name in services if "build" in services[name]] == [
        "db", "migrate"]
    for name in ["api", "worker"]:
        assert services[name]["pull_policy"] == "never", name
        assert services[name]["depends_on"]["migrate"]["condition"] == (
            "service_completed_successfully"), name


def test_the_database_keeps_its_data_in_a_named_volume(services):
    stack = yaml.safe_load(STACK.read_text(encoding="utf-8"))

    assert "lead-engine-pgdata:/var/lib/postgresql/data" in (
        services["db"]["volumes"])
    assert stack["volumes"]["lead-engine-pgdata"]["name"] == (
        "lead-engine-pgdata")


def _rules(path):
    return [line.strip() for line in path.read_text(
        encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")]


def test_only_code_and_package_list_can_get_into_the_image():
    rules = _rules(DEPLOY / "Dockerfile.lead-engine.dockerignore")

    assert rules[0] == "*"
    assert {rule[1:] for rule in rules if rule.startswith("!")} == {
        "requirements-lead-engine.txt", "lead_engine"}


def test_the_image_copies_named_things_and_runs_without_root_rights():
    lines = _rules(DEPLOY / "Dockerfile.lead-engine")
    copied = [line.split()[1] for line in lines if line.startswith("COPY")]

    assert copied == ["requirements-lead-engine.txt", "lead_engine/"]
    assert not [line for line in lines if line.startswith("ADD")]
    assert [line for line in lines if line.startswith("USER")] == ["USER app"]
