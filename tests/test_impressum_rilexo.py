"""werkzeuge/impressum-rilexo.py - reads the Impressum again for firms that
wait for a name, without rebuilding firmen.json.

Why (26.11.2026): Dafina wants the ~548 IT firms with a fitting profile but
no person read again with the new instruction (top management, one-person
firms). The chain (zona32-lauf.py) would rebuild firmen.json from scratch -
and in 17 old folders (zones 32-39) that file holds data found nowhere
else: 3,562 descriptions, 3,196 employee counts, 1,326 legal forms and 250
profile re-judgments of 03.09.2026 (110 changed the decision). A rebuild
would erase them silently. These tests hold the tool to: read with the
chain's own function, and change ONLY the person fields.

Nothing is sent anywhere; the Impressum pages and the AI are fakes.
"""
import importlib.util
import json
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent

CREDIT_GONE = RuntimeError(
    "Anthropic antwortet mit 400: Error code: 400 - {'type': 'error', "
    "'error': {'type': 'invalid_request_error', 'message': 'Your credit "
    "balance is too low to access the Anthropic API.'}}")


def load(monkeypatch, filename, name):
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    spec = importlib.util.spec_from_file_location(
        name, PROJECT / "werkzeuge" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeImpressum:
    def __init__(self, answers, read_log):
        self.answers, self.read_log = answers, read_log

    def impressum_text(self, website):
        return f"Impressum von {website}"

    def entscheider_lesen(self, text_, name, domain):
        self.read_log.append(domain)
        answer = self.answers[domain]
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeKI:
    model = "claude-haiku-5-5"
    calls = 0

    def cost_usd(self):
        return 0.0


@pytest.fixture
def tools(monkeypatch, tmp_path):
    chain = load(monkeypatch, "zona32-lauf.py", "chain_for_rilexo")
    tool = load(monkeypatch, "impressum-rilexo.py", "tool_impressum_rilexo")
    monkeypatch.setattr(tool, "LEAD_SOURCES", tmp_path)
    monkeypatch.setattr(chain, "GLEICHZEITIG", 1)
    monkeypatch.setattr(chain, "KI", FakeKI)
    read_log = []

    def answers(table):
        monkeypatch.setattr(chain, "ImpressumQuelle",
                            lambda ki: FakeImpressum(table, read_log))
    return tool, chain, answers, read_log


def firm(domain, *, fits=True, automation="no", website=True, persons=()):
    return {"name": domain.split(".")[0].title(), "domain": domain,
            "website": f"https://{domain}/" if website else "",
            "profil_passt": fits, "offers_automation_services": automation,
            "entscheider": list(persons),
            "campaign_ineligibility_reason": "no_decision_maker",
            "impressum_grund": "asnje person ne impressum",
            # data that lives only here in the old folders:
            "beschreibung": f"Text ueber {domain}", "mitarbeiter": "10-49",
            "profil_alt": {"passt": False}}


NOBODY = {"personen": [], "grund": "asnje person ne impressum", "telefon": ""}
ANNA = {"personen": [{"vorname": "Anna", "nachname": "Muster",
                      "rolle": "Inhaberin"}], "grund": "", "telefon": "0521 1"}
BOSS = {"personen": [{"vorname": "Bea", "nachname": "Boss",
                      "rolle": "Geschaeftsfuehrerin"}],
        "grund": "", "telefon": ""}


def folder(root, name, firms, impressum):
    d = root / name
    d.mkdir(parents=True)
    (d / "firmen.json").write_text(json.dumps(firms), encoding="utf-8")
    (d / "04-impressum.json").write_text(json.dumps(impressum),
                                         encoding="utf-8")
    return d


def read(d, name):
    return json.loads((d / name).read_text(encoding="utf-8"))


def test_reads_only_the_firms_that_wait_for_a_name(tools, tmp_path):
    tool, chain, answers, read_log = tools
    d = folder(tmp_path, "zona33-bielefeld-2026-08-25", [
        firm("a.de"),                                   # waits -> read
        firm("b.de", persons=[{"name": "X Y"}]),        # has a person
        firm("c.de", fits=False),                       # outside profile
        firm("d.de", automation="uncertain"),           # unsure
        firm("e.de", website=False),                    # no website
    ], {"a.de": NOBODY, "c.de": NOBODY, "d.de": NOBODY})
    answers({"a.de": ANNA})

    assert tool.main(["--zielgruppe=it"], chain=chain) == 0

    assert read_log == ["a.de"]
    firms = {f["domain"]: f for f in read(d, "firmen.json")}
    a = firms["a.de"]
    assert a["entscheider"][0]["nachname"] == "Muster"
    assert a["entscheider_primaer"]["vorname"] == "Anna"
    assert a["campaign_ineligibility_reason"] == \
        "personal_decision_maker_email_missing"
    assert a["impressum_grund"] == ""
    # Everything else stays exactly as it was - for every firm.
    for domain, f in firms.items():
        assert f["beschreibung"] == f"Text ueber {domain}"
        assert f["mitarbeiter"] == "10-49"
        assert f["profil_alt"] == {"passt": False}
    assert firms["c.de"]["profil_passt"] is False
    assert read(d, "04-impressum.json")["a.de"]["personen"]
    assert any(".para-" in p.name and p.name.startswith("firmen.json")
               for p in d.iterdir())


def test_a_page_that_still_has_nobody_keeps_the_firm_waiting(tools,
                                                              tmp_path):
    tool, chain, answers, _ = tools
    waiting = firm("a.de")
    waiting["impressum_grund"] = "impressum i palexueshem"
    d = folder(tmp_path, "zona45-essen-2026-09-29", [waiting],
               {"a.de": {"personen": [], "grund": "impressum i palexueshem",
                         "telefon": ""}})
    # Today the page is readable, but nobody is named on it.
    answers({"a.de": {"personen": []}})

    tool.main(["--zielgruppe=it"], chain=chain)

    [a] = read(d, "firmen.json")
    assert a["entscheider"] == []
    assert a["campaign_ineligibility_reason"] == "no_decision_maker"
    assert a["impressum_grund"] == "asnje person ne impressum"


def test_look_only_reads_and_changes_nothing(tools, tmp_path):
    tool, chain, answers, read_log = tools
    d = folder(tmp_path, "zona45-essen-2026-09-29", [firm("a.de")],
               {"a.de": NOBODY})
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    answers({"a.de": ANNA})

    tool.main(["--zielgruppe=it", "--show-only"], chain=chain)

    assert read_log == []
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before


def test_an_empty_credit_stops_the_run_and_keeps_what_was_read(tools,
                                                               tmp_path):
    tool, chain, answers, _ = tools
    d = folder(tmp_path, "zona45-essen-2026-09-29",
               [firm("a.de"), firm("b.de"), firm("c.de")],
               {"a.de": NOBODY, "b.de": NOBODY, "c.de": NOBODY})
    answers({"a.de": ANNA, "b.de": CREDIT_GONE, "c.de": BOSS})

    with pytest.raises(SystemExit):
        tool.main(["--zielgruppe=it"], chain=chain)

    firms = {f["domain"]: f for f in read(d, "firmen.json")}
    assert firms["a.de"]["entscheider"], "read before the stop: kept"
    assert firms["b.de"]["entscheider"] == []
    assert firms["c.de"]["entscheider"] == []
    imp = read(d, "04-impressum.json")
    assert "a.de" in imp
    # b and c were not read: they must wait for the next run, not count
    # as "nobody there".
    assert "b.de" not in imp and "c.de" not in imp

    answers({"b.de": BOSS, "c.de": BOSS})
    tool.main(["--zielgruppe=it"], chain=chain)
    firms = {f["domain"]: f for f in read(d, "firmen.json")}
    assert firms["b.de"]["entscheider"][0]["nachname"] == "Boss"
    assert firms["c.de"]["entscheider"][0]["nachname"] == "Boss"
    assert firms["a.de"]["entscheider"][0]["nachname"] == "Muster"


def test_only_the_chosen_zones(tools, tmp_path):
    tool, chain, answers, read_log = tools
    folder(tmp_path, "zona45-essen-2026-09-29", [firm("a.de")],
           {"a.de": NOBODY})
    other = folder(tmp_path, "zona47-duisburg-2026-09-29",
                   [firm("z.de")], {"z.de": NOBODY})
    before = {p.name: p.read_bytes() for p in other.iterdir()}
    answers({"a.de": ANNA, "z.de": ANNA})

    tool.main(["--zielgruppe=it", "--zones=45"], chain=chain)

    assert read_log == ["a.de"]
    assert {p.name: p.read_bytes() for p in other.iterdir()} == before


def test_a_typo_stops(tools, tmp_path):
    tool, chain, _, _ = tools
    with pytest.raises(SystemExit):
        tool.main(["--zielgruppe=it", "--show-onl"], chain=chain)


def test_person_fields_match_the_chain_exactly(tools, monkeypatch):
    """The four fields are written here AND by the chain's firmen_json_bauen.
    If one of them changes the order of roles or the reason, the other
    must follow - this test fails until it does."""
    tool, chain, _, _ = tools
    captured = {}
    monkeypatch.setattr(chain, "schreiben",
                        lambda name, data: captured.__setitem__(name, data))
    monkeypatch.setattr(chain, "log", lambda *a: None)
    imp = {"personen": [
        {"vorname": "Paul", "nachname": "Prokura", "rolle": "Prokurist"},
        {"vorname": "", "nachname": "", "rolle": "Inhaber"},
        {"vorname": "Ina", "nachname": "Haber", "rolle": "Inhaberin",
         "linkedin": "https://linkedin.example/ina"}],
        "grund": "", "telefon": "0521 99"}
    raw = {"name": "Muster", "domain": "m.de", "website": "https://m.de/"}

    chain.firmen_json_bauen([raw], {"m.de": {"passt": True}},
                            {"m.de": {"wettbewerber": False,
                                      "unsicher": False}}, {"m.de": imp})
    [by_chain] = captured["firmen.json"]

    mine = {"domain": "m.de", "entscheider": [],
            "campaign_ineligibility_reason": "no_decision_maker"}
    tool.write_person_fields(mine, imp)
    for field in ("entscheider", "entscheider_primaer", "impressum_grund",
                  "campaign_ineligibility_reason"):
        assert mine[field] == by_chain[field], field
