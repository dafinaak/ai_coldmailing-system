"""Ein Schluessel-Problem ist kein Urteil ueber eine Firma.

Am 21./22.10.2026 hatte OpenAI keine Credits mehr. Der Profil-Schritt
fing jeden Fehler ab und schrieb `passt: False` - 3.105 Firmen des
dritten Profils galten damit als geprueft und abgelehnt, obwohl das
Urteil nie stattfand. 42 von 43 Kleinstadt-Zonen kamen mit NULL
brauchbaren Firmen heraus, und nichts hat sich beschwert.
"""
import pytest

from pipeline.ki_fehler import ist_infrastruktur_fehler

# So kommen die Fehler wirklich an - RuntimeError aus pipeline/ki.py.
OHNE_CREDITS = RuntimeError(
    'OpenAI antwortet mit 429: {\n "error": {\n "message": '
    '"You have no credits left.", "type": "insufficient_quota"')
FALSCHER_SCHLUESSEL = RuntimeError(
    'OpenAI antwortet mit 401: {"error": {"message": "Incorrect API key'
    ' provided", "code": "invalid_api_key"}}')
MODELL_UNBEKANNT = RuntimeError(
    'Anthropic antwortet mit 404: {"error": {"message": "model: '
    'gpt-4.1-mini"}}')


@pytest.mark.parametrize("fehler", [OHNE_CREDITS, FALSCHER_SCHLUESSEL,
                                    MODELL_UNBEKANNT])
def test_schluessel_und_credit_probleme_sind_infrastruktur(fehler):
    ja, _ = ist_infrastruktur_fehler(fehler)
    assert ja


@pytest.mark.parametrize("fehler", [
    ValueError("Antwort ist kein JSON: '<html>502 Bad Gateway'"),
    KeyError("choices"),
    RuntimeError("OpenAI antwortet mit 500: internal server error"),
    RuntimeError("OpenAI antwortet mit 529: overloaded"),
])
def test_einzelne_pannen_sind_keine_infrastruktur(fehler):
    """Ein Aussetzer trifft eine Firma; der Lauf darf weitergehen."""
    ja, _ = ist_infrastruktur_fehler(fehler)
    assert not ja


def test_der_grund_nennt_das_problem():
    """Die Meldung muss sagen, WAS zu tun ist - nicht nur dass es brach."""
    _, grund = ist_infrastruktur_fehler(OHNE_CREDITS)
    assert "kredit" in grund.lower() or "credit" in grund.lower()


def test_rate_limit_zaehlt_als_infrastruktur():
    ja, _ = ist_infrastruktur_fehler(
        RuntimeError("OpenAI antwortet mit 429: rate_limit_exceeded"))
    assert ja


def test_kein_fehler_ist_keine_infrastruktur():
    assert ist_infrastruktur_fehler(None)[0] is False


# Zwei Wege erkennen dasselbe: der Statuscode und die Textmarke. Ohne die
# beiden Tests unten deckt jeder den anderen ab - eine Mutation an einem
# der beiden Wege blieb unbemerkt (gemessen 22.10.2026).

def test_nur_der_status_reicht():
    """429 ohne Textmarke - nur der Statuscode kann das fangen."""
    ja, grund = ist_infrastruktur_fehler(
        RuntimeError('OpenAI antwortet mit 429: {"error": {}}'))
    assert ja, "ein 429 ohne Textmarke muss den Lauf anhalten"
    assert grund


def test_nur_die_textmarke_reicht():
    """Kein "antwortet mit <code>" - nur die Textmarke kann das fangen."""
    ja, grund = ist_infrastruktur_fehler(
        RuntimeError("Your credit balance is too low to run this request"))
    assert ja, "eine Guthaben-Meldung ohne Statuscode muss anhalten"
    assert grund
