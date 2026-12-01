"""The comparing part of werkzeuge/impressum-model-measurement.py.

The measurement decides which Claude model reads the names of the waiting
firms (26.11.2026). If its comparison were wrong, a worse model could look
better - so the rules that call two answers "the same" are tested here.
No page is loaded and no AI is asked.
"""
import importlib.util
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "impressum_model_measurement",
    PROJECT / "werkzeuge" / "impressum-model-measurement.py")
measurement = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(measurement)


def person(first, last, role="Geschäftsführer"):
    return {"vorname": first, "nachname": last, "rolle": role}


def test_spellings_of_the_same_name_compare_equal():
    assert measurement.plain("Jürgen Weiß") == measurement.plain(
        "Juergen Weiss")
    assert measurement.plain("José") == "jose"


def test_verdicts():
    verdict = measurement.verdict
    anna, bernd = person("Anna", "Müller"), person("Bernd", "Kraus")
    assert verdict([anna], [person("Anna", "Mueller")]) == "same"
    assert verdict([], []) == "same", "both found nobody"
    assert verdict([anna], []) == "only reference found"
    assert verdict([], [anna]) == "only model found"
    assert verdict([anna, bernd], [anna]) == "partly"
    assert verdict([anna], [bernd]) == "different"


def test_the_role_does_not_decide_the_verdict():
    """Roles are worded freely ("GF", "Geschäftsführer") - the names are
    what the campaign needs."""
    assert measurement.verdict([person("Anna", "Muster", "GF")],
                               [person("Anna", "Muster", "Inhaberin")]) \
        == "same"


def test_reference_reads_people_and_empty_pages_but_not_failures(tmp_path):
    first = tmp_path / "zona40" / "04-impressum.json"
    second = tmp_path / "zona41" / "04-impressum.json"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_text(json.dumps({
        "a.de": {"personen": [person("Anna", "Muster")], "grund": ""},
        "b.de": {"personen": [], "grund": "asnje person ne impressum"},
        "c.de": {"personen": [], "grund": "impressum i palexueshem"},
        "d.de": {"personen": [], "grund": "gabim: Read timed out"},
    }), encoding="utf-8")
    second.write_text(json.dumps({
        "b.de": {"personen": [person("Bernd", "Kraus")], "grund": ""},
    }), encoding="utf-8")

    answers = measurement.reference_answers(tmp_path)

    assert set(answers) == {"a.de", "b.de"}, \
        "unreadable pages and errors have nothing to compare with"
    assert answers["b.de"][0]["nachname"] == "Kraus", \
        "a run that found the person wins over one that found nobody"


def test_the_same_seed_draws_the_same_sample():
    answers = {f"firm{number}.de": [] for number in range(500)}
    assert measurement.draw_sample(answers, 100, 7) == \
        measurement.draw_sample(answers, 100, 7)
    assert len(set(measurement.draw_sample(answers, 100, 7))) == 100
