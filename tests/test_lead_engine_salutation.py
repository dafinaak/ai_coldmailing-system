"""Phase 8, V8: the Anrede of the Lead Engine (lead_engine/salutation.py;
22.12.2026).

What it promises: "Herr" or "Frau" only when the Impressum, Dropcontact or
the first name knows it; otherwise neutral, which is never wrong; what was
said beats the name, but a contradiction is shown; no name is on two lists.
No database: the rule is pure.
"""
import pytest

from lead_engine import salutation
from lead_engine.salutation import Anrede


def test_no_name_is_on_two_lists():
    assert not salutation.WOMEN & salutation.MEN
    assert not salutation.WOMEN & salutation.BOTH
    assert not salutation.MEN & salutation.BOTH
    # Written as plain() writes them, or a name would never be found.
    for name in salutation.WOMEN | salutation.MEN | salutation.BOTH:
        assert name == salutation.plain(name) and name.isalpha()


def test_the_names_the_old_list_knew_are_still_known():
    from pipeline.anrede_spalte import UNKLAR, WEIBLICH
    for name in WEIBLICH - {"simone"}:
        assert salutation.gender_of(name) == salutation.WOMAN, name
    # Simone is a man in Italy: neutral now, never "Herr" by default.
    assert salutation.gender_of("Simone") == salutation.BOTH_GENDERS
    for name in UNKLAR:
        assert salutation.gender_of(name) == salutation.BOTH_GENDERS


@pytest.mark.parametrize("first, gender", [
    ("Anna", salutation.WOMAN),
    ("Jürgen", salutation.MAN),           # umlaut
    ("JÖRG", salutation.MAN),
    ("René", salutation.MAN),             # accent
    ("Renée", salutation.WOMAN),
    ("Hans-Peter", salutation.MAN),       # double name
    ("Anna-Lena", salutation.WOMAN),
    ("Marie Luise", salutation.WOMAN),    # the first given name counts
    ("Hans-Andrea", salutation.BOTH_GENDERS),
    ("Jean-Marie", salutation.BOTH_GENDERS),
    ("Andrea", salutation.BOTH_GENDERS),  # a man in Italy
    ("Kim", salutation.BOTH_GENDERS),
    ("Xaver", None),                      # not on the lists
    ("", None),
])
def test_the_gender_of_a_first_name(first, gender):
    assert salutation.gender_of(first) == gender


@pytest.mark.parametrize("first, last, impressum, civility, expected", [
    ("Anna", "Muster", None, None,
     Anrede("Frau Muster", "Vorname weiblich", False)),
    ("Max", "Muster", None, None,
     Anrede("Herr Muster", "Vorname männlich", False)),
    # Unknown or both: neutral, and a person may look.
    ("Xaver", "Muster", None, None,
     Anrede("Xaver Muster", "Vorname unbekannt - neutral", True)),
    ("Andrea", "Rossi", None, None,
     Anrede("Andrea Rossi", "Vorname nicht eindeutig - neutral", True)),
    # What the page wrote beats Dropcontact, Dropcontact beats the name.
    ("Andrea", "Rossi", "Herr", "MRS",
     Anrede("Herr Rossi", "Herr laut Impressum", False)),
    ("Andrea", "Rossi", None, "MR",
     Anrede("Herr Rossi", "Herr laut Dropcontact", False)),
    ("Xaver", "Muster", "Frau.", None,
     Anrede("Frau Muster", "Frau laut Impressum", False)),
    # Said against a clear name: kept, but shown.
    ("Claudia", "Kruse", None, "MR",
     Anrede("Herr Kruse", "Herr laut Dropcontact, aber der Vorname spricht "
                          "dagegen - bitte prüfen", True)),
    # An unknown civility decides nothing.
    ("Anna", "Muster", None, "DR",
     Anrede("Frau Muster", "Vorname weiblich", False)),
    # No Anrede without a whole name, or for a firm.
    ("Anna", "", None, "MRS", Anrede("", "kein vollständiger Name", True)),
    ("Muster", "GmbH", None, None,
     Anrede("", "sieht nach Rolle/Firma aus, nicht nach Person", True)),
    ("Hans-Peter", "von  Muster", None, None,
     Anrede("Herr von Muster", "Vorname männlich", False)),
])
def test_the_anrede(first, last, impressum, civility, expected):
    assert salutation.anrede(first, last, impressum=impressum,
                             civility=civility) == expected
