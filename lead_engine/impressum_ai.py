"""Phase 4, step 6: the AI reads what the rules could not (21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V6, approved by Dafina on
21.12.2026:

- the AI (Claude Haiku 5.5) reads only a page the rules read without a sure
  head, or with more than one firm on it - not a page with almost no text,
  no Impressum or a template name: there it could only guess. Only the
  pages of firms we have are asked; a candidate waits for phase 5;
- it gets the old chain's instructions (SYSTEM_AUFTRAG of pipeline/sources/
  impressum.py: the role rule of 26.11.2026) and only the page's legal
  part. A legal part too long for one question is not cut short: the page
  is left for a person (too_long);
- what it answers goes through the rules' own checks (impressum_rules.
  check_head): the page must write the name and, next to it, the role; the
  name must be a person's, written out; the role a head's; and nobody the
  rules read as Prokurist, Aufsichtsrat or contact becomes a head;
- the cost is counted first (--dry-run); every run needs Dafina's word and
  a budget (--budget-usd): when the budget is spent the run stops, and what
  is left waits for the next start;
- the tests use a fake AI: nothing is paid there.

Every answer is a row of its own in source_record (source "impressum",
method "ai", source_id "<url>#<digest>#ai"), next to the rules' row of the
same page, which stays as it is. The answer is kept whole in the row: a page
asked once is never asked again. A later run checks the kept answer again,
with the rules of that day, for nothing.

The AI's heads are written into the firm's tables like the rules' (lead_
engine/impressum_store.py), when the checks leave at least one head and
nothing unsure about the persons is left: on a page with two firms the
heads are written, its fields and e-mails are not.

The key: ANTHROPIC_API_KEY from the environment, else from the project's
.env; without it the SDK looks for itself (ant auth login). It is never
shown.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, impressum_fetch, impressum_nlp
from lead_engine import impressum_rules, impressum_store, jobs, pages, roles

SOURCE = KIND = "impressum_ai"
METHOD = "ai"
MODEL = "claude-haiku-5-5"
EFFORT = "medium"
# USD per million tokens, input and output, for prompts up to 100,000
# tokens (pipeline/ki.py, read 25.11.2026); ours are far below.
PRICES = (0.10, 0.50)
MAX_TOKENS = 16000
TIMEOUT = 120                # seconds for one question
MAX_RETRIES = 5              # the SDK's own, for 429, 5xx and the network
LONGEST = 20000              # characters of the legal part at most
FAILURES_TO_STOP = 3         # questions in a row without an answer
# The estimate before a run: generous, so that the budget is not too small.
CHARS_PER_TOKEN = 3
TOKENS_ADDED = 500           # the schema and the frame of the request
OUTPUT_TOKENS = 1500         # the AI's thinking and its answer, per page
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# A page that the AI cannot help with: no text, no Impressum, a template.
NOT_FOR_AI = frozenset({impressum_rules.SHORT, impressum_rules.NOT_IMPRESSUM,
                        impressum_rules.PLACEHOLDER})
# What is unsure about the persons; when the AI's checked heads are there,
# it is decided.
PERSON_REASONS = frozenset({
    impressum_rules.NO_HEAD, impressum_rules.SEVERAL_OWNERS,
    impressum_rules.PARTNER_NO_FORM, impressum_rules.ROLE_BETWEEN_NAMES,
    impressum_rules.OTHER_ADDRESS, impressum_rules.NOT_A_PERSON})
NO_HEAD_EITHER = "the AI found no head the checks accept either"

# The old chain's answer, as JSON the API keeps to (structured outputs).
_TEXT_OR_NULL = {"anyOf": [{"type": "string"}, {"type": "null"}]}
SCHEMA = {
    "type": "object",
    "properties": {
        "personen": {"type": "array", "items": {
            "type": "object",
            "properties": {"vorname": {"type": "string"},
                           "nachname": {"type": "string"},
                           "rolle": _TEXT_OR_NULL,
                           "linkedin": _TEXT_OR_NULL},
            "required": ["vorname", "nachname", "rolle", "linkedin"],
            "additionalProperties": False}},
        "mail_domain": _TEXT_OR_NULL},
    "required": ["personen", "mail_domain"],
    "additionalProperties": False}


class AiRefused(RuntimeError):
    """An AI run that may not start, or that cannot ask."""


class AiFailed(RuntimeError):
    """A question the AI did not answer; the run stops."""


# ------------------------------------------------------------ the question

def instructions() -> str:
    """The old chain's instructions, the same text (AGENTS.md, 26.11.2026).
    Read from the old chain, not copied: a copy could part from it unseen.
    The Lead Engine's image has no pipeline/, so the AI runs where the old
    chain is (the Mac)."""
    try:
        from pipeline.sources.impressum import SYSTEM_AUFTRAG
    except ImportError as error:
        raise AiRefused(
            "the AI step needs the old chain's instructions (pipeline/"
            "sources/impressum.py): start it from the project folder, "
            f"not in the Lead Engine's image ({error})") from error
    return SYSTEM_AUFTRAG


def prompt(firm, domain, legal) -> str:
    """As the old chain asks (pipeline/sources/impressum.py), without its
    cut at 6,000 characters: a longer page is not sent at all."""
    return (f"Firma: {firm}\nWebseiten-Domain: {domain}\n\n"
            f"Impressums-Text:\n{legal}")


def api_key() -> Optional[str]:
    """ANTHROPIC_API_KEY from the environment, else from the project's
    .env; None: the SDK looks for itself (ant auth login). Never shown."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    if not ENV_FILE.exists():
        return None
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip() == "ANTHROPIC_API_KEY":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value or None
    return None


