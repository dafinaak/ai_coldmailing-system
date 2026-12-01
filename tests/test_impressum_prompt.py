"""Which people the Impressum instruction asks the AI for.

Dafina decided on 26.11.2026: the whole top of the company counts (CEO,
Vorstand, Geschaeftsleitung, ...), and in a one-person business the person
named as the provider is the owner even without the word "Inhaber".
Prokurist and Aufsichtsrat stay out - they are not at the top.

Why a test on text: Claude Haiku 5.5 follows the instruction word for word.
Under the old wording it found nobody on 13 of 96 one-person businesses
(measured 26.11.2026). If a later edit drops one of these rules, the
contacts disappear silently - this test makes that loud.
"""
from pipeline.sources.impressum import SYSTEM_AUFTRAG


def test_the_top_of_the_company_is_asked_for():
    for role in ("Inhaber", "Geschaeftsfuehrer", "CEO", "Managing Director",
                 "Vorstand", "Geschaeftsleitung", "vertreten durch"):
        assert role in SYSTEM_AUFTRAG, role


def test_a_one_person_business_gives_its_owner():
    assert "Einzelunternehmen" in SYSTEM_AUFTRAG
    assert 'auch wenn das Wort "Inhaber" fehlt' in SYSTEM_AUFTRAG
    # Second measurement, 26.11.2026: two one-person firms name their owner
    # only as "verantwortlich" (under § 5 DDG and the old § 6 TDG) - the
    # exclusion of that role must not hit them.
    assert "AUSSER beim Einzelunternehmen" in SYSTEM_AUFTRAG


def test_roles_below_the_top_stay_out():
    rule = next(line for line in SYSTEM_AUFTRAG.splitlines()
                if line.startswith("- Nicht nehmen"))
    block = SYSTEM_AUFTRAG[SYSTEM_AUFTRAG.index(rule):]
    for role in ("Prokurist", "Aufsichtsrat", "Verantwortlich fuer den Inhalt",
                 "Datenschutzbeauftragter"):
        assert role in block.split("- Ignoriere")[0], role
