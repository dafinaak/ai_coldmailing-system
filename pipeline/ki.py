"""KI-Baustein: schickt System- und User-Prompt an ein Sprachmodell und
liefert den reinen Antworttext zurueck.

Zwei Anbieter werden unterstuetzt, ausgewaehlt an der Schluessel-Weiche in
__init__() - je nachdem, welche Umgebungsvariable gesetzt ist:

- OPENROUTER_API_KEY gesetzt -> OpenRouter (https://openrouter.ai), ein
  Zwischendienst, der viele Modelle (auch Claude) im OpenAI-Chat-Format
  anbietet. Wird per einfachem requests-POST angesprochen (kein SDK noetig),
  gleiches Muster wie pipeline/senders/instantly.py (Bearer-Header, eigene
  Session zum Testen injizierbar).
- sonst ANTHROPIC_API_KEY gesetzt -> direkter Anthropic-SDK-Pfad wie bisher.
- sonst OPENAI_API_KEY gesetzt -> OpenAI direkt (gleicher Chat-Format-Pfad
  wie OpenRouter, nur andere URL; ergaenzt 29.07.2026 als Ersatz fuer den
  ungueltig gewordenen OpenRouter-Zugang). Der Claude-Default wird hier
  auf "gpt-4o-mini" gemappt; ein gesetztes KI_MODELL gilt unveraendert.
- keiner gesetzt -> RuntimeError schon bei der Konstruktion, mit klarer
  deutscher Meldung (kein spaeter, unklarer Fehler erst beim ersten
  frage()-Aufruf).

Modell-Auswahl ueber KI_MODELL (wie bisher), Default "claude-sonnet-5". Auf
dem OpenRouter-Pfad brauchen Modell-Slugs einen Anbieter-Prefix (z.B.
"anthropic/claude-sonnet-5") - fehlt der Slash, wird "anthropic/"
automatisch vorangestellt, damit der bisherige Default weiterhin
funktioniert. Slug gegen die oeffentliche Modell-Liste (GET
https://openrouter.ai/api/v1/models, Stand 2026-07-17) geprueft:
"anthropic/claude-sonnet-5" existiert dort exakt so.

Claude path (26.11.2026, when the pipeline moved from OpenAI to Claude):
the Claude API answers in content blocks. Claude Haiku 5.5 and Sonnet 5.5
think by default, so the first block is often a "thinking" block - the
text is collected from every "text" block, never taken from position 0.
A cut-off answer (stop_reason "max_tokens"), a refusal and an answer
without text raise a clear RuntimeError instead of handing an empty or
partial string to the caller. API errors are re-raised as "Anthropic
antwortet mit <status>: ..." - the shape the chat path uses - so
pipeline/ki_fehler.py stops a run on an empty credit balance or a wrong
key exactly as it does for OpenAI.

Every KI counts its calls and tokens (thread-safe) on every path, so the
tools report what a run really cost, at the price of the model in use."""
import os
import threading

import requests
import anthropic

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_STANDARD_MODELL = "gpt-4o-mini"

# Thinking tokens count against max_tokens, so the 4000 of the chat path
# would cut Claude's answers off. 16000 is the SDK's recommended ceiling
# for requests that are not streamed.
ANTHROPIC_MAX_TOKENS = 16000
# The SDK retries 408/409/429/5xx and connection errors with backoff.
# Five tries ride out a short rate limit before a run has to stop.
ANTHROPIC_MAX_RETRIES = 5
# Seconds per request. The SDK default (10 minutes, and timeouts are
# retried) would park a worker thread for an hour on a hanging connection.
ANTHROPIC_TIMEOUT_SECONDS = 180.0
# Models that take Anthropic's server-side refusal fallback: when a safety
# classifier declines a request, the API re-runs it on a fallback model
# inside the same call ("default" picks the model by refusal category).
# Claude Haiku 5.5 has no such fallback.
SERVER_FALLBACK_MODELS = frozenset({
    "claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5",
    "claude-fable-5-1", "claude-fable-5-2"})
SERVER_FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Thinking depth on Claude (KI_EFFORT or the effort argument). Unset means
# the model's own default (Haiku 5.5: medium, Sonnet 5.5: high).
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")

