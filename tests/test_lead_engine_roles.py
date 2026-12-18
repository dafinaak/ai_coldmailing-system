"""Which group a role belongs to, and which persons are not stored.

The cases are role texts as they stand in the old chain's data (counted on
16.12.2026): "Vertreten durch" 619 times, "Inh." 64, "GF" 10, "Partner mit
Prokura" twice. The old ranking (pipeline/decision_maker.py) knows none of
the first three, so without these rules about 700 heads of firms would be
"unknown".
"""
import pytest

from lead_engine import roles


@pytest.mark.parametrize("role, group", [
    # The four groups of the old ranking, in its order.
    ("Inhaber", "owner"),
    ("Mitinhaberin", "owner"),
    ("Owner", "owner"),
    ("CEO", "ceo"),
    ("Geschäftsführer", "managing_director"),
    ("Geschaeftsfuehrerin", "managing_director"),
    ("Geschäftsleitung", "managing_director"),
    ("Managing Director", "managing_director"),
    ("Gründer", "founder"),
    ("Founder", "founder"),
    # Two titles: the first group of the old order wins, as it always did.
    ("Gründer & Geschäftsführer", "managing_director"),
    # The old fifth group, split up.
    ("Vorstand", "board"),
    ("Vorstandsvorsitzender", "board"),
    ("Mitglied des Vorstands (COO)", "board"),
    ("Partner", "partner"),
    ("Gesellschafter (Partner)", "partner"),
    ("Institutsleiter", "management"),
    ("Head of Sales", "management"),
    ("Executive-Sparringspartnerin und Beraterin", "management"),
    # What the old ranking did not know.
    ("Inh.", "owner"),
    ("Einzelunternehmer", "owner"),
    ("GF", "managing_director"),
    ("Gesellschafter", "partner"),
    ("Persönlich haftender Gesellschafter", "partner"),
    ("Vertretungsberechtigte Gesellschafter", "partner"),
    ("1. Vorsitzender", "board"),
    ("Managing Board", "board"),
    ("Vertreten durch", "representative"),
    ("VERTRETEN DURCH", "representative"),
    ("Vertretungsberechtigt", "representative"),
    ("Represented by", "representative"),
    ("Management", "management"),
    ("Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV", "content_responsible"),
    ("Inhaltlich Verantwortlicher", "content_responsible"),
    ("Redaktionell verantwortlich", "content_responsible"),
    ("Herausgeber", "content_responsible"),
    ("Liquidator", "unknown"),
    ("", "unknown"),
    ("   ", "unknown"),
    (None, "unknown"),
])
def test_role_group(role, group):
    assert roles.role_group(role) == group


@pytest.mark.parametrize("role", [
    "Prokurist", "Prokuristin", "Prokura", "Gesamtprokura",
    "Leiter Vertrieb, Prokurist"])
def test_a_role_that_is_only_prokura_is_a_prokurist(role):
    assert roles.role_group(role) == "prokurist"


@pytest.mark.parametrize("role, group", [
    ("Geschäftsführer und Prokurist", "managing_director"),
    ("Inhaber und Prokurist", "owner"),
    ("Partner mit Prokura", "partner"),
])
def test_a_head_with_prokura_stays_a_head(role, group):
    # AGENTS.md, 26.11.2026: a Prokurist is left out "when mentioned only
    # as such". A managing director who also has Prokura is a head.
    assert roles.role_group(role) == group


@pytest.mark.parametrize("role", [
    "Vorsitzender des Aufsichtsrats", "Aufsichtsratsvorsitzender",
    "Aufsichtsratvorsitzender", "Beirat"])
def test_the_supervisory_board_is_not_a_head(role):
    # "Vorsitzender" alone is the chair of an association, but the chair
    # of the supervisory board controls the head, it does not lead.
    assert roles.role_group(role) == "supervisory"


@pytest.mark.parametrize("role", [
    "Ansprechpartner", "Ansprechpartner für Webseiteninhalte"])
def test_a_contact_person_is_not_a_partner(role):
    assert roles.role_group(role) == "contact"


def test_prokurist_supervisory_board_and_contacts_are_not_stored():
    # AGENTS.md, 26.11.2026 and 15.12.2026; the database refuses a
    # Prokurist on its own (models.Person, constraint no_prokurist).
    assert roles.NOT_STORED == {"prokurist", "supervisory", "contact"}
    for group in roles.NOT_STORED:
        assert not roles.stored(group)
    assert roles.stored("unknown")
    assert roles.stored("content_responsible")


def test_the_first_groups_are_the_old_ranking_word_for_word():
    # Written out in lead_engine/roles.py so that the Lead Engine's
    # containers do not need the old chain's code - and held to it here.
    from pipeline.decision_maker import ROLE_GROUPS

    copied = tuple(words for _, words in roles._OLD_ORDER) + (roles._OLD_REST,)
    assert copied == ROLE_GROUPS


def test_every_group_is_named_and_heads_are_a_part_of_them():
    assert roles.HEADS < set(roles.GROUPS)
    assert roles.NOT_STORED < set(roles.GROUPS)
    assert not roles.HEADS & roles.NOT_STORED
    assert "unknown" not in roles.HEADS
    assert "content_responsible" not in roles.HEADS
