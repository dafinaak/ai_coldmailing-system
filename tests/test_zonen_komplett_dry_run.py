"""werkzeuge/zonen-komplett.sh in DRY_RUN - the order and the brakes (C2).

Dafina's order of 10.12.2026: Overpass (free) -> Overture (free) -> Google
Maps (paid), and the script is never started for a test, because it calls
Apify. So the test copies the script into a temporary project root, where
none of the tools exist, and runs it with DRY_RUN=1: every step that would
do something is only printed. Its decisions are asked from
pipeline/zone_chain.py, as in real use.

The zone is invented ("T7"). The Python the script calls is the project's
own, with a sitecustomize that puts T7 into pipeline.zonen and points the
postal-code lists to the temporary folder - nothing real is read.
"""
import json
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT / "werkzeuge" / "zonen-komplett.sh"
PYTHON = PROJECT / ".venv" / "bin" / "python"
TODAY = date.today().isoformat()

SITECUSTOMIZE = '''
import json, os
from pathlib import Path
from pipeline import zonen
_entry = json.loads(os.environ["TEST_ZONE"])
zonen.PLZ_ORDNER = Path(os.environ["TEST_LEADQUELLEN"])
zonen.ZONEN_JE_ZIELGRUPPE = {
    "it": {"T7": dict(_entry, lauf="zonaT7-testort-2026-12-01")},
    "prozess": {"T7": dict(_entry, lauf="zonaT7-prozess-2026-12-01")},
    "unternehmensberater": {"T7": dict(_entry, lauf="zonaT7-ub-2026-12-01")},
}
'''

ZONE = {"mitte": [50.0, 10.0], "radius": 10.0, "stadt": "Testort",
        "plz": "plz-liste-zonaT7.txt"}
JUDGED = [{"name": "Alt", "domain": "alt.example", "profil_passt": True}]
RAW = [{"name": "Roh", "domain": "roh.example"}]
PY = ".venv/bin/python"


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    (root / "werkzeuge").mkdir(parents=True)
    shutil.copy(SCRIPT, root / "werkzeuge" / "zonen-komplett.sh")
    (root / ".venv" / "bin").mkdir(parents=True)
    wrapper = root / ".venv" / "bin" / "python"
    wrapper.write_text(f'#!/bin/bash\nexec "{PYTHON}" "$@"\n',
                       encoding="utf-8")
    wrapper.chmod(0o755)
    leadquellen = root / "laeufe" / "leadquellen"
    leadquellen.mkdir(parents=True)
    (leadquellen / "plz-liste-zonaT7.txt").write_text("99101\n",
                                                      encoding="utf-8")
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    return root


def put(root, name, records=None, **files):
    folder = root / "laeufe" / "leadquellen" / name
    folder.mkdir(parents=True, exist_ok=True)
    if records is not None:
        (folder / "firmen.json").write_text(json.dumps(records),
                                            encoding="utf-8")
    for key, data in files.items():
        file_name = key[:-len("_json")].replace("_", "-") + ".json"
        (folder / file_name).write_text(json.dumps(data), encoding="utf-8")


def everything_in(root):
    return sorted(str(p.relative_to(root)) for p in
                  (root / "laeufe").rglob("*"))


def chain(root, zone=None, **env):
    before = everything_in(root)
    run = subprocess.run(
        ["bash", str(root / "werkzeuge" / "zonen-komplett.sh"), "T7"],
        capture_output=True, text=True, timeout=180,
        env={"PATH": "/usr/bin:/bin",
             "PYTHONPATH": f"{root.parent / 'site'}{os.pathsep}{PROJECT}",
             "PYTHONDONTWRITEBYTECODE": "1",
             "TEST_LEADQUELLEN": str(root / "laeufe" / "leadquellen"),
             "TEST_ZONE": json.dumps(zone or ZONE), "DRY_RUN": "1", **env})
    assert run.returncode == 0, run.stdout + run.stderr
    # DRY_RUN writes nothing
    assert everything_in(root) == before
    planned = [line[len("DRY_RUN: "):] for line in run.stdout.splitlines()
               if line.startswith("DRY_RUN: ")]
    return planned, run.stdout


def lauf(folder, source, profile="it", judged_in=None):
    line = (f"{PY} werkzeuge/zona32-lauf.py --lauf={folder} "
            f"--plz=plz-liste-zonaT7.txt --zielgruppe={profile} {source}")
    return line + (f" --judged-in={judged_in}" if judged_in else "")


