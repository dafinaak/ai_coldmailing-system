"""Overture firms take the Maps path - same identity, same checks (A4).

Dafina's order of 10.12.2026 names rules that do not change with a new
source:

  - one kennung = one firma_uid, no automatic merge by name or by name +
    postal code (AGENTS.md, 08.09.2026);
  - no filter on the legal form (CompanyScout had one; we do not take it);
  - an Overture firm passes the same checks as a Maps firm - profile,
    automation, Impressum, and only then Dropcontact - with no way around
    them.

The firms here are real module output: Overture places written to small
test files and read by pipeline.sources.overture, then handed to
werkzeuge/zona32-lauf.py the way the zone chain hands them over
(--firmen=). The AI, the web pages and the Impressum are fakes: nothing
is sent anywhere, nothing costs money.
"""
import importlib.util
import json
import sys
from pathlib import Path

from pipeline import master_db, stamm_db, zielgruppen
from pipeline.sources import overture
from tests.test_overture import (EUROPE_NORTH, HANNOVER, LIST, fake_stac,
                                 place, write_places)

PROJECT = Path(__file__).resolve().parent.parent


def overture_firms(tmp_path, places, profile="it"):
    data = write_places(tmp_path / "part-00011.parquet", places)
    source = overture.OvertureSource(
        get_json=fake_stac([("00011", EUROPE_NORTH, data)]),
        allowed_prefixes=(str(tmp_path),))
    group = zielgruppen.zielgruppe(profile)
    return source.search(circles=[(HANNOVER, 10.0)], postcodes=LIST,
                         categories=group.overture_categories,
                         exclude=group.overture_exclude)


