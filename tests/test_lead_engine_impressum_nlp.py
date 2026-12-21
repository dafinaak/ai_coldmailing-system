"""spaCy and libpostal beside the rules (phase 4, step 5, 21.12.2026;
lead_engine/impressum_nlp.py and the helpers of lead_engine/
impressum_rules.py).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, step 5: invented names and
addresses. Most tests give the rules an invented language model, so that
they say exactly what the rules do with its answer; a few ask the real
German model (skipped where it is not installed), and libpostal's own test
runs only where it is built (the Mac and Docker, V5).
"""
from importlib import metadata

import pytest

from lead_engine import impressum_nlp as nlp
from lead_engine import impressum_rules as rules
from lead_engine import roles

GMBH = ("Beispiel Systemhaus GmbH", "Lindenstraße 5", "30159 Hannover")
ONE_PERSON = ("Weiß IT-Service", "Lindenstraße 5", "30159 Hannover")


def page(*lines, top=GMBH):
    head = "<br>".join(top)
    body = "".join(f"<p>{line}</p>" for line in lines)
    return (f"<html><body><h1>Impressum</h1><p>{head}</p>{body}"
            f"<p>Telefon: 0511 123456</p></body></html>")


def model(seen, asked=None):
    """An invented language model: it sees each name of `seen` wherever it
    stands, with its label. `seen` may also map a whole text to its
    answer."""
    def entities(text):
        if asked is not None:
            asked.append(text)
        if text in seen and isinstance(seen[text], tuple):
            return seen[text]
        found = []
        for name, label in seen.items():
            if isinstance(label, tuple):
                continue
            start = text.find(name)
            while start >= 0:
                found.append((start, start + len(name), label))
                start = text.find(name, start + 1)
        return tuple(sorted(found))
    return entities


def heads(reading):
    return [(p.full_name, p.role, p.group, p.how, p.nlp)
            for p in reading.persons]


# ------------------------------------------------ the second opinion

def test_a_head_the_model_sees_as_a_person_stays_sure():
    reading = rules.read(page("Geschäftsführer: Jörg Weiß"),
                         entities=model({"Jörg Weiß": "PER"}))
    assert reading.sure
    assert heads(reading) == [("Jörg Weiß", "Geschäftsführer",
                               roles.MANAGING_DIRECTOR, "role_line",
                               "person")]


def test_a_head_the_model_sees_only_as_a_place_makes_the_page_unsure():
    reading = rules.read(page("Inhaber: Haus Meier"),
                         entities=model({"Haus Meier": "LOC"}))
    assert rules.NOT_A_PERSON in reading.unsure
    assert [p.nlp for p in reading.persons] == ["not_person"]


def test_the_name_alone_speaks_when_the_line_misleads():
    """The model reads "Dipl.-Ing. Jörg Weiß" on the line as a firm, the
    name alone as a person: a person, and the page stays sure."""
    line = "Geschäftsführer: Dipl.-Ing. Jörg Weiß"
    reading = rules.read(page(line), entities=model({
        line: ((17, 37, "ORG"),), "Jörg Weiß": ((0, 9, "PER"),)}))
    assert reading.sure
    assert [p.nlp for p in reading.persons] == ["person"]


def test_the_last_name_inside_the_firms_name_is_not_the_persons():
    line = "Weiß Systeme, Geschäftsführer Jörg Weiß"
    assert rules._name_span(line, "Jörg", "Weiß") == (30, 39)
    reading = rules.read(page(line), entities=model({
        "Weiß Systeme": "ORG", "Jörg Weiß": "PER"}))
    assert [p.nlp for p in reading.persons] == ["person"]
    assert rules.NOT_A_PERSON not in reading.unsure


def test_a_model_that_sees_nothing_changes_nothing():
    html = page("Geschäftsführer: Jörg Weiß, Anna Beispiel",
                "Prokurist: Hans Beispiel")
    alone = rules.read(html)
    helped = rules.read(html, entities=model({}))
    assert helped.raw() == alone.raw()
    assert [p.nlp for p in helped.persons] == [None, None]


