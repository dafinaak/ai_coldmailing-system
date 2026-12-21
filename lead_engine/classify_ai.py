"""Phase 5, V8: the AI (Claude Haiku 5.5) for what the first stage leaves.

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

The questions are the profile's, from the table (V5): version 1 is the old
chain's, word for word (lead_engine/profiles.py), and so is the way the
firm is put to the AI (pipeline/branchen_filter.firma_bewerten and
ist_wettbewerber): its name, its categories, its website, the hint about
software for a firm a directory lists as a software developer, and the
first 3,500 characters of its home page. Asked as phase 4 asks
(lead_engine/impressum_ai.py): one model, structured output, a budget per
run, the run stops on a refused key or request and after three questions in
a row without an answer.

The answers: the industry - passt true is "yes", false is "no" (the old
questions: "Im Zweifel passt = false"); the automation check - a firm that
sells automation itself does not fit "not_automation_provider", so
"keine_automation" is "yes", "automation" is "no", "unsicher" is "unsure".
An answer refused, cut off or unreadable is "unsure": the firm stays out of
the lists ("when it is not clear, no"). Every answer is kept with the
judgment, with its tokens and cost: what was paid for is never asked again.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Optional

from sqlalchemy import text

from lead_engine import impressum_ai, profiles

MODEL = impressum_ai.MODEL
EFFORT = "medium"
PRICES = impressum_ai.PRICES
MAX_TOKENS = 8000
FAILURES_TO_STOP = 3
CHARS_PER_TOKEN = 3
TOKENS_ADDED = 300           # the schema and the frame of the request
OUTPUT_TOKENS = 1500         # thinking and answer, per question, at most

INDUSTRY_SCHEMA = {
    "type": "object",
    "properties": {"passt": {"type": "boolean"}, "typ": {"type": "string"},
                   "grund": {"type": "string"}},
    "required": ["passt", "typ", "grund"], "additionalProperties": False}
AUTOMATION_SCHEMA = {
    "type": "object",
    "properties": {"einstufung": {"type": "string", "enum": [
        "automation", "keine_automation", "unsicher"]},
                   "belege": {"type": "string"}},
    "required": ["einstufung", "belege"], "additionalProperties": False}
NOT_READABLE = "KI-Antwort nicht lesbar"


class AiFailed(RuntimeError):
    """The API refused the key, the model or the request: the run stops."""


# --------------------------------------------------------------- prompts

def _categories(facts) -> str:
    return ", ".join(str(c) for c in facts["categories"]) or "keine"


def software_hint(profile, facts) -> str:
    """The old chain's hint (software_hinweis), when a directory lists the
    firm as a software developer: the page decides, not the directory."""
    words = profile.rules.get("software_category_words") or []
    listed = " ".join(str(c) for c in facts["categories"]).lower()
    if any(word in listed for word in words):
        return profile.rules.get("software_hint") or ""
    return ""


def industry_prompt(profile, facts) -> str:
    """As pipeline/branchen_filter.firma_bewerten puts a firm."""
    chars = profile.rules.get("text_chars", profiles.TEXT_CHARS)
    hint = software_hint(profile, facts)
    return (f"Firma: {facts['name']}\n"
            f"Kategorien (aus Verzeichnissen): {_categories(facts)}\n"
            f"Webseite: {facts['website'] or 'keine'}\n"
            + (f"{hint}\n" if hint else "")
            + f"\nText der Webseite (Auszug):\n{facts['text'][:chars]}")


def automation_prompt(profile, facts) -> str:
    """As pipeline/branchen_filter.ist_wettbewerber puts a firm."""
    chars = profile.rules.get("text_chars", profiles.TEXT_CHARS)
    return (f"Firma: {facts['name']}\nKategorien: {_categories(facts)}\n\n"
            f"Text der Webseite (Auszug):\n{facts['text'][:chars]}")


def estimate(question, prompt) -> float:
    """The most one question costs: its text, and OUTPUT_TOKENS."""
    tokens = (len(question) + len(prompt)) // CHARS_PER_TOKEN + TOKENS_ADDED
    return cost(tokens, OUTPUT_TOKENS)


# ------------------------------------------------------------------ asking

client = None                # swapped in the tests: a fake AI, nothing paid


def _the_client():
    global client
    if client is None:
        client = impressum_ai._client()
    return client


def ready() -> Optional[str]:
    """None when the AI can be asked here; else what is missing."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return ("the anthropic package is not installed; install it with: "
                ".venv/bin/python -m pip install -r requirements.txt")
    if client is not None:
        return None
    built = impressum_ai._client()
    if not (built.api_key or built.auth_token
            or getattr(built, "credentials", None)):
        return impressum_ai.NO_KEY
    return None


def cost(input_tokens, output_tokens) -> float:
    return (input_tokens * PRICES[0] + output_tokens * PRICES[1]) / 1e6