def test_new_zone_runs_overpass_then_overture_then_maps(root):
    planned, _ = chain(root)
    assert planned == [
        f"{PY} werkzeuge/zonen-overpass.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/zonen-overture.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/zonen-maps.py --zone=T7 --kufi=110 --zielgruppe=it",
        lauf(f"zonaT7-overpass-{TODAY}",
             f"--firmen=laeufe/leadquellen/zonaT7-overpass-{TODAY}/firmen.json"),
        lauf(f"zonaT7-overture-{TODAY}",
             f"--firmen=laeufe/leadquellen/zonaT7-overture-{TODAY}/firmen.json"),
        lauf("zonaT7-testort-2026-12-01", "--dataset=<dataset-i i hapit 3>"),
        f"{PY} werkzeuge/zona32-export.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/zone-source-report.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/ne-server.py",
    ]


def test_existing_zone_only_judges_the_new_overture_folder(root):
    """Maps and OSM are collected and judged: no Apify, no new filter run
    on them (it would wipe later re-judgements). Overture is filtered and
    takes the judgements of both, in folder-name order."""
    put(root, "zonaT7-testort-2026-12-01", JUDGED,
        apify_run_id_json={"run_id": "R1", "dataset_id": "DS1"})
    (root / "laeufe" / "leadquellen" / "apify-ds-DS1.json").write_text(
        "[]", encoding="utf-8")
    put(root, "zonaT7-overpass-2026-12-02", JUDGED, sammelbericht_json={})
    put(root, "zonaT7-overture-2026-12-03", RAW)

    planned, out = chain(root)
    assert planned == [
        f"{PY} werkzeuge/zonen-overture.py --zone=T7 --zielgruppe=it",
        lauf("zonaT7-overture-2026-12-03",
             "--firmen=laeufe/leadquellen/zonaT7-overture-2026-12-03/firmen.json",
             judged_in="zonaT7-overpass-2026-12-02,zonaT7-testort-2026-12-01"),
        f"{PY} werkzeuge/zona32-export.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/zone-source-report.py --zone=T7 --zielgruppe=it",
        f"{PY} werkzeuge/ne-server.py",
    ]
    assert "u be tashme (zonaT7-overpass-2026-12-02)" in out
    assert "vrapimi i paguar eshte tashme ketu (apify-ds-DS1.json)" in out
    assert "zonaT7-overpass-2026-12-02: u gjykua tashme - s'preket" in out
    assert "zonaT7-testort-2026-12-01: u gjykua tashme - s'preket" in out


def test_maps_off_for_the_profile_leaves_the_step_out(root):
    planned, out = chain(root, zone={**ZONE, "maps_kufi": {"it": 0}})
    assert not any("zonen-maps.py" in line for line in planned)
    assert not any("zonaT7-testort" in line for line in planned)
    assert "maps_kufi = 0" in out


def test_maps_limit_of_the_zone_reaches_the_maps_tool(root):
    planned, _ = chain(root, zone={**ZONE, "maps_kufi": {"it": 45}})
    assert (f"{PY} werkzeuge/zonen-maps.py --zone=T7 --kufi=45 "
            f"--zielgruppe=it") in planned


def test_money_cap_still_reaches_the_maps_tool(root):
    planned, _ = chain(root, MAX_USD="2.40")
    assert (f"{PY} werkzeuge/zonen-maps.py --zone=T7 --kufi=110 "
            f"--zielgruppe=it --max-usd=2.40") in planned


def test_consultant_profile_uses_its_own_folders(root):
    put(root, "zonaT7-overpass-2026-12-02", JUDGED, sammelbericht_json={})
    planned, _ = chain(root, ZIELGRUPPE="unternehmensberater")
    profile = "unternehmensberater"
    assert planned[:3] == [
        f"{PY} werkzeuge/zonen-overpass.py --zone=T7 --zielgruppe={profile}",
        f"{PY} werkzeuge/zonen-overture.py --zone=T7 --zielgruppe={profile}",
        f"{PY} werkzeuge/zonen-maps.py --zone=T7 --kufi=110 "
        f"--zielgruppe={profile}"]
    assert lauf(f"zonaT7-ub-overture-{TODAY}",
                f"--firmen=laeufe/leadquellen/zonaT7-ub-overture-{TODAY}"
                f"/firmen.json", profile) in planned
    assert lauf("zonaT7-ub-2026-12-01", "--dataset=<dataset-i i hapit 3>",
                profile) in planned


def test_server_step_can_still_be_left_out(root):
    planned, out = chain(root, PA_SERVER="1")
    assert f"{PY} werkzeuge/ne-server.py" not in planned
    assert "7/7 serveri: u kapercye (PA_SERVER=1)" in out
