"""The decisions of the zone chain (Part C2, 10.12.2026).

werkzeuge/zonen-komplett.sh asks pipeline/zone_chain.py before each step:

  is a folder judged?   then the profile filter does not run on it again.
                        The filter writes firmen.json anew from its own
                        files, and the later re-judgements
                        (listen-nachpruefung.py, impressum-rilexo.py) live
                        only in firmen.json - a second run would wipe them
                        without a word;
  judged-in             which folders of the same zone and profile a new
                        folder takes its judgements from: the judged ones,
                        in folder-name order (the order master.db reads);
  Maps data here?       a paid run that is already downloaded is not asked
                        for at Apify again;
  newest judged run     which Overture folder the Dropcontact step and the
                        final list take.

Invented zone "T7", temporary folders: nothing real is read or written.
"""
import json

import pytest

from pipeline import lauf_ordner, zone_chain, zonen

TODAY = "2026-12-10"


@pytest.fixture
def leadquellen(monkeypatch, tmp_path):
    root = tmp_path / "laeufe" / "leadquellen"
    root.mkdir(parents=True)
    (root / "plz-liste-zonaT7.txt").write_text("99101\n", encoding="utf-8")
    entry = {"mitte": (50.0, 10.0), "radius": 10.0, "stadt": "Testort",
             "plz": "plz-liste-zonaT7.txt", "lauf": "zonaT7-testort-2026-12-01"}
    monkeypatch.setattr(zonen, "PLZ_ORDNER", root)
    monkeypatch.setattr(zonen, "ZONEN_JE_ZIELGRUPPE", {
        "it": {"T7": dict(entry)},
        "prozess": {"T7": {**entry, "lauf": "zonaT7-prozess-2026-12-01"}},
        "unternehmensberater": {"T7": {**entry,
                                       "lauf": "zonaT7-ub-2026-12-01"}}})
    return root


def write(root, name, records, **files):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    if records is not None:
        (folder / "firmen.json").write_text(json.dumps(records),
                                            encoding="utf-8")
    for key, data in files.items():
        # apify_run_id_json -> apify-run-id.json, kosten_json -> kosten.json
        file_name = key[:-len("_json")].replace("_", "-") + ".json"
        (folder / file_name).write_text(json.dumps(data), encoding="utf-8")
    return folder


RAW = [{"name": "Roh", "domain": "roh.example"}]
JUDGED = [{"name": "Alt", "domain": "alt.example", "profil_passt": True}]


# ------------------------------------------------------------- judged?

def test_folder_with_judged_firms_is_judged(leadquellen):
    assert zone_chain.is_judged(write(leadquellen, "a", JUDGED))


def test_raw_collection_is_not_judged(leadquellen):
    assert not zone_chain.is_judged(write(leadquellen, "a", RAW))


def test_folder_without_firms_file_is_not_judged(leadquellen):
    assert not zone_chain.is_judged(write(leadquellen, "a", None))


def test_one_judged_record_is_enough(leadquellen):
    """Half judged means the filter ran there once. Running it again would
    wipe the re-judgements; a raw firm left over stays visible as
    "not_checked" in the Excel instead."""
    assert zone_chain.is_judged(write(leadquellen, "a", RAW + JUDGED))


def test_empty_zone_counts_as_judged_once_the_filter_finished(leadquellen):
    assert not zone_chain.is_judged(write(leadquellen, "a", []))
    assert zone_chain.is_judged(write(leadquellen, "b", [],
                                      kosten_json={"ki_aufrufe": 0}))


def test_unreadable_firms_file_is_not_judged(leadquellen):
    folder = write(leadquellen, "a", None)
    (folder / "firmen.json").write_text("[{", encoding="utf-8")
    assert not zone_chain.is_judged(folder)


# --------------------------------------------------------- judged-in