def run_tool(monkeypatch, tmp_path):
    """werkzeuge/zona32-lauf.py, without the real .env, working in tmp."""
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    spec = importlib.util.spec_from_file_location(
        "run_tool_for_overture", PROJECT / "werkzeuge" / "zona32-lauf.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    leadquellen = tmp_path / "laeufe" / "leadquellen"
    leadquellen.mkdir(parents=True)
    (leadquellen / "plz-test.txt").write_text("\n".join(LIST) + "\n",
                                              encoding="utf-8")
    monkeypatch.setattr(tool, "PROJEKT", tmp_path)
    monkeypatch.setattr(tool, "PLZ_LISTE", leadquellen / "plz-test.txt")
    monkeypatch.setattr(tool, "LAUF", leadquellen / "zonaT-overture-test")
    monkeypatch.setattr(tool, "GLEICHZEITIG", 1)
    monkeypatch.setattr(tool, "log", lambda *parts: None)
    return tool


def firmen_file(tmp_path, firms):
    path = tmp_path / "overture-firmen.json"
    path.write_text(json.dumps(firms, ensure_ascii=False), encoding="utf-8")
    return path


# ----------------------------------------------------------------- identity

def test_overture_firms_enter_the_run_under_their_own_identity(monkeypatch,
                                                               tmp_path):
    firms = overture_firms(tmp_path, [
        place(id="o1"),
        place(id="o2", name="Alpha EDV",
              websites=["https://www.facebook.com/alpha"])])
    tool = run_tool(monkeypatch, tmp_path)
    loaded = tool.firmen_laden(str(firmen_file(tmp_path, firms)))
    assert [master_db._kennung(f) for f in loaded] == ["alpha edv",
                                                       "nordfalke-it.de"]
    assert {f["quelle"] for f in loaded} == {"overture"}
    assert all(f["plz_bestaetigt"] for f in loaded)
    assert [f["overture_id"] for f in loaded] == ["o2", "o1"]


def test_domain_is_the_one_the_maps_path_computes(monkeypatch, tmp_path):
    """Maps firms get their domain from zona32-lauf.domain_von, Overture
    firms from the source. If the two ever split, the same firm found by
    both would become two companies. Checked on real data on 10.12.2026:
    956 Overture links of zone 30 - no difference."""
    forms = ["https://www.alpha-it.de/", "http://beta-it.de",
             "https://Gamma-IT.DE/kontakt",
             "https://www.delta-it.de/?utm_source=gmb", "epsilon-it.de",
             "www.zeta-it.de/impressum"]
    firms = overture_firms(tmp_path, [
        place(id=f"o{i}", name=f"Firma {i}", websites=[url])
        for i, url in enumerate(forms)])
    tool = run_tool(monkeypatch, tmp_path)
    assert len(firms) == len(forms)
    for firm in firms:
        assert firm["domain"] == tool.domain_von(firm["website"])


def test_same_name_and_postal_code_stays_two_firms(monkeypatch, tmp_path):
    """No merge by name + postal code - not in the source, not in the run,
    not in stamm.db (AGENTS.md, 08.09.2026)."""
    firms = overture_firms(tmp_path, [
        place(id="o1", name="IT-Service Hannover",
              websites=["https://it-service-a.de"]),
        place(id="o2", name="IT-Service Hannover",
              websites=["https://it-service-b.de"])])
    assert len(firms) == 2
    tool = run_tool(monkeypatch, tmp_path)
    loaded = tool.firmen_laden(str(firmen_file(tmp_path, firms)))
    kennungen = [master_db._kennung(f) for f in loaded]
    assert kennungen == ["it-service-a.de", "it-service-b.de"]
    uids = stamm_db.uids_fuer(tmp_path / "daten", kennungen)
    assert len(set(uids.values())) == 2


def test_no_filter_on_the_legal_form(monkeypatch, tmp_path):
    """A sole trader without GmbH or e.K. is as welcome as a GmbH."""
    firms = overture_firms(tmp_path, [
        place(id="o1", name="Max Mustermann EDV-Service",
              websites=["https://mustermann-edv.de"]),
        place(id="o2", name="Müller IT e.K.", websites=["https://mueller-it.de"]),
        place(id="o3", name="Nordfalke IT GmbH")])
    assert len(firms) == 3
    tool = run_tool(monkeypatch, tmp_path)
    assert len(tool.firmen_laden(str(firmen_file(tmp_path, firms)))) == 3


# ------------------------------------------------- the same checks as Maps

class FakeKI:
    model = "claude-haiku-5-5"
    anbieter = "claude"
    calls = input_tokens = output_tokens = fallback_answers = 0

    def cost_usd(self):
        return 0.0


def test_overture_firms_take_every_check_of_the_run(monkeypatch, tmp_path):
    """The whole run (main) with fake pages, fake AI and a fake Impressum:
    an Overture firm is judged for its profile and for automation, its
    Impressum is read only when it fits, and the final gate decides -
    there is no way around any step."""
    firms = overture_firms(tmp_path, [
        place(id="o1"),                                  # fits the profile
        place(id="o2", name="Alpha EDV",                 # page on Facebook
              websites=["https://www.facebook.com/alpha"])])
    tool = run_tool(monkeypatch, tmp_path)
    judged, automation_checked, impressum_read = [], [], []

    def judge(firma, text, ki, system):
        judged.append((firma["name"], system))
        fits = firma["domain"] == "nordfalke-it.de"
        return {"passt": fits, "typ": "it" if fits else "keine",
                "grund": "test", "quelle": "test"}

    def automation(firms_, ki, vorwissen, text_lesen, gleichzeitig, log):
        automation_checked.extend(f["name"] for f in firms_)
        return {i: {"wettbewerber": False, "unsicher": False,
                    "belege": "test", "quelle": "test"}
                for i in range(len(firms_))}

    class FakeImpressum:
        def __init__(self, ki):
            pass

        def impressum_text(self, website):
            impressum_read.append(website)
            return "Impressum: Anna Muster, Geschäftsführerin"

        def entscheider_lesen(self, text, name, domain):
            return {"personen": [{"vorname": "Anna", "nachname": "Muster",
                                  "rolle": "Geschäftsführerin"}]}

    monkeypatch.setattr(tool, "fetch_text", lambda url, n: "IT-Betreuung")
    monkeypatch.setattr(tool, "firma_bewerten", judge)
    monkeypatch.setattr(tool, "urteile_je_firma", automation)
    monkeypatch.setattr(tool, "pool_laden", lambda *args: {})
    monkeypatch.setattr(tool, "ImpressumQuelle", FakeImpressum)
    monkeypatch.setattr(tool, "KI", FakeKI)
    monkeypatch.setattr(sys, "argv", [
        "zona32-lauf.py", "--lauf=zonaT-overture-test",
        f"--firmen={firmen_file(tmp_path, firms)}", "--plz=plz-test.txt",
        "--zielgruppe=it"])

    tool.main()

    it_prompt = zielgruppen.zielgruppe("it").system_prompt
    assert sorted(judged) == [("Alpha EDV", it_prompt),
                              ("Nordfalke IT GmbH", it_prompt)]
    assert sorted(automation_checked) == ["Alpha EDV", "Nordfalke IT GmbH"]
    assert impressum_read == ["https://www.nordfalke-it.de/"]
    done = json.loads((tmp_path / "laeufe" / "leadquellen"
                       / "zonaT-overture-test" / "firmen.json")
                      .read_text(encoding="utf-8"))
    gate = {f["name"]: f["campaign_ineligibility_reason"] for f in done}
    # Waiting for Dropcontact is the normal state after this run.
    assert gate == {"Nordfalke IT GmbH": "personal_decision_maker_email_missing",
                    "Alpha EDV": "profil_nicht_passend"}
    assert {f["quelle"] for f in done} == {"overture"}
