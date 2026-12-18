"""One firm, one judgement: a firm judged in another folder of the zone
keeps that judgement (Part C2, plan of 10.12.2026).

Overture finds many firms that Maps or OSM found before. Judged again,
each would cost a page visit and AI calls, and could come out different
from the first time - then the zone would hold two judgements of one firm.
werkzeuge/zona32-lauf.py --judged-in=<folder>,<folder> takes the judgement
of a firm that one of these folders has judged already:

  - profile, automation, Impressum persons and the campaign reason, plus
    the re-judgement marks (profil_alt, profil_quelle);
  - no page is fetched for it, no AI is asked;
  - name, address, phone and source stay those of this folder;
  - "judgement_from" names the folder where the judgement was made;
  - when several folders have the firm, the last one named wins (the chain
    names them in folder-name order, the order master.db reads them in).

Every other firm goes through the usual filter - no new filter logic.
The AI, the pages and the Impressum are fakes: nothing costs money.
"""
import json
import sys

import pytest

from tests.test_overture_chain import FakeKI, run_tool

MAPS = "zonaT-hannover-2026-10-21"
OSM = "zonaT-overpass-2026-10-21"


def judged(name, domain, fits, **more):
    record = {
        "name": name, "website": f"https://{domain}/", "domain": domain,
        "address": "Altweg 1", "plz": "30159", "ort": "Hannover",
        "telefon": "0511 1", "quellen": ["maps"], "quelle": "maps",
        "profil_passt": fits, "profil_typ": "it" if fits else "keine",
        "profil_grund": f"judged in the old folder ({name})",
        "offers_automation_services": "no",
        "automation_check_reason": "no automation",
        "automation_checked_at": "2026-10-21T10:00:00",
        "automation_quelle": "ki",
        "entscheider": [{"name": "Anna Alt", "vorname": "Anna",
                         "nachname": "Alt", "rolle": "Inhaberin",
                         "telefon": "0511 9", "quelle": "impressum"}],
        "entscheider_primaer": {"name": "Anna Alt", "vorname": "Anna",
                                "nachname": "Alt"},
        "impressum_grund": "",
        "campaign_ineligibility_reason": (
            "personal_decision_maker_email_missing" if fits
            else "profil_nicht_passend"),
    }
    record.update(more)
    return record


def overture(name, domain):
    return {"name": name, "website": f"https://www.{domain}/",
            "domain": domain, "address": "Neuweg 2, 30159 Hannover",
            "plz": "30159", "ort": "Hannover", "telefon": "+49 511 2",
            "quellen": ["overture"], "quelle": "overture",
            "overture_id": f"ovt-{domain}"}


def folder(tmp_path, name, records):
    """A judged folder of the zone - written once the run has made
    laeufe/leadquellen (run_filter calls this after run_tool)."""
    FOLDERS.setdefault(id(tmp_path), []).append((name, records))


FOLDERS = {}


def _write_folders(tmp_path):
    for name, records in FOLDERS.pop(id(tmp_path), []):
        path = tmp_path / "laeufe" / "leadquellen" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "firmen.json").write_text(
            json.dumps(records, ensure_ascii=False), encoding="utf-8")


class Calls:
    def __init__(self):
        self.pages, self.judged, self.automation, self.impressum = [], [], [], []


