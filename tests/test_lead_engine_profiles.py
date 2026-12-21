"""The profiles as data (phase 5, V5; lead_engine/profiles.py).

What it promises: version 1 is the old chain's profiles word for word - its
questions, its hard rules, its hint, its OSM tags and Overture categories;
when the old chain changes, a test here fails and Dafina decides about a
new version. In the database a version is written once and never changed;
only the measured threshold is set later.
"""
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import profiles
from pipeline import branchen_filter, zielgruppen
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)


def by_key():
    return {profile.key: profile for profile in profiles.VERSION_1}


# ------------------------------------------- the copies of the old chain

def test_the_questions_are_the_old_chains_word_for_word():
    found = by_key()
    assert found["it"].ai_question == branchen_filter.SYSTEM_PROMPT
    assert found["prozess"].ai_question == zielgruppen.PROZESS_SYSTEM_PROMPT
    assert found["unternehmensberater"].ai_question == (
        zielgruppen.BERATUNG_SYSTEM_PROMPT)
    assert found[profiles.AUTOMATION].ai_question == (
        branchen_filter.WETTBEWERBER_SYSTEM)
    for key in profiles.INDUSTRY:
        assert found[key].ai_question == (
            zielgruppen.zielgruppe(key).system_prompt)


def test_the_hard_rules_and_the_hint_are_the_old_chains():
    assert profiles.FOREIGN_WORDS == list(branchen_filter._FREMD)
    assert profiles.SOFTWARE_CATEGORY_WORDS == list(
        branchen_filter._EIGENE_SOFTWARE)
    assert branchen_filter._NIEDERLASSUNG.pattern == (
        r"\b(" + "|".join(profiles.BRANCH_WORDS) + r")\b")
    assert profiles.SOFTWARE_HINT == branchen_filter.software_hinweis(
        {"categories": ["Softwareentwickler"]})
    assert branchen_filter.AUSSCHLUSS_GRUENDE == (
        "niederlassung", "branchenfremd", "unsicher")


def test_the_page_is_cut_where_the_old_chain_cuts_it():
    asked = []

    class Ki:
        def frage(self, system, prompt):
            asked.append(prompt)
            return '{"passt": false, "typ": "x", "grund": "y"}'
    branchen_filter.firma_bewerten({"name": "Beispiel IT"}, "§" * 9000, Ki())
    branchen_filter.ist_wettbewerber({"name": "Beispiel IT"}, "§" * 9000,
                                     Ki())
    for prompt in asked:
        assert prompt.count("§") == profiles.TEXT_CHARS


def test_the_tags_and_categories_are_the_old_chains():
    found = by_key()
    for key in profiles.INDUSTRY:
        group = zielgruppen.zielgruppe(key)
        profile = found[key]
        assert profile.name == group.name
        assert profile.osm_tags == [list(pair) for pair in group.osm_merkmale]
        assert profile.overture_categories == list(group.overture_categories)
        assert profile.overture_exclude == list(group.overture_exclude)
        assert profile.automation_check == group.wettbewerber_pruefung


def test_every_profile_of_the_old_chain_is_there_and_the_names_agree():
    from lead_engine import history_import
    assert set(profiles.INDUSTRY) == set(zielgruppen.ZIELGRUPPEN)
    assert profiles.AUTOMATION == history_import.AUTOMATION_PROFILE
    assert history_import.PROFILE_VERSION == 1
    assert {key for key, _ in profiles.DEFINED} == set(profiles.KEYS)


# ---------------------------------------------------------- the database

@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    yield engine
    engine.dispose()


def test_ensure_writes_every_version_once(engine):
    with engine.begin() as connection:
        assert profiles.ensure(connection) == {"written": 4, "there": 0}
        assert profiles.ensure(connection) == {"written": 0, "there": 4}
        found = profiles.current(connection)
    assert set(found) == set(profiles.KEYS)
    assert found["it"].ai_question == branchen_filter.SYSTEM_PROMPT
    assert found["it"].rules["foreign_words"] == profiles.FOREIGN_WORDS
    assert found["it"].embedding_threshold is None


def test_a_version_in_the_database_is_never_changed(engine):
    with engine.begin() as connection:
        profiles.ensure(connection)
        connection.execute(sa.text(
            "UPDATE industry_profile SET rules = CAST(:rules AS jsonb) "
            "WHERE key = 'it'"), {"rules": json.dumps({"foreign_words": []})})
    with engine.begin() as connection, pytest.raises(
            profiles.ProfileRefused, match="a version is never changed"):
        profiles.ensure(connection)


def test_the_threshold_is_set_later_and_needs_its_model(engine):
    with engine.begin() as connection:
        profiles.ensure(connection)
        profiles.set_threshold(connection, "it", 1, "model-x", 0.21,
                               "measured in zone 30")
        found = profiles.current(connection)["it"]
        assert (found.embedding_model, found.embedding_threshold) == (
            "model-x", 0.21)
        assert found.threshold_set_at is not None
        assert profiles.ensure(connection) == {"written": 0, "there": 4}
        with pytest.raises(profiles.ProfileRefused, match="between 0 and 1"):
            profiles.set_threshold(connection, "it", 1, "model-x", 1.5, "")
        with pytest.raises(profiles.ProfileRefused, match="no profile"):
            profiles.set_threshold(connection, "it", 9, "model-x", 0.2, "")
    with engine.begin() as connection, pytest.raises(sa.exc.IntegrityError):
        connection.execute(sa.text(
            "UPDATE industry_profile SET embedding_model = NULL "
            "WHERE key = 'it'"))


def test_the_newest_version_is_the_current_one(engine):
    with engine.begin() as connection:
        profiles.ensure(connection)
        connection.execute(sa.text(
            "INSERT INTO industry_profile (key, version, kind, name, "
            "ai_question, description) VALUES ('it', 2, 'industry', "
            "'IT neu', 'Frage', 'Beschreibung')"))
        assert profiles.current(connection)["it"].version == 2
        assert profiles.load(connection, "it", 1).name == "IT-Dienstleister"