def test_judged_in_names_the_judged_folders_of_the_zone_in_name_order(
        leadquellen):
    write(leadquellen, "zonaT7-testort-2026-12-01", JUDGED)
    write(leadquellen, "zonaT7-overpass-2026-12-02", JUDGED)
    write(leadquellen, "zonaT7-overture-2026-12-10", RAW)
    assert zone_chain.judged_in(leadquellen, "T7", "it",
                                "zonaT7-overture-2026-12-10") == [
        "zonaT7-overpass-2026-12-02", "zonaT7-testort-2026-12-01"]


def test_judged_in_leaves_out_raw_folders_and_the_target(leadquellen):
    write(leadquellen, "zonaT7-overpass-2026-12-02", RAW)
    write(leadquellen, "zonaT7-overture-2026-11-01", JUDGED)
    write(leadquellen, "zonaT7-overture-2026-12-10", JUDGED)
    assert zone_chain.judged_in(leadquellen, "T7", "it",
                                "zonaT7-overture-2026-12-10") == [
        "zonaT7-overture-2026-11-01"]


def test_judged_in_keeps_to_the_profile(leadquellen):
    write(leadquellen, "zonaT7-ub-2026-12-01", JUDGED)
    write(leadquellen, "zonaT7-prozess-overpass-2026-12-02", JUDGED)
    write(leadquellen, "zonaT7-testort-2026-12-01", JUDGED)
    assert zone_chain.judged_in(leadquellen, "T7", "it", "x") == [
        "zonaT7-testort-2026-12-01"]
    assert zone_chain.judged_in(leadquellen, "T7", "unternehmensberater",
                                "x") == ["zonaT7-ub-2026-12-01"]


def test_judged_in_keeps_to_the_zone(leadquellen):
    write(leadquellen, "zonaT70-overpass-2026-12-02", JUDGED)
    assert zone_chain.judged_in(leadquellen, "T7", "it", "x") == []


def test_judged_in_never_takes_gelbe_seiten(leadquellen):
    write(leadquellen, "zonaT7-gelbeseiten-2026-09-03", JUDGED)
    assert zone_chain.judged_in(leadquellen, "T7", "it", "x") == []


# --------------------------------------------------------- run folders

def test_dated_runs_are_the_profile_folders_with_firms_ending_in_a_date(
        leadquellen):
    write(leadquellen, "zonaT7-overture-2026-11-01", JUDGED)
    write(leadquellen, "zonaT7-overture-2026-12-10", RAW)
    write(leadquellen, "zonaT7-overture-test", JUDGED)       # no date
    write(leadquellen, "zonaT7-overture-2026-12-11", None)   # no firms
    write(leadquellen, "zonaT7-ub-overture-2026-12-10", RAW)  # other profile
    write(leadquellen, "zonaT70-overture-2026-12-10", RAW)   # other zone
    assert lauf_ordner.dated_runs(leadquellen, "T7", "it", "overture") == [
        "zonaT7-overture-2026-11-01", "zonaT7-overture-2026-12-10"]


def test_newest_judged_overture_folder_and_a_note_for_a_newer_raw_one(
        leadquellen):
    write(leadquellen, "zonaT7-overture-2026-11-01", JUDGED)
    write(leadquellen, "zonaT7-overture-2026-12-10", RAW)
    folder, note = zone_chain.overture_folder(leadquellen, "T7", "it")
    assert folder == "zonaT7-overture-2026-11-01"
    assert "zonaT7-overture-2026-12-10" in note and "not judged" in note


def test_no_overture_folder_gives_none_and_says_so(leadquellen):
    folder, note = zone_chain.overture_folder(leadquellen, "T7", "it")
    assert folder is None
    assert "no Overture folder" in note


def test_only_raw_overture_folder_is_left_out_with_a_note(leadquellen):
    write(leadquellen, "zonaT7-overture-2026-12-10", RAW)
    folder, note = zone_chain.overture_folder(leadquellen, "T7", "it")
    assert folder is None
    assert "not judged" in note