NO_KEY = ("no key for the AI: set ANTHROPIC_API_KEY in .env, or sign in "
          "with: ant auth login")


def _client():
    import anthropic
    key = api_key()
    if key:
        return anthropic.Anthropic(api_key=key, max_retries=MAX_RETRIES,
                                   timeout=TIMEOUT)
    return anthropic.Anthropic(max_retries=MAX_RETRIES, timeout=TIMEOUT)


# Swapped in the tests: a fake AI, nothing is paid there.
client = None


def _the_client():
    global client
    if client is None:
        client = _client()
    return client


def ready() -> Optional[str]:
    """None when the AI can be asked here; else what is missing."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return ("the anthropic package is not installed; install it with: "
                ".venv/bin/python -m pip install -r "
                "requirements-lead-engine.txt")
    try:
        instructions()
    except AiRefused as error:
        return str(error)
    if client is not None:       # given: the tests' fake AI
        return None
    built = _client()
    if not (built.api_key or built.auth_token
            or getattr(built, "credentials", None)):
        return NO_KEY
    return None


def cost(input_tokens, output_tokens) -> float:
    return (input_tokens * PRICES[0] + output_tokens * PRICES[1]) / 1e6


_FATAL = (400, 401, 403, 404, 413, 422)


def ask(firm, domain, legal) -> tuple[Optional[dict], dict]:
    """One question: (the answer, or None; what to keep of it). An answer
    refused, cut off or unreadable is None, and kept as such: it is not
    asked again. A key, a model or a request the API refuses stops the run
    (fatal); no answer three questions in a row stops it too."""
    import anthropic
    try:
        response = _the_client().messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=instructions(),
            messages=[{"role": "user", "content": prompt(firm, domain,
                                                         legal)}],
            output_config={"effort": EFFORT, "format": {
                "type": "json_schema", "schema": SCHEMA}})
    except anthropic.APIStatusError as error:
        if error.status_code in _FATAL:
            hint = f" - {NO_KEY}" if error.status_code == 401 else ""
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


# ------------------------------------------------------- the answer checked

def apply(reading, html, answer) -> tuple:
    """The AI's answer through the rules' checks: (the reading with the
    AI's heads, whether they may be written, numbers). reading: the rules'
    reading of the page."""
    numbers = Counter()
    lines = impressum_rules.legal_lines(html)
    rank = {group: number for number, group in enumerate(roles.GROUPS)}
    heads, left_out = {}, []
    for given in (answer or {}).get("personen") or []:
        if not isinstance(given, dict):
            continue
        role = given.get("rolle")
        person, left = impressum_rules.check_head(
            reading, lines, str(given.get("vorname") or ""),
            str(given.get("nachname") or ""),
            role if isinstance(role, str) else None)
        if person is None:
            left_out.append(left)
            numbers[f"ai_left_out: {left.reason}"] += 1
            continue
        known = heads.get(person.name_key)
        if known is None or rank[person.group] < rank[known.group]:
            heads[person.name_key] = person
    persons = sorted(heads.values(), key=lambda p: (rank[p.group], p.line))
    if persons:
        unsure = [reason for reason in reading.unsure
                  if reason not in PERSON_REASONS]
    else:
        unsure = [*reading.unsure, NO_HEAD_EITHER]
    numbers["ai_heads"] += len(persons)
    numbers["ai_with_head" if persons else "ai_found_no_head"] += 1
    checked = replace(
        reading, persons=persons,
        left_out=[*reading.left_out, *left_out],
        emails=impressum_rules.assign_mails(reading.emails, persons),
        unsure=unsure)
    may_write = bool(persons) and set(unsure) <= {
        impressum_rules.SEVERAL_FIRMS}
    return checked, may_write, numbers


# ---------------------------------------------------------------- the plan

_TARGETS = """
WITH newest AS (
    SELECT DISTINCT ON (domain) id, domain, url, content_digest
    FROM page WHERE domain = ANY(CAST(:domains AS text[]))
      AND kind IN ('impressum', 'kontakt')
    ORDER BY domain, kind = 'impressum' DESC, fetched_at DESC, id DESC)
SELECT n.id AS page_id, n.domain,
       r.raw->'reading'->>'rules_version' AS rules_version,
       r.raw->'reading'->>'nlp_version' AS nlp_version,
       r.raw->'reading'->'unsure' AS unsure,
       a.id IS NOT NULL AS asked,
       EXISTS (SELECT 1 FROM company c WHERE c.domain = n.domain
               AND c.merged_into IS NULL) AS linked
FROM newest n
LEFT JOIN source_record r ON r.source = 'impressum'
     AND r.source_id = n.url || '#' || n.content_digest
LEFT JOIN source_record a ON a.source = 'impressum'
     AND a.source_id = n.url || '#' || n.content_digest || '#ai'
ORDER BY n.domain
"""


def plan(connection, codes=None, scope="all") -> discovery.Job:
    """The AI run: the newest page of every target domain that the rules,
    in this version, read without a sure head. One page a step, so that a
    step that fails loses one answer at most. The numbers before (what goes
    to the AI, what it costs at most) are in the run's params."""
    domains = [domain for domain, _ in impressum_fetch.targets(connection,
                                                               codes)]
    nlp = impressum_nlp.version()
    numbers = Counter(targets=len(domains))
    chosen = []
    for row in connection.execute(text(_TARGETS), {"domains": domains}):
        numbers["with_page"] += 1
        if row.rules_version is None:
            numbers["not_read_yet"] += 1
        elif (row.rules_version != impressum_rules.RULES_VERSION
              or row.nlp_version != nlp):
            numbers["read_with_other_rules"] += 1
        elif not row.unsure:
            numbers["sure"] += 1
        elif NOT_FOR_AI & set(row.unsure):
            numbers["no_use_asking"] += 1
        elif not row.linked:
            numbers["not_a_company_yet"] += 1
        else:
            chosen.append(row)
    told = len(instructions_text())
    for row in chosen:
        if row.asked:
            numbers["answered_before"] += 1
            continue
        _, page = pages.load(connection, row.page_id)
        legal = impressum_rules.legal_text(page.html)
        if len(legal) > LONGEST:
            numbers["too_long"] += 1
            continue
        numbers["to_ask"] += 1
        numbers["estimated_input_tokens"] += TOKENS_ADDED + math.ceil(
            (told + len(prompt("", row.domain, legal)) + 120)
            / CHARS_PER_TOKEN)
    numbers["estimated_output_tokens"] = numbers["to_ask"] * OUTPUT_TOKENS
    params = {"scope": scope, **dict(numbers), "model": MODEL,
              "effort": EFFORT,
              "estimated_usd": round(cost(
                  numbers["estimated_input_tokens"],
                  numbers["estimated_output_tokens"]), 4),
              "rules_version": impressum_rules.RULES_VERSION,
              "nlp_version": nlp}
    steps = [(f"page-{row.page_id}", {"domain": row.domain,
                                      "page_id": row.page_id})
             for row in chosen]
    digest = hashlib.sha1(json.dumps(
        [nlp, MODEL, EFFORT, [(row.domain, row.page_id) for row in chosen]]
    ).encode()).hexdigest()[:12]
    key = f"{scope}-{impressum_rules.RULES_VERSION}-{digest}"
    return discovery.Job(SOURCE, key, steps, params)


def instructions_text() -> str:
    """The instructions' length counts in the estimate; without the old
    chain (the image) a text as long as the one of 26.11.2026."""
    try:
        return instructions()
    except AiRefused:
        return "x" * 2300


# ---------------------------------------------------------------- the step

def _kept(connection, page) -> Optional[dict]:
    """What the AI answered for this page before, kept in its row."""
    return connection.scalar(text(
        "SELECT raw FROM source_record WHERE source = :source "
        "AND source_id = :source_id"), {
            "source": impressum_store.SOURCE,
            "source_id": impressum_store.source_id(page, METHOD)})


_FIRM = """
SELECT legal_name FROM company
WHERE domain = :domain AND merged_into IS NULL
ORDER BY firma_uid LIMIT 1
"""

_KEPT = ("model", "effort", "asked_at", "stop_reason", "input_tokens",
         "output_tokens", "cost_usd", "answer", "refused", "cut_off",
         "unreadable")


@jobs.handler(KIND)
def ai_step(session, item) -> dict:
    """One page: asked, or its kept answer taken again; checked with the
    rules; written as the AI's row and, for the firm, its heads."""
    connection = session.connection()
    numbers = Counter(pages=1)
    domain = item.payload["domain"]
    newest = pages.newest(connection, domain)
    if newest is None or newest[0] != item.payload["page_id"]:
        # A newer page came since the plan: the next read run reads it.
        numbers["newer_page_since"] += 1
        return dict(numbers)
    page_id, page = newest
    reading = impressum_nlp.read(page.html, domain=domain)
    if reading.sure or NOT_FOR_AI & set(reading.unsure):
        numbers["no_longer_for_ai"] += 1
        return dict(numbers)
    kept = _kept(connection, page)
    if kept is not None:
        numbers["answered_before"] += 1
        extra = {key: kept[key] for key in _KEPT if key in kept}
        answer = kept.get("answer")
    else:
        legal = impressum_rules.legal_text(page.html)
        if len(legal) > LONGEST:
            numbers["too_long"] += 1
            return dict(numbers)
        firm = (connection.scalar(text(_FIRM), {"domain": domain})
                or (reading.legal_name.value if reading.legal_name
                    else domain))
        answer, extra = ask(firm, domain, legal)
        numbers["asked"] += 1
        numbers["input_tokens"] += extra["input_tokens"]
        numbers["output_tokens"] += extra["output_tokens"]
        numbers["cost_usd"] += extra["cost_usd"]
        for flag in ("refused", "cut_off", "unreadable"):
            numbers[flag] += bool(extra.get(flag))
    checked, may_write, found = apply(reading, page.html, answer)
    numbers.update(found)
    written = impressum_store.write(
        connection, page_id, page, checked, item.payload["run_id"],
        method=METHOD, extra=extra, persons_sure=may_write)
    for key in ("records_inserted", "records_updated", "records_unchanged",
                "linked", "not_linked", "persons_added", "persons_followed",
                "old_persons_seen_again", "persons_flagged_left",
                "heads_waiting", "emails_added_personal",
                "emails_added_generic", "emails_known",
                "emails_unassigned"):
        if written.get(key):
            numbers[key] += written[key]
    for key, value in written.items():
        if key.startswith("field_"):
            numbers[key] += value
    return dict(numbers)


# ------------------------------------------------------------- the budget

_state = {"spent": 0.0, "budget": None, "fatal": None, "stopped": None,
          "in_a_row": 0}


def reset(budget) -> None:
    """Before a run: its budget in USD; nothing spent yet."""
    _state.update(spent=0.0, budget=budget, fatal=None, stopped=None,
                  in_a_row=0)


def prepare(connection, job, run_id) -> None:
    """What the run spent at its earlier starts counts against the budget."""
    _state["spent"] = float(connection.scalar(text(
        "SELECT coalesce(sum((result->>'cost_usd')::numeric), 0) "
        "FROM job_item WHERE job_kind = :kind AND job_key = :key "
        "AND status = 'done'"), {"kind": KIND, "key": f"run-{run_id}"}))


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
    """The API refused the key, the model or the request: nothing more is
    asked until that is mended."""
    return bool(_state["fatal"])


def guard(connection) -> dict:
    """What an AI run must leave as it is: as a read run, with its own rows
    the AI's (lead_engine/impressum_store.py)."""
    return impressum_store.guard(connection, method=METHOD, run_source=SOURCE)
