"""Which Overture categories each profile searches (Dafina, 10.12.2026).

Approved after the A3 proposal ("ok vazhdo"):

  it                   information_technology_company,
                       it_service_and_computer_repair, software_development,
                       it_consultant - without mobile_phone_repair, which is
                       a child of it_service_and_computer_repair;
  prozess and          business_consulting, b2b_business_management_service -
  unternehmensberater  without its two children, headhunters
                       (b2b_executive_search_consultants) and secretarial
                       services (b2b_secretarial_service).

Overture has no category for process consultants; as with OSM's
office=consulting, the profile filter decides who is one.

The official list lives in daten/overture-taxonomy-2026-10-21.0.csv,
downloaded on 10.12.2026 from
https://labs.overturemaps.org/web-tools/taxonomy-explorer/taxonomy/2026-10-21.0/taxonomy.csv
(the list of release 2026-11-18.0 was not published yet; that release's
data used the same names). Overture renews the list every three months -
then the file is swapped on purpose, and this test says which category
of ours no longer exists.
"""
import csv
from pathlib import Path

import pytest

from pipeline import zielgruppen
from pipeline.sources import overture

TAXONOMY = (Path(__file__).resolve().parent.parent / "daten"
            / "overture-taxonomy-2026-10-21.0.csv")


def _official_categories():
    with TAXONOMY.open(encoding="utf-8-sig", newline="") as f:
        return {row["primary"] for row in csv.DictReader(f)}


def test_every_profile_category_is_in_the_official_overture_list():
    official = _official_categories()
    assert len(official) == 2302          # the list of 2026-10-21.0
    for key, profile in zielgruppen.ZIELGRUPPEN.items():
        unknown = [c for c in (*profile.overture_categories,
                               *profile.overture_exclude)
                   if c not in official]
        assert not unknown, f"{key}: not an Overture category: {unknown}"


def test_it_searches_the_four_it_categories_without_phone_repair():
    it = zielgruppen.zielgruppe("it")
    assert it.overture_categories == (
        "information_technology_company", "it_service_and_computer_repair",
        "software_development", "it_consultant")
    assert it.overture_exclude == ("mobile_phone_repair",)


@pytest.mark.parametrize("key", ["prozess", "unternehmensberater"])
def test_consultants_search_consulting_and_management_services(key):
    profile = zielgruppen.zielgruppe(key)
    assert profile.overture_categories == (
        "business_consulting", "b2b_business_management_service")
    assert profile.overture_exclude == (
        "b2b_executive_search_consultants", "b2b_secretarial_service")


def _profile_without_overture(monkeypatch):
    """A new profile that nobody gave Overture categories yet."""
    new = zielgruppen.Zielgruppe(
        schluessel="neu", name="Neue Zielgruppe", suchbegriffe=("Test",),
        system_prompt="test", listen_prefix="Neu-Liste-",
        ordner_teil="-neu")
    monkeypatch.setitem(zielgruppen.ZIELGRUPPEN, "neu", new)
    return "neu"


def test_profile_without_categories_is_skipped_with_a_clear_message(
        monkeypatch):
    key = _profile_without_overture(monkeypatch)
    reason = overture.skip_reason(key)
    assert "neu" in reason and "pipeline/zielgruppen.py" in reason
    assert overture.skip_reason("it") == ""


def test_searching_a_profile_without_categories_says_why(monkeypatch):
    """No silent empty filter: whoever calls it anyway gets the reason."""
    key = _profile_without_overture(monkeypatch)
    with pytest.raises(ValueError, match="neu"):
        overture.search_zone("30", key)