# ------------------------------------------------------ Maps data here?

def test_paid_maps_run_on_disk_is_found(leadquellen):
    write(leadquellen, "zonaT7-testort-2026-12-01", None,
          apify_run_id_json={"run_id": "R1", "dataset_id": "DS1"})
    (leadquellen / "apify-ds-DS1.json").write_text("[]", encoding="utf-8")
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") == [
        "apify-ds-DS1.json"]


def test_maps_run_not_downloaded_yet_must_be_fetched(leadquellen):
    write(leadquellen, "zonaT7-testort-2026-12-01", None,
          apify_run_id_json={"run_id": "R1", "dataset_id": "DS1"})
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") is None


def test_maps_run_never_started_must_be_fetched(leadquellen):
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") is None


def test_half_written_dataset_must_be_fetched_again(leadquellen):
    write(leadquellen, "zonaT7-testort-2026-12-01", None,
          apify_run_id_json={"run_id": "R1", "dataset_id": "DS1"})
    (leadquellen / "apify-ds-DS1.json").write_text("[{", encoding="utf-8")
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") is None


def test_neighbours_places_come_after_the_zones_own(monkeypatch, leadquellen):
    zonen.ZONEN_JE_ZIELGRUPPE["it"]["T7"]["maps_dazu"] = ["apify-ds-NB.json"]
    write(leadquellen, "zonaT7-testort-2026-12-01", None,
          apify_run_id_json={"run_id": "R1", "dataset_id": "DS1"})
    (leadquellen / "apify-ds-DS1.json").write_text("[]", encoding="utf-8")
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") is None
    (leadquellen / "apify-ds-NB.json").write_text("[]", encoding="utf-8")
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") == [
        "apify-ds-DS1.json", "apify-ds-NB.json"]


def test_cut_run_is_not_taken_as_complete(leadquellen):
    """zonen-maps.py renames the run id of a run that hit its money cap, so
    the next start makes a full run - the chain must not skip it."""
    write(leadquellen, "zonaT7-testort-2026-12-01", None,
          apify_run_id_e_paplote_json={"run_id": "R1", "dataset_id": "DS1"})
    (leadquellen / "apify-ds-DS1.json").write_text("[]", encoding="utf-8")
    assert zone_chain.maps_datasets(leadquellen, "T7", "it") is None


# ------------------------------------------------------------- the CLI

def test_cli_answers_the_shell(monkeypatch, leadquellen, capsys):
    monkeypatch.chdir(leadquellen.parent.parent)
    write(leadquellen, "zonaT7-testort-2026-12-01", JUDGED)
    write(leadquellen, "zonaT7-overture-2026-12-10", RAW)

    assert zone_chain.main(["maps-limit", "T7", "it"]) == 0
    assert capsys.readouterr().out.strip() == "110"
    assert zone_chain.main(["judged",
                            "laeufe/leadquellen/zonaT7-testort-2026-12-01"]) == 0
    assert zone_chain.main(["judged",
                            "laeufe/leadquellen/zonaT7-overture-2026-12-10"]) == 1
    capsys.readouterr()
    assert zone_chain.main(["judged-in", "T7", "it",
                            "zonaT7-overture-2026-12-10"]) == 0
    assert capsys.readouterr().out.strip() == "zonaT7-testort-2026-12-01"
    assert zone_chain.main(["newest", "T7", "it", "overture"]) == 0
    assert capsys.readouterr().out.strip() == "zonaT7-overture-2026-12-10"
    assert zone_chain.main(["maps-datasets", "T7", "it"]) == 1
    assert zone_chain.main(["run-folder", "T7", "unternehmensberater",
                            "overture", TODAY]) == 0
    assert capsys.readouterr().out.strip() == f"zonaT7-ub-overture-{TODAY}"


def test_cli_refuses_an_unknown_question(capsys):
    with pytest.raises(SystemExit):
        zone_chain.main(["delete-everything"])