# USD per 1 million tokens (input, output). Claude: the price page
# https://platform.claude.com/docs/en/about-claude/pricing, read
# 25.11.2026. gpt-4.1-mini: the price werkzeuge/zona32-lauf.py used until
# 26.11.2026. A model missing here has no price - the tools then report
# the cost as unknown instead of a wrong number.
PRICES_USD_PER_MILLION = {
    "claude-haiku-5-5": (0.10, 0.50),    # prompts up to 100,000 tokens
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "gpt-4.1-mini": (0.40, 1.60),
}


def model_prices(model: str) -> tuple[float, float] | None:
    """(input, output) in USD per 1 million tokens, or None if unknown."""
    return PRICES_USD_PER_MILLION.get((model or "").strip().lower())

# Welcher Modellname gehoert NICHT zu welchem Anbieter. OpenRouter bietet
# beide Familien an, darum steht er nicht in der Tabelle.
#
# KI_MODELL wird unveraendert durchgereicht. Stand 22.10.2026 stand dort
# "gpt-4.1-mini"; kommt daneben ein ANTHROPIC_API_KEY, gewinnt Anthropic
# die Weiche - und jede einzelne Anfrage scheitert mit "model not found".
# Bei 6.625 Firmen waeren das 6.625 Fehlschlaege, bemerkt erst, wenn die
# Nicht-Urteile schon in den Dateien stehen.
_FREMDE_NAMEN = {
    "anthropic": ("gpt-", "o1-", "o3-", "o4-"),
    "openai": ("claude",),
}


def _modell_pruefen(anbieter: str, model: str) -> None:
    """Haelt beim Bauen an, wenn der Name zu einem anderen Anbieter gehoert."""
    klein = (model or "").lower()
    for marke in _FREMDE_NAMEN.get(anbieter, ()):
        if marke in klein:
            raise RuntimeError(
                f"KI_MODELL={model!r} gehoert nicht zu {anbieter}. Der Name "
                f"wird unveraendert an den Anbieter geschickt, also wuerde "
                f"JEDE Anfrage mit \"model not found\" scheitern. "
                f"KI_MODELL in .env auf ein Modell von {anbieter} setzen - "
                f"oder den Eintrag loeschen, dann gilt der Standard.")


