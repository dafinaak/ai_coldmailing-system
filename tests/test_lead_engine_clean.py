"""How values are written into the Lead Engine database.

The cases come from the old chain's data (16.12.2026): a domain with a
port ("teslalogger.de:8808"), one with a space after it ("eq24pay.de "),
one that is broken ("htps:"), general addresses with capitals or two
addresses in one field.
"""
import pytest

from lead_engine import clean


@pytest.mark.parametrize("value, expected", [
    ("https://www.Firma.de/impressum", "firma.de"),
    ("eq24pay.de ", "eq24pay.de"),
    ("teslalogger.de:8808", "teslalogger.de"),
    ("WWW.firma.de", "firma.de"),
    ("www.www.firma.de", "firma.de"),
    ("firma.de.", "firma.de"),
    # A subdomain is a firm's own address: two firms at one hosting
    # provider must not become one.
    ("firma.jimdo.de", "firma.jimdo.de"),
    ("http://firma.de?x=1", "firma.de"),
])
def test_domain(value, expected):
    assert clean.domain(value) == expected


@pytest.mark.parametrize("value", [
    "htps:", "http://htps://www.ij-Jeschak.de", "", "   ", None,
    "localhost", "fir ma.de"])
def test_a_domain_that_is_not_one_is_none(value):
    assert clean.domain(value) is None


@pytest.mark.parametrize("value, expected", [
    (" Info@Firma.DE ", "info@firma.de"),
    ("mailto:office@firma.de", "office@firma.de"),
    ("anna.alt@sub.firma.de", "anna.alt@sub.firma.de"),
])
def test_address(value, expected):
    assert clean.address(value) == expected


@pytest.mark.parametrize("value", [
    "info@firma", "@firma.de", "info@", "a@b@firma.de", "in fo@firma.de",
    "", None, "keine"])
def test_an_address_that_is_not_one_is_none(value):
    assert clean.address(value) is None


@pytest.mark.parametrize("value, expected", [
    ("info@a.de, office@a.de", ["info@a.de", "office@a.de"]),
    ("Info@a.de; info@a.de", ["info@a.de"]),
    ("info@a.de / office@a.de", ["info@a.de", "office@a.de"]),
    ("info@a.de kaputt@", ["info@a.de"]),
    ("", []),
    (None, []),
])
def test_addresses_in_one_field(value, expected):
    assert clean.addresses(value) == expected


@pytest.mark.parametrize("name, key, title", [
    ("Max Müller", "max müller", None),
    ("Dr. Max Müller", "max müller", "Dr."),
    ("Prof. Dr.-Ing. Hans Weiß", "hans weiss", "Prof. Dr.-Ing."),
    ("Dipl.-Kfm. Jens Ober", "jens ober", "Dipl.-Kfm."),
    ("M.Sc. Lea Klein", "lea klein", "M.Sc."),
    ("Dr. med. Eva Roth", "eva roth", "Dr. med."),
    ("Hans-Peter Schmidt, MBA", "hans-peter schmidt", "MBA"),
    ("  Max   Müller ", "max müller", None),
    # An initial is part of the name, not a title ("h" alone is one in
    # "h.c.").
    ("Hans H. Müller", "hans h. müller", None),
    # "Ma" and "Ba" are family names here, not degrees: a degree without
    # dots counts only when it cannot be a name.
    ("Anna Ma", "anna ma", None),
    ("Linh Ba", "linh ba", None),
])
def test_name_key_and_title(name, key, title):
    assert clean.name_key(name) == key
    assert clean.title(name) == title


def test_a_name_that_is_only_a_title_keeps_its_words():
    assert clean.name_key("Dr.") == "dr."
    assert clean.title("Dr.") is None


def test_the_key_is_already_in_small_letters():
    # The database checks name_key = lower(name_key).
    for name in ("ÄRZTIN ÖZTÜRK", "Weiß", "Łukasz Żak"):
        assert clean.name_key(name) == clean.name_key(name).lower()