def run_filter(monkeypatch, tmp_path, firms, *extra):
    tool = run_tool(monkeypatch, tmp_path)
    _write_folders(tmp_path)
    calls = Calls()

    def fetch(url, n):
        calls.pages.append(url)
        return "IT-Betreuung"

    def judge(firma, text, ki, system):
        calls.judged.append(firma["name"])
        return {"passt": True, "typ": "it", "grund": "new judgement",
                "quelle": "test"}

    def automation(firms_, ki, vorwissen, text_lesen, gleichzeitig, log):
        calls.automation.extend(f["name"] for f in firms_)
        return {i: {"wettbewerber": False, "unsicher": False,
                    "belege": "test", "quelle": "test"}
                for i in range(len(firms_))}

    class FakeImpressum:
        def __init__(self, ki):
            pass

        def impressum_text(self, website):
            calls.impressum.append(website)
            return "Impressum: Neu Mann, Geschäftsführer"

        def entscheider_lesen(self, text, name, domain):
            return {"personen": [{"vorname": "Neu", "nachname": "Mann",
                                  "rolle": "Geschäftsführer"}]}

    monkeypatch.setattr(tool, "fetch_text", fetch)
    monkeypatch.setattr(tool, "firma_bewerten", judge)
    monkeypatch.setattr(tool, "urteile_je_firma", automation)
    monkeypatch.setattr(tool, "pool_laden", lambda *args: {})
    monkeypatch.setattr(tool, "ImpressumQuelle", FakeImpressum)
    monkeypatch.setattr(tool, "KI", FakeKI)
    source = tmp_path / "overture-firmen.json"
    source.write_text(json.dumps(firms, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "zona32-lauf.py", "--lauf=zonaT-overture-test", f"--firmen={source}",
        "--plz=plz-test.txt", "--zielgruppe=it", *extra])
    tool.main()
    done = json.loads((tmp_path / "laeufe" / "leadquellen"
                       / "zonaT-overture-test" / "firmen.json")
                      .read_text(encoding="utf-8"))
    return calls, {f["domain"]: f for f in done}


def test_firm_judged_elsewhere_takes_that_judgement_without_ai(monkeypatch,
                                                               tmp_path):
    old = judged("Alt IT", "alt.example", True)
    folder(tmp_path, MAPS, [old])
    calls, done = run_filter(
        monkeypatch, tmp_path,
        [overture("Alt IT GmbH", "alt.example"),
         overture("Neu IT", "neu.example")],
        f"--judged-in={MAPS}")

    # only the new firm costs a page visit and AI calls
    assert calls.judged == ["Neu IT"]
    assert calls.automation == ["Neu IT"]
    assert calls.pages == ["https://www.neu.example/"]
    assert calls.impressum == ["https://www.neu.example/"]

    copy = done["alt.example"]
    for field in ("profil_passt", "profil_typ", "profil_grund",
                  "offers_automation_services", "automation_check_reason",
                  "automation_checked_at", "automation_quelle",
                  "entscheider", "entscheider_primaer", "impressum_grund",
                  "campaign_ineligibility_reason"):
        assert copy[field] == old[field], field
    assert copy["judgement_from"] == MAPS


def test_own_data_of_the_folder_stays(monkeypatch, tmp_path):
    folder(tmp_path, MAPS, [judged("Alt IT", "alt.example", True)])
    _, done = run_filter(monkeypatch, tmp_path,
                         [overture("Alt IT GmbH", "alt.example")],
                         f"--judged-in={MAPS}")
    copy = done["alt.example"]
    assert copy["name"] == "Alt IT GmbH"
    assert copy["address"] == "Neuweg 2, 30159 Hannover"
    assert copy["telefon"] == "+49 511 2"
    assert copy["quelle"] == "overture"
    assert copy["quellen"] == ["overture"]
    assert copy["overture_id"] == "ovt-alt.example"


def test_rejected_firm_stays_rejected_and_is_not_asked_again(monkeypatch,
                                                             tmp_path):
    folder(tmp_path, MAPS, [judged("Soft AG", "soft.example", False)])
    calls, done = run_filter(monkeypatch, tmp_path,
                             [overture("Soft AG", "soft.example")],
                             f"--judged-in={MAPS}")
    assert calls.judged == [] and calls.pages == []
    assert done["soft.example"]["profil_passt"] is False
    assert (done["soft.example"]["campaign_ineligibility_reason"]
            == "profil_nicht_passend")


def test_re_judgement_marks_travel_with_the_judgement(monkeypatch, tmp_path):
    """listen-nachpruefung.py keeps the old judgement in profil_alt: the
    copy must carry it, or the reason for the change is lost."""
    rejudged = judged("Alt IT", "alt.example", False,
                      profil_alt={"passt": True, "typ": "it"},
                      profil_quelle="nachpruefung-2026-11-03")
    folder(tmp_path, MAPS, [rejudged])
    _, done = run_filter(monkeypatch, tmp_path,
                         [overture("Alt IT", "alt.example")],
                         f"--judged-in={MAPS}")
    assert done["alt.example"]["profil_alt"] == {"passt": True, "typ": "it"}
    assert done["alt.example"]["profil_quelle"] == "nachpruefung-2026-11-03"