# ------------------------------------- the owner of a firm of one person

SENTENCE = "Diese Website wird betrieben von Jörg Weiß."


def test_the_model_finds_the_owner_the_rules_could_not():
    alone = rules.read(page(SENTENCE, top=ONE_PERSON))
    assert alone.unsure == [rules.NO_HEAD]
    reading = rules.read(page(SENTENCE, top=ONE_PERSON),
                         entities=model({"Jörg Weiß": "PER"}))
    assert reading.sure
    assert heads(reading) == [("Jörg Weiß", "", roles.OWNER,
                               "language_model_one_person", "person")]


def test_two_persons_on_the_owners_lines_stay_unsure():
    reading = rules.read(
        page("Betrieben von Jörg Weiß und Sabine Krüger.", top=ONE_PERSON),
        entities=model({"Jörg Weiß": "PER", "Sabine Krüger": "PER"}))
    assert reading.persons == []
    assert reading.unsure == [rules.SEVERAL_OWNERS]


@pytest.mark.parametrize("name", ["G. Hellberg", "Max Mustermann",
                                  "Weiß IT-Service"])
def test_a_name_the_rules_refuse_stays_out_whatever_the_model_sees(name):
    reading = rules.read(page(f"Diese Website betreibt {name}.",
                              top=ONE_PERSON),
                         entities=model({name: "PER"}))
    assert reading.persons == []
    assert rules.NO_HEAD in reading.unsure


def test_at_a_firm_with_a_legal_form_the_model_makes_no_head():
    asked = []
    reading = rules.read(page(SENTENCE), entities=model({"Jörg Weiß":
                                                         "PER"}, asked))
    assert reading.persons == []
    assert reading.unsure == [rules.NO_HEAD]
    assert SENTENCE not in asked


def test_a_person_of_the_contact_part_is_not_the_owner():
    reading = rules.read(page("Kontakt", "Schreiben Sie an Jörg Weiß.",
                              top=ONE_PERSON),
                         entities=model({"Jörg Weiß": "PER"}))
    assert reading.persons == []
    assert rules.NO_HEAD in reading.unsure


def test_the_rules_own_owner_needs_no_model():
    asked = []
    reading = rules.read(page(top=("Jörg Weiß", "Lindenstraße 5",
                                   "30159 Hannover")),
                         entities=model({"Jörg Weiß": "PER"}, asked))
    assert heads(reading) == [("Jörg Weiß", "", roles.OWNER,
                               "one_person_owner", "person")]
    assert asked == ["Jörg Weiß", "Jörg Weiß"]   # the line and the name


# --------------------------------------------------------- libpostal

def split(answers, asked=None):
    def splitter(text):
        if asked is not None:
            asked.append(text)
        return answers.get(text)
    return splitter


def test_an_address_the_rules_cannot_split_is_split_by_libpostal():
    top = ("Beispiel Systemhaus GmbH", "Lindenstraße 5, Hannover (30159)")
    html = page("Geschäftsführer: Jörg Weiß", top=top)
    assert rules.read(html).postcode is None
    reading = rules.read(html, split=split({
        "Lindenstraße 5, Hannover (30159)": ("Lindenstraße 5", "30159",
                                             "Hannover")}))
    assert (reading.street.value, reading.postcode.value,
            reading.city.value) == ("Lindenstraße 5", "30159", "Hannover")
    assert reading.address_by == "libpostal"
    assert rules.read(page()).address_by == "rules"


def test_libpostal_is_not_asked_when_the_rules_split_the_address():
    asked = []
    rules.read(page("Geschäftsführer: Jörg Weiß"), split=split({}, asked))
    assert asked == []


def test_libpostals_postcode_must_stand_on_the_line():
    top = ("Beispiel Systemhaus GmbH", "Lindenstraße 5, Hannover (30159)")
    reading = rules.read(page(top=top), split=split({
        "Lindenstraße 5, Hannover (30159)": ("Lindenstraße 5", "30161",
                                             "Hannover")}))
    assert reading.postcode is None and reading.address_by is None


