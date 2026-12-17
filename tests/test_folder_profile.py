"""Whose judgements does a collection folder hold? (16.12.2026)

The build of the old base took the profile judgement of whichever folder
it read last, by name - also a consultant's for the IT column. Its IT
judgement may only come from IT folders, and this is the rule that tells
them apart: the one of pipeline/lauf_ordner.py, said for one folder.
"""
import pytest

from pipeline.lauf_ordner import profile_of_folder
from pipeline.zielgruppen import ZIELGRUPPEN


@pytest.mark.parametrize("folder, profile", [
    # Zone 8 (Muenchen), as the folders lie on the disk.
    ("zona8-muenchen-2026-10-08", "it"),
    ("zona8-overpass-2026-10-08", "it"),
    ("zona8-prozess-2026-10-15", "prozess"),
    ("zona8-prozess-overpass-2026-10-16", "prozess"),
    ("zona8-ub-2026-10-21", "unternehmensberater"),
    ("zona8-ub-overpass-2026-10-21", "unternehmensberater"),
    ("zona452-ub-overpass-2026-11-01", "unternehmensberater"),
    # A run for several zones at once.
    ("zonat40-45-nachtrag-2026-09-29", "it"),
    ("zonat40-45-ub-nachtrag-2026-11-02", "unternehmensberater"),
    ("zonat40-45-prozess-2026-11-02", "prozess"),
])
def test_the_profile_comes_from_the_folder_name(folder, profile):
    assert profile_of_folder(folder) == profile


def test_a_city_that_starts_like_a_profile_stays_it():
    """The dash after the profile's part is what counts: "-ubbo..." is a
    city, "-ub-" is the consultants' folder."""
    assert profile_of_folder("zona30-ubbo-emmius-2026-08-20") == "it"


@pytest.mark.parametrize("folder", ["plr-30-31", "sammlung-a", "zone-xyz"])
def test_a_folder_outside_the_zone_naming_is_it(folder):
    """Before the other profiles came, every folder was IT's."""
    assert profile_of_folder(folder) == "it"


@pytest.mark.parametrize("key", sorted(ZIELGRUPPEN))
def test_every_profile_finds_the_folders_it_builds(key):
    group = ZIELGRUPPEN[key]
    for zone in ("8", "45", "452"):
        for kind in ("maps", "overpass", "overture"):
            name = group.lauf_ordner(zone, kind, "2026-12-16")
            assert profile_of_folder(name) == key, name