_FATAL = (400, 401, 403, 404, 413, 422)


def ask(question, prompt, schema) -> tuple[Optional[dict], dict]:
    """One question: (the answer or None; what to keep of it)."""
    import anthropic
    try:
        response = _the_client().messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=question,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": EFFORT, "format": {
                "type": "json_schema", "schema": schema}})
    except anthropic.APIStatusError as error:
        if error.status_code in _FATAL:
            hint = (f" - {impressum_ai.NO_KEY}"
                    if error.status_code == 401 else "")
            _state["fatal"] = (f"the AI refused the request "
                               f"({error.status_code} "
                               f"{type(error).__name__}): "
                               f"{error.message}"[:400] + hint)
            raise AiFailed(_state["fatal"]) from error
        _no_answer(error)
        raise
    except anthropic.APIConnectionError as error:
        _no_answer(error)
        raise
    _state["in_a_row"] = 0
    usage = response.usage
    spent = cost(usage.input_tokens, usage.output_tokens)
    _state["spent"] += spent
    keep = {"model": MODEL, "effort": EFFORT,
            "asked_at": datetime.now(timezone.utc).isoformat(),
            "stop_reason": response.stop_reason,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens, "cost_usd": spent}
    if response.stop_reason == "refusal":
        return None, {**keep, "answer": None, "refused": True}
    if response.stop_reason == "max_tokens":
        return None, {**keep, "answer": None, "cut_off": True}
    written = next((block.text for block in response.content
                    if getattr(block, "type", None) == "text"), "")
    try:
        answer = json.loads(written)
    except ValueError:
        return None, {**keep, "answer": None, "unreadable": True}
    if not isinstance(answer, dict):
        return None, {**keep, "answer": None, "unreadable": True}
    return answer, {**keep, "answer": answer}


def _no_answer(error):
    _state["in_a_row"] += 1
    if _state["in_a_row"] >= FAILURES_TO_STOP:
        _state["stopped"] = (f"the AI did not answer {_state['in_a_row']} "
                             f"times in a row ({type(error).__name__}); "
                             f"start the same command again later")


def industry(profile, facts) -> tuple[str, str, dict]:
    """(result, reason, evidence) of the profile's question."""
    prompt = industry_prompt(profile, facts)
    answer, keep = ask(profile.ai_question, prompt, INDUSTRY_SCHEMA)
    keep["software_hint"] = bool(software_hint(profile, facts))
    if answer is None or not isinstance(answer.get("passt"), bool):
        return "unsure", NOT_READABLE, keep
    reason = f"{answer.get('typ') or ''}: {answer.get('grund') or ''}"
    return ("yes" if answer["passt"] else "no"), reason.strip(": "), keep


def automation(profile, facts) -> tuple[str, str, dict]:
    """(result, reason, evidence) of the automation check."""
    answer, keep = ask(profile.ai_question, automation_prompt(profile, facts),
                       AUTOMATION_SCHEMA)
    if answer is None:
        return "unsure", NOT_READABLE, keep
    grade = str(answer.get("einstufung") or "").strip().lower()
    result = {"keine_automation": "yes", "automation": "no"}.get(grade,
                                                                 "unsure")
    return result, f"{grade}: {answer.get('belege') or ''}".strip(": "), keep


# ------------------------------------------------------------- the budget

_state = {"spent": 0.0, "budget": None, "fatal": None, "stopped": None,
          "in_a_row": 0}


def reset(budget) -> None:
    """Before a run: its budget in USD; nothing spent yet."""
    _state.update(spent=0.0, budget=budget, fatal=None, stopped=None,
                  in_a_row=0)


def counted_spent(connection, kind, run_id) -> float:
    """What a run spent at its earlier starts."""
    return float(connection.scalar(text(
        "SELECT coalesce(sum((result->>'cost_usd')::numeric), 0) "
        "FROM job_item WHERE job_kind = :kind AND job_key = :key "
        "AND status = 'done'"), {"kind": kind, "key": f"run-{run_id}"}))


def preparer(kind):
    """run_job's prepare for a run of this kind: what the run spent at its
    earlier starts counts against its budget."""
    def prepare(connection, job, run_id) -> None:
        _state["spent"] = counted_spent(connection, kind, run_id)
    return prepare


def spent() -> float:
    return _state["spent"]


def budget_spent() -> bool:
    return _state["budget"] is not None and _state["spent"] >= _state[
        "budget"]


def why_stopped() -> Optional[str]:
    if _state["fatal"]:
        return _state["fatal"]
    if _state["stopped"]:
        return _state["stopped"]
    if budget_spent():
        return (f"the budget of {_state['budget']} USD is spent "
                f"({_state['spent']:.4f} USD); a larger --budget-usd goes "
                f"on where it stopped")
    return None


def should_stop() -> bool:
    return why_stopped() is not None


def fatal() -> bool:
    return bool(_state["fatal"])