def test_a_register_number_is_never_given_to_libpostal():
    asked = []
    rules.read(page("Amtsgericht Hannover", "HRB 12345",
                    top=("Beispiel Systemhaus GmbH",)),
               split=split({}, asked))
    assert not any("12345" in text for text in asked)


def test_libpostals_answer_keeps_the_pages_spelling(monkeypatch):
    monkeypatch.setattr(nlp, "parse_address", lambda text, country: [
        ("lindenstraße", "road"), ("5", "house_number"),
        ("hannover-linden", "city"), ("d-30159", "postcode")])
    assert nlp.split_address("Lindenstraße 5, Hannover-Linden (D-30159)") == (
        "Lindenstraße 5", "30159", "Hannover-Linden")


@pytest.mark.parametrize("answer", [
    [("hannover", "city"), ("3015", "postcode")],
    [("lindenstraße", "road"), ("30159", "postcode")],
    [("berlin", "city"), ("30159", "postcode")]])
def test_libpostal_without_a_postcode_or_a_city_on_the_line_gives_nothing(
        monkeypatch, answer):
    monkeypatch.setattr(nlp, "parse_address", lambda text, country: answer)
    assert nlp.split_address("Lindenstraße 5, Hannover (30159)") is None


def test_without_libpostal_nothing_is_split(monkeypatch):
    monkeypatch.setattr(nlp, "parse_address", None)
    assert nlp.split_address("Lindenstraße 5, Hannover (30159)") is None


@pytest.mark.skipif(nlp.parse_address is None,
                    reason="libpostal is built only on the Mac and in Docker")
def test_the_real_libpostal_splits_an_address():
    street, postcode, city = nlp.split_address(
        "Lindenstraße 5, Hannover (30159)")
    assert (postcode, city) == ("30159", "Hannover")


# ------------------------------------------------------ the real model

def _model_installed():
    try:
        metadata.version(nlp.MODEL)
        return True
    except metadata.PackageNotFoundError:
        return False


real = pytest.mark.skipif(not _model_installed(),
                          reason="spaCy's German model is not installed")


@real
def test_the_real_model_sees_a_head_as_a_person():
    reading = nlp.read(page("Geschäftsführer: Jörg Weiß"))
    assert reading.sure
    assert [p.nlp for p in reading.persons] == ["person"]
    assert reading.nlp_version.startswith("spacy-")
    assert reading.raw()["nlp_version"] == nlp.version()


@real
@pytest.mark.parametrize("name", ["Haus Meier", "Elbe Weser"])
def test_the_real_model_doubts_a_place_the_rules_took_for_a_name(name):
    assert rules._person(name)[0] is not None      # the rules alone take it
    reading = nlp.read(page(f"Inhaber: {name}"))
    assert rules.NOT_A_PERSON in reading.unsure


@real
def test_the_real_model_finds_the_owner_in_a_sentence():
    reading = nlp.read(page(SENTENCE, top=ONE_PERSON))
    assert heads(reading) == [("Jörg Weiß", "", roles.OWNER,
                               "language_model_one_person", "person")]


@real
def test_the_real_model_loads_only_its_recogniser_of_names():
    assert nlp.model().pipe_names == ["ner"]


def test_without_spacy_a_reading_is_refused(monkeypatch):
    def missing(name):
        raise metadata.PackageNotFoundError(name)
    nlp.version.cache_clear()
    monkeypatch.setattr(nlp.metadata, "version", missing)
    try:
        with pytest.raises(nlp.NlpMissing,
                           match="requirements-lead-engine.txt"):
            nlp.read(page())
    finally:
        nlp.version.cache_clear()


def test_the_version_says_whether_libpostal_was_there(monkeypatch):
    nlp.version.cache_clear()
    monkeypatch.setattr(nlp.metadata, "version", lambda name: "9.9")
    monkeypatch.setattr(nlp, "parse_address", None)
    try:
        assert nlp.version() == (
            "spacy-9.9/de_core_news_md-9.9/no-libpostal")
    finally:
        nlp.version.cache_clear()