def test_last_folder_named_wins(monkeypatch, tmp_path):
    folder(tmp_path, MAPS, [judged("Zwei", "zwei.example", True)])
    folder(tmp_path, OSM, [judged("Zwei", "zwei.example", False)])
    _, done = run_filter(monkeypatch, tmp_path,
                         [overture("Zwei", "zwei.example")],
                         f"--judged-in={MAPS},{OSM}")
    assert done["zwei.example"]["profil_passt"] is False
    assert done["zwei.example"]["judgement_from"] == OSM


def test_copy_of_a_copy_names_the_folder_where_it_was_made(monkeypatch,
                                                           tmp_path):
    copied = judged("Alt IT", "alt.example", True, judgement_from=MAPS)
    folder(tmp_path, OSM, [copied])
    _, done = run_filter(monkeypatch, tmp_path,
                         [overture("Alt IT", "alt.example")],
                         f"--judged-in={OSM}")
    assert done["alt.example"]["judgement_from"] == MAPS


def test_unjudged_record_is_no_judgement(monkeypatch, tmp_path):
    """A folder whose filter never ran holds raw firms: no judgement to
    take, the firm goes through the filter."""
    raw = overture("Roh IT", "roh.example")
    folder(tmp_path, OSM, [raw])
    calls, done = run_filter(monkeypatch, tmp_path,
                             [overture("Roh IT", "roh.example")],
                             f"--judged-in={OSM}")
    assert calls.judged == ["Roh IT"]
    assert "judgement_from" not in done["roh.example"]


def test_firm_without_website_is_matched_by_name(monkeypatch, tmp_path):
    old = judged("Kleine EDV", "", True, website="")
    folder(tmp_path, MAPS, [old])
    firm = overture("kleine edv", "")
    firm["website"] = ""
    calls, done = run_filter(monkeypatch, tmp_path, [firm],
                             f"--judged-in={MAPS}")
    assert calls.judged == []
    assert done[""]["judgement_from"] == MAPS


def test_missing_folder_stops_before_anything_is_paid(monkeypatch, tmp_path):
    """A wrong name must not make the run judge everything again."""
    with pytest.raises(SystemExit, match="zonaT-gibtsnicht"):
        run_filter(monkeypatch, tmp_path, [overture("Neu IT", "neu.example")],
                   "--judged-in=zonaT-gibtsnicht-2026-10-21")


def test_without_judged_in_everything_goes_through_the_filter(monkeypatch,
                                                              tmp_path):
    folder(tmp_path, MAPS, [judged("Alt IT", "alt.example", True)])
    calls, done = run_filter(monkeypatch, tmp_path,
                             [overture("Alt IT", "alt.example")])
    assert calls.judged == ["Alt IT"]
    assert "judgement_from" not in done["alt.example"]


def test_resumed_run_reads_no_impressum_for_a_copied_firm(monkeypatch,
                                                          tmp_path):
    """A run that stopped half way left its own judgements on disk. When it
    goes on with --judged-in, a firm judged elsewhere keeps that judgement -
    and its Impressum is not read again for nothing."""
    folder(tmp_path, MAPS, [judged("Alt IT", "alt.example", True)])
    own = tmp_path / "laeufe" / "leadquellen" / "zonaT-overture-test"
    own_cache = {"02-profil.json": {"alt.example": {
                     "passt": True, "typ": "it", "grund": "own, earlier"}},
                 "03-automation.json": {"alt.example": {
                     "wettbewerber": False, "unsicher": False,
                     "belege": "own, earlier", "quelle": "test"}}}

    real_write = _write_folders

    def write_with_cache(path):
        real_write(path)
        own.mkdir(parents=True, exist_ok=True)
        for name, data in own_cache.items():
            (own / name).write_text(json.dumps(data), encoding="utf-8")

    monkeypatch.setitem(globals(), "_write_folders", write_with_cache)
    calls, done = run_filter(monkeypatch, tmp_path,
                             [overture("Alt IT", "alt.example")],
                             f"--judged-in={MAPS}")
    assert calls.impressum == []
    assert done["alt.example"]["judgement_from"] == MAPS
