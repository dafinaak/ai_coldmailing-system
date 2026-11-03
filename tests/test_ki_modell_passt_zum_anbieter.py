"""Der Modellname muss zum Anbieter passen - gepruefen beim Bauen.

KI_MODELL wird unveraendert an den Anbieter durchgereicht. Stand
22.10.2026 steht dort "gpt-4.1-mini"; wird daneben ein
ANTHROPIC_API_KEY gesetzt, gewinnt Anthropic die Weiche - und jede
einzelne Anfrage scheitert mit "model not found". Bei 6.625 Firmen
heisst das 6.625 Fehlschlaege, und ohne diesen Riegel faellt es erst
auf, wenn die Urteile schon geschrieben sind.
"""
import pytest

from pipeline.ki import KI


def nur(monkeypatch, **env):
    for k in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
              "KI_MODELL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_anthropic_mit_openai_modell_bricht_sofort_ab(monkeypatch):
    nur(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test", KI_MODELL="gpt-4.1-mini")
    with pytest.raises(RuntimeError) as fehler:
        KI()
    text = str(fehler.value)
    assert "KI_MODELL" in text, "die Meldung muss sagen, was zu aendern ist"
    assert "gpt-4.1-mini" in text


def test_anthropic_mit_claude_modell_geht(monkeypatch):
    nur(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test",
        KI_MODELL="claude-haiku-5-5")
    assert KI().model == "claude-haiku-5-5"


def test_anthropic_ohne_ki_modell_geht(monkeypatch):
    """Ohne KI_MODELL gilt der Claude-Standard - der passt immer."""
    nur(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test")
    assert "claude" in KI().model


def test_openai_mit_claude_modell_bricht_ab(monkeypatch):
    """Die andere Richtung ist genauso falsch."""
    nur(monkeypatch, OPENAI_API_KEY="sk-test", KI_MODELL="claude-haiku-5-5")
    with pytest.raises(RuntimeError) as fehler:
        KI()
    assert "KI_MODELL" in str(fehler.value)


def test_openai_mit_gpt_modell_geht(monkeypatch):
    nur(monkeypatch, OPENAI_API_KEY="sk-test", KI_MODELL="gpt-4.1-mini")
    assert KI().model == "gpt-4.1-mini"


def test_openrouter_darf_beides(monkeypatch):
    """OpenRouter bietet beide an - da ist kein Name falsch."""
    nur(monkeypatch, OPENROUTER_API_KEY="or-test", KI_MODELL="openai/gpt-4.1-mini")
    assert KI().model == "openai/gpt-4.1-mini"


def test_ein_ausdruecklich_gesetztes_model_argument_schlaegt_ki_modell(monkeypatch):
    nur(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test", KI_MODELL="gpt-4.1-mini")
    assert KI(model="claude-sonnet-5-5").model == "claude-sonnet-5-5"