class KI:
    def __init__(self, model: str | None = None, session=None,
                 effort: str | None = None):
        modell_roh = model or os.environ.get("KI_MODELL", "claude-sonnet-5")
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY")

        if openrouter_key:
            self.anbieter = "openrouter"
            self.model = modell_roh if "/" in modell_roh else f"anthropic/{modell_roh}"
            self.session = session or requests.Session()
            self.headers = {"Authorization": f"Bearer {openrouter_key}",
                            "Content-Type": "application/json"}
        elif anthropic_key:
            self.anbieter = "anthropic"
            self.model = modell_roh
            self.client = anthropic.Anthropic(  # liest ANTHROPIC_API_KEY
                max_retries=ANTHROPIC_MAX_RETRIES,
                timeout=ANTHROPIC_TIMEOUT_SECONDS)
        elif os.environ.get("OPENAI_API_KEY"):
            self.anbieter = "openai"
            # Der projektweite Claude-Default existiert bei OpenAI nicht -
            # gemappt auf das dortige kleine Standard-Modell; ein bewusst
            # gesetztes KI_MODELL bleibt unangetastet.
            self.model = OPENAI_STANDARD_MODELL if not model and \
                not os.environ.get("KI_MODELL") else modell_roh
            self.session = session or requests.Session()
            self.headers = {"Authorization":
                            f"Bearer {os.environ['OPENAI_API_KEY']}",
                            "Content-Type": "application/json"}
        else:
            raise RuntimeError(
                "Kein KI-Schlüssel gefunden: weder OPENROUTER_API_KEY noch "
                "ANTHROPIC_API_KEY noch OPENAI_API_KEY ist gesetzt. Bitte "
                "in .env eintragen (siehe .env.example).")

        _modell_pruefen(self.anbieter, self.model)

        self.effort = (effort or os.environ.get("KI_EFFORT") or "").strip() \
            .lower() or None
        if self.effort and self.effort not in EFFORT_LEVELS:
            # A wrong value would make EVERY request fail with a 400 that
            # pipeline/ki_fehler.py does not treat as fatal.
            raise RuntimeError(
                f"KI_EFFORT={self.effort!r} is not a Claude effort level. "
                f"Use one of {', '.join(EFFORT_LEVELS)}, or remove it from "
                f".env to keep the model's default.")

        # What this KI has used so far - read by the tools for their cost
        # report. Several threads ask through the same KI, hence the lock.
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.fallback_answers = 0
        self._usage_lock = threading.Lock()

    def _count(self, input_tokens, output_tokens, fallback=False) -> None:
        with self._usage_lock:
            self.calls += 1
            self.input_tokens += int(input_tokens or 0)
            self.output_tokens += int(output_tokens or 0)
            if fallback:
                self.fallback_answers += 1

    def cost_usd(self) -> float | None:
        """What the counted tokens cost at this model's price, in USD.
        None if the price of the model is not known."""
        prices = model_prices(self.model)
        if prices is None:
            return None
        price_in, price_out = prices
        with self._usage_lock:
            return (self.input_tokens / 1e6 * price_in
                    + self.output_tokens / 1e6 * price_out)

    def frage(self, system: str, prompt: str) -> str:
        if self.anbieter in ("openrouter", "openai"):
            # 4000 statt 1500: bei Modellen mit eingebautem "Nachdenken"
            # zaehlt das interne Denken mit ins Budget - 1500 fuehrte zu
            # mitten im Satz abgeschnittenen Antworten (Fund 17.07.2026).
            payload = {
                "model": self.model,
                "max_tokens": 4000,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            }
            url, name = ((OPENROUTER_URL, "OpenRouter")
                         if self.anbieter == "openrouter"
                         else (OPENAI_URL, "OpenAI"))
            antwort = self.session.post(url, headers=self.headers,
                                        json=payload, timeout=60)
            if antwort.status_code >= 400:
                ausschnitt = (getattr(antwort, "text", "") or "")[:200]
                raise RuntimeError(
                    f"{name} antwortet mit {antwort.status_code}: {ausschnitt}")
            daten = antwort.json()
            nutzung = (daten.get("usage") if isinstance(daten, dict)
                       else None) or {}
            self._count(nutzung.get("prompt_tokens"),
                        nutzung.get("completion_tokens"))
            return daten["choices"][0]["message"]["content"]

        return self._ask_claude(system, prompt)

    def _ask_claude(self, system: str, prompt: str) -> str:
        params = {
            "model": self.model,
            "max_tokens": ANTHROPIC_MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        if self.effort:
            params["output_config"] = {"effort": self.effort}
        try:
            if self.model in SERVER_FALLBACK_MODELS:
                answer = self.client.beta.messages.create(
                    **params, betas=[SERVER_FALLBACK_BETA],
                    fallbacks="default")
            else:
                answer = self.client.messages.create(**params)
        except anthropic.APIStatusError as error:
            # Same shape as the chat path ("OpenAI antwortet mit 429: ...").
            # pipeline/ki_fehler.py reads it to tell an empty credit balance
            # or a wrong key (stop the run) from a single glitch.
            raise RuntimeError(
                f"Anthropic antwortet mit {error.status_code}: "
                f"{str(error.message)[:300]}") from error

        usage = answer.usage
        served_by_fallback = any(
            getattr(entry, "type", "") == "fallback_message"
            for entry in (getattr(usage, "iterations", None) or []))
        self._count(usage.input_tokens, usage.output_tokens,
                    served_by_fallback)

        if answer.stop_reason == "refusal":
            details = getattr(answer, "stop_details", None)
            category = getattr(details, "category", None) or "unknown"
            raise RuntimeError(
                f"Claude declined the request (refusal, category: "
                f"{category}).")
        if answer.stop_reason == "max_tokens":
            raise RuntimeError(
                f"Claude's answer was cut off at max_tokens="
                f"{ANTHROPIC_MAX_TOKENS} (thinking counts against it) - the "
                f"answer is incomplete.")
        # The first block is often the thinking; the answer is in the
        # "text" blocks, wherever they are.
        text = "".join(block.text for block in answer.content
                       if block.type == "text")
        if not text.strip():
            raise RuntimeError(
                f"Claude returned no text (stop_reason: "
                f"{answer.stop_reason}).")
        return text
