"""The two tools that report AI cost, run on the Claude path.

Why: until 26.11.2026 both tools counted the cost by wrapping the HTTP
session of the OpenAI path (ZaehlendeSession), with the gpt-4.1-mini
prices written into the code. On the Claude path a KI has no such
session: werkzeuge/zona32-lauf.py stopped right at the start with an
AttributeError, and werkzeuge/beschreibungen-fuellen.py reported 0 $.
Both now read the counters of the KI itself (pipeline/ki.py).

The Impressum step of the zone tool also stops on an empty credit balance
now, as the profile and automation steps already did (22.10.2026). Before,
every remaining firm was saved as "gabim: ..." - and since a re-run skips
every domain already in 04-impressum.json, it was never read again. The
free Claude credit runs out on a fixed date, so this would happen.

The tools load .env when imported; the tests switch that off, so no real
key enters the test run. Nothing is sent anywhere, nothing costs money.
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

from tests.test_ki_claude import FakeClaude, claude_ki, message, text

PROJECT = Path(__file__).resolve().parent.parent

ANNA = {"personen": [{"vorname": "Anna", "nachname": "Muster",
                      "rolle": "Geschäftsführerin"}]}
CREDIT_GONE = RuntimeError(
    "Anthropic antwortet mit 400: Error code: 400 - {'type': 'error', "
    "'error': {'type': 'invalid_request_error', 'message': 'Your credit "
    "balance is too low to access the Anthropic API.'}}")
CUT_OFF = RuntimeError(
    "Claude's answer was cut off at max_tokens=16000 (thinking counts "
    "against it) - the answer is incomplete.")


def load_tool(monkeypatch, filename):
    """Import a tool from werkzeuge/ without letting it read the real .env."""
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    name = "tool_" + filename.removesuffix(".py").replace("-", "_")
    spec = importlib.util.spec_from_file_location(
        name, PROJECT / "werkzeuge" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeImpressum:
    """Stands in for ImpressumQuelle: every page is readable at once, and
    the names (or an error) come from a fixed table per domain."""

    def __init__(self, answers):
        self.answers = answers

    def impressum_text(self, website):
        return f"Impressum von {website}"

    def entscheider_lesen(self, text_, name, domain):
        answer = self.answers[domain]
        if isinstance(answer, Exception):
            raise answer
        return answer


def firms(*domains):
    return [{"domain": domain, "name": domain.split(".")[0].upper(),
             "website": f"https://{domain}"} for domain in domains]


# ------------------------------------------------------------ zone tool

def test_zone_tool_no_longer_needs_the_openai_session():
    """The line that crashed on the Claude path must not come back."""
    source = (PROJECT / "werkzeuge" / "zona32-lauf.py").read_text(
        encoding="utf-8")
    assert "ki.session" not in source
    assert "ZaehlendeSession" not in source


def test_zone_cost_report_on_the_claude_path(monkeypatch):
    zone = load_tool(monkeypatch, "zona32-lauf.py")
    fake = FakeClaude((200, message([text("ok")], usage={
        "input_tokens": 3000, "output_tokens": 500})))
    ki = claude_ki(monkeypatch, fake)
    ki.frage("s", "p")
    ki.frage("s", "p")

    report = zone.cost_report(ki, started_at=time.time() - 90)

    assert report["modell"] == "claude-haiku-5-5"
    assert (report["ki_aufrufe"], report["token_ein"], report["token_aus"]) \
        == (2, 6000, 1000)
    assert (report["preis_ein_pro_mio_usd"],
            report["preis_aus_pro_mio_usd"]) == (0.10, 0.50)
    assert report["kosten_usd"] == round(6000 / 1e6 * 0.10
                                         + 1000 / 1e6 * 0.50, 4)
    assert report["laufzeit_minuten"] == pytest.approx(1.5, abs=0.1)


def test_zone_cost_report_says_unknown_instead_of_a_wrong_number(monkeypatch):
    zone = load_tool(monkeypatch, "zona32-lauf.py")
    fake = FakeClaude((200, message([text("ok")], model="claude-opus-4-8")))
    ki = claude_ki(monkeypatch, fake, model="claude-opus-4-8")
    ki.frage("s", "p")

    report = zone.cost_report(ki, started_at=time.time())

    assert report["ki_aufrufe"] == 1
    assert report["kosten_usd"] is None
    assert report["preis_ein_pro_mio_usd"] is None


def test_impressum_step_stops_when_the_credit_is_gone(monkeypatch, tmp_path):
    zone = load_tool(monkeypatch, "zona32-lauf.py")
    monkeypatch.setattr(zone, "LAUF", tmp_path)
    monkeypatch.setattr(zone, "GLEICHZEITIG", 1)    # strictly a, b, c
    monkeypatch.setattr(zone, "ImpressumQuelle", lambda ki: FakeImpressum(
        {"a.de": ANNA, "b.de": CREDIT_GONE, "c.de": ANNA}))

    with pytest.raises(RuntimeError, match="credit balance"):
        zone.impressum_lesen(firms("a.de", "b.de", "c.de"), ki=None)

    saved = json.loads((tmp_path / "04-impressum.json").read_text(
        encoding="utf-8"))
    assert "a.de" in saved, "what was read before the stop stays saved"
    assert "b.de" not in saved, "the failed firm must be read again"
    assert "c.de" not in saved, "nothing after the stop may count as read"


def test_impressum_step_goes_on_after_a_single_glitch(monkeypatch, tmp_path):
    """One cut-off answer hits one firm; the others are still read."""
    zone = load_tool(monkeypatch, "zona32-lauf.py")
    monkeypatch.setattr(zone, "LAUF", tmp_path)
    monkeypatch.setattr(zone, "GLEICHZEITIG", 1)
    monkeypatch.setattr(zone, "ImpressumQuelle", lambda ki: FakeImpressum(
        {"a.de": ANNA, "b.de": CUT_OFF, "c.de": ANNA}))

    zone.impressum_lesen(firms("a.de", "b.de", "c.de"), ki=None)

    saved = json.loads((tmp_path / "04-impressum.json").read_text(
        encoding="utf-8"))
    assert set(saved) == {"a.de", "b.de", "c.de"}
    assert saved["b.de"]["grund"].startswith("gabim:")
    assert saved["c.de"]["personen"][0]["nachname"] == "Muster"


# ------------------------------------------------------ descriptions tool

def test_descriptions_tool_runs_and_counts_on_the_claude_path(
        monkeypatch, tmp_path, capsys):
    tool = load_tool(monkeypatch, "beschreibungen-fuellen.py")
    run = tmp_path / "laeufe" / "leadquellen" / "zona-test"
    run.mkdir(parents=True)
    (run / "firmen.json").write_text(json.dumps(
        [{"name": "Muster IT GmbH", "domain": "muster.de"}]), encoding="utf-8")
    (run / "01-webtext.json").write_text(json.dumps({
        "muster.de": "Wir betreuen die IT von Handwerksbetrieben in "
                     "Ostwestfalen: Netzwerk, Server, Arbeitsplaetze. " * 8}),
        encoding="utf-8")
    monkeypatch.setattr(tool, "PROJEKT", tmp_path)
    fake = FakeClaude((200, message(
        [text("Betreut die IT von Handwerksbetrieben in Ostwestfalen.")],
        usage={"input_tokens": 9000, "output_tokens": 600})))
    ki = claude_ki(monkeypatch, fake)
    monkeypatch.setattr(tool, "KI", lambda *args, **kwargs: ki)
    monkeypatch.setattr(sys, "argv",
                        ["beschreibungen-fuellen.py", "--lauf=zona-test"])

    tool.main()

    saved = json.loads((run / "firmen.json").read_text(encoding="utf-8"))
    assert saved[0]["beschreibung"] == \
        "Betreut die IT von Handwerksbetrieben in Ostwestfalen."
    output = capsys.readouterr().out
    # Haiku 5.5: 9000 in x 0.10 $ + 600 out x 0.50 $ per million = 0.0012 $
    assert "0.0012 USD" in output
    assert "claude-haiku-5-5" in output
