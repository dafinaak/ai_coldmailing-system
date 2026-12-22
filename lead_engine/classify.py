"""Phase 5, V7 and V8: which firm is judged for which profile, and how.

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

Who is judged for what: an active firm, with the firms merged into it
(lead_engine/merge.py), for every industry profile one of its sources
brings it to - the profiles of its OSM and Overture places (raw
"profiles"), and the profile of the old chain's collection folder its rows
came from (history_import.profile_of_folder). The categories decide only
for which profiles a firm is judged, not the judgment (AGENTS.md,
03.09.2026). A pair of firm and profile is judged once per version of the
profile: a pair with a judgment - of the old chain (history), of the rules,
of the first stage or of the AI - is never judged again; a new version is
Dafina's word. The automation check follows a "yes", as in the old chain.

How (one firm a step):

1. The hard rules of the old chain (pipeline/branchen_filter.
   harter_ausschluss): a branch word in a name, a word of another trade in
   a name or a category - "no", free. They need no page. They are checked
   on every name of the firm: its trading name, the names its sources give,
   its legal name.
2. Everything else needs the text of the firm's home page (V6, kind
   "home"), at least MIN_TEXT characters; without it the pair waits for the
   page (lead_engine/home_pages.py).
3. The first stage (V7): when the profile has a measured threshold, the
   page is compared with the profile's description (sentence-transformers);
   below the threshold the answer is "no", free. Above it, or without a
   threshold, the AI decides. The first stage never says "yes".
4. The AI (V8, lead_engine/classify_ai.py) for the rest.

Every judgment keeps what it rests on (profile_result.evidence): the rule
and the word, or the score and the threshold, or the AI's whole answer with
its tokens and cost, and the page that was read.

measure() proposes the threshold from the old chain's judgments (free, on
the machine); compare_plan() puts a sample of firms the old chain judged to
the AI again, to see whether the new way judges as the old one (V9; the
answers stay in the run's steps, not in profile_result).
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import html as html_lib
import json
import math
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import classify_ai, discovery, jobs, merge, pages, profiles
from lead_engine.models import Base

SOURCE = KIND = "classify"
COMPARE = "classify_compare"
TEXT_KEPT = 5000             # characters of a page, as pipeline/website keeps
MIN_TEXT = 200               # less: the page says too little, the pair waits
CHUNK_WORDS = 80             # the model reads about 128 tokens at a time
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MOST_YES_BELOW = 0.01        # at most 1 % of the old "yes" below the threshold
FEWEST_YES = 100             # fewer old "yes": no threshold is proposed
SAMPLE = 200                 # pairs of the comparison (V9)
_OSM_KEYS = ("office", "shop", "craft", "amenity", "healthcare")
_HISTORY = "history"


class ClassifyRefused(RuntimeError):
    """A judging run that may not start; nothing was written."""


# -------------------------------------------------------------- the page

def visible_text(page_html) -> str:
    """The text a person sees, as pipeline/website._sichtbarer_text takes
    it (scripts and styles out, tags out, spaces made one), with the HTML
    entities written out; the first TEXT_KEPT characters."""
    cleaned = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>", " ",
                     page_html or "")
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", html_lib.unescape(cleaned)).strip()[:TEXT_KEPT]


# ------------------------------------------------------------ the firms

_FIRMS = merge.CHAIN + """
SELECT ch.primary_uid, c.firma_uid, c.legal_name, c.trading_name, c.domain,
       c.website, c.postcode
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE CAST(:uids AS text[]) IS NULL
   OR ch.primary_uid = ANY(CAST(:uids AS text[]))
ORDER BY ch.primary_uid, c.firma_uid <> ch.primary_uid, c.firma_uid
"""

_SOURCES = merge.CHAIN + """
SELECT ch.primary_uid, s.source, s.postcode,
       s.raw->'profiles' AS profiles, s.raw->>'herkunft' AS herkunft,
       s.raw->>'name' AS name, s.raw->'tags' AS tags,
       s.raw->'taxonomy' AS taxonomy,
       s.raw->'felder'->'categories' AS categories,
       s.raw->'felder'->>'name' AS felder_name
FROM source_record s JOIN chain ch ON ch.firma_uid = s.firma_uid
WHERE s.source <> 'impressum'
  AND (CAST(:uids AS text[]) IS NULL
       OR ch.primary_uid = ANY(CAST(:uids AS text[])))
ORDER BY ch.primary_uid, s.source, s.source_id
"""

_RESULTS = merge.CHAIN + """
SELECT ch.primary_uid, r.profile, r.profile_version, r.result, r.method
FROM profile_result r JOIN chain ch ON ch.firma_uid = r.firma_uid
WHERE CAST(:uids AS text[]) IS NULL
   OR ch.primary_uid = ANY(CAST(:uids AS text[]))
"""

_IN_ZONE = merge.CHAIN + """
SELECT ch.primary_uid FROM chain ch
JOIN company c ON c.firma_uid = ch.firma_uid
WHERE c.postcode = ANY(CAST(:codes AS text[]))
UNION
SELECT ch.primary_uid FROM chain ch
JOIN source_record s ON s.firma_uid = ch.firma_uid
WHERE s.postcode = ANY(CAST(:codes AS text[]))
"""


def _add(found, value):
    value = " ".join(str(value or "").split())
    if value and value not in found:
        found.append(value)


def _categories_of(row) -> list:
    found = []
    tags = row.tags if isinstance(row.tags, dict) else {}
    for key in _OSM_KEYS:
        if tags.get(key):
            _add(found, f"{key}={tags[key]}")
    taxonomy = row.taxonomy if isinstance(row.taxonomy, dict) else {}
    for category in [taxonomy.get("primary"),
                     *(taxonomy.get("alternates") or [])]:
        if category:
            _add(found, str(category).replace("_", " "))
    listed = row.categories
    for category in (listed if isinstance(listed, list) else [listed]):
        _add(found, category)
    return found


def _profiles_of(row) -> set:
    from lead_engine import history_import
    found = set()
    if isinstance(row.profiles, dict):
        found |= set(row.profiles)
    if row.herkunft:
        found.add(history_import.profile_of_folder(row.herkunft))
    return found & set(profiles.INDUSTRY)


def facts_of(connection, uids=None, with_text=True) -> dict:
    """{primary uid: what a judgment needs to know of the firm and of the
    firms merged into it}. uids: the active firms; None: all of them."""
    listed = sorted(uids) if uids is not None else None
    found = {}
    for row in connection.execute(text(_FIRMS), {"uids": listed}):
        group = found.setdefault(row.primary_uid, {
            "firma_uid": row.primary_uid, "members": [], "trading": [],
            "legal": [], "source_names": [], "categories": [],
            "domains": [], "websites": [], "profiles": set(),
            "postcodes": set()})
        group["members"].append(row.firma_uid)
        _add(group["trading"], row.trading_name)
        _add(group["legal"], row.legal_name)
        _add(group["domains"], row.domain)
        _add(group["websites"], row.website)
        if row.postcode:
            group["postcodes"].add(row.postcode)
    for row in connection.execute(text(_SOURCES), {"uids": listed}):
        group = found.get(row.primary_uid)
        if group is None:
            continue
        _add(group["source_names"], row.name or row.felder_name)
        for category in _categories_of(row):
            _add(group["categories"], category)
        group["profiles"] |= _profiles_of(row)
        if row.postcode:
            group["postcodes"].add(row.postcode)
    homes = set() if with_text else _with_home(connection, found)
    for group in found.values():
        names = []
        for name in (group["trading"][:1] + group["source_names"]
                     + group["trading"][1:] + group["legal"]):
            _add(names, name)
        group["names"] = names
        group["name"] = names[0] if names else (group["domains"] or
                                                [group["firma_uid"]])[0]
        group["website"] = (group["websites"][0] if group["websites"] else
                            f"https://{group['domains'][0]}/"
                            if group["domains"] else None)
        group["home"], group["text"] = None, ""
        if with_text:
            _read_home(connection, group)
        elif any(domain in homes for domain in group["domains"]):
            group["home"] = {"stored": True}
    return found


def _with_home(connection, found) -> set:
    domains = sorted({domain for group in found.values()
                      for domain in group["domains"]})
    return set(connection.scalars(text(
        "SELECT DISTINCT domain FROM page WHERE kind = 'home' "
        "AND domain = ANY(CAST(:domains AS text[]))"), {"domains": domains}))


def _read_home(connection, group):
    """The newest home page of the firm's domains, the firm's own first."""
    for domain in group["domains"]:
        newest = pages.newest_home(connection, domain)
        if newest is None:
            continue
        page_id, page = newest
        group["home"] = {"page_id": page_id, "url": page.url,
                         "origin": page.origin,
                         "fetched_at": page.fetched_at.isoformat()}
        group["text"] = visible_text(page.html)
        return


def results_of(connection, uids=None) -> dict:
    """{primary uid: {(profile, version): {(result, method), ...}}}."""
    listed = sorted(uids) if uids is not None else None
    found = defaultdict(lambda: defaultdict(set))
    for row in connection.execute(text(_RESULTS), {"uids": listed}):
        found[row.primary_uid][(row.profile, row.profile_version)].add(
            (row.result, row.method))
    return found


def in_zone(connection, codes) -> set:
    return set(connection.scalars(text(_IN_ZONE), {"codes": sorted(codes)}))


def pending(group, results, current, keys=None) -> dict:
    """What is left to judge of one firm: the industry profiles without a
    judgment in their current version, and whether the automation check is
    due (a "yes" in the current version, and no automation judgment)."""
    wanted = [key for key in sorted(group["profiles"])
              if key in current and (keys is None or key in keys)]
    industry = [key for key in wanted
                if (key, current[key].version) not in results]
    yes = any(result == "yes"
              for key in profiles.INDUSTRY if key in current
              for result, _ in results.get((key, current[key].version), ()))
    automation = current.get(profiles.AUTOMATION)
    due = bool(yes and automation is not None and (
        profiles.AUTOMATION, automation.version) not in results)
    only_history = all(
        method == _HISTORY
        for pair in [*((key, current[key].version) for key in wanted),
                     *([(profiles.AUTOMATION, automation.version)]
                       if yes and automation is not None else [])]
        for _, method in results.get(pair, {(None, None)}))
    return {"industry": industry, "automation": due,
            "only_history": only_history}


# ------------------------------------------------------- the first stage

def hard_no(profile, group) -> Optional[dict]:
    """The old chain's hard rules on every name of the firm: what makes it
    "no" without a page, or None."""
    rules = profile.rules
    branch = rules.get("branch_words") or []
    foreign = rules.get("foreign_words") or []
    branch_rule = (re.compile(r"\b(" + "|".join(branch) + r")\b", re.I)
                   if branch else None)
    categories = [str(c) for c in group["categories"]]
    for name in group["names"] or [""]:
        found = branch_rule.search(name) if branch_rule else None
        if found:
            return {"typ": "niederlassung", "rule": "branch_words",
                    "word": found.group(1).lower(), "name": name}
        words = " ".join([name, *categories]).lower()
        hit = next((word for word in foreign if word in words), None)
        if hit:
            return {"typ": "branchenfremd", "rule": "foreign_words",
                    "word": hit, "name": name}
    return None


def chunks(page_text) -> list[str]:
    words = page_text.split()
    return [" ".join(words[start:start + CHUNK_WORDS])
            for start in range(0, len(words), CHUNK_WORDS)] or [""]


_models = {}


def _encode(model_name, texts):
    """The sentence vectors (length 1) of these texts."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise ClassifyRefused(
            "the first stage needs sentence-transformers: install "
            "requirements-lead-engine-ml.txt") from error
    if model_name not in _models:
        _models[model_name] = SentenceTransformer(model_name)
    return _models[model_name].encode(list(texts), normalize_embeddings=True)


encode = _encode             # swapped in the tests: no model is loaded there


def similarity(model_name, description, page_text) -> float:
    """How close the page comes to the profile: the closest of its parts."""
    vectors = encode(model_name, [description, *chunks(page_text)])
    first = vectors[0]
    return max(float(sum(a * b for a, b in zip(first, vector)))
               for vector in vectors[1:])


# ------------------------------------------------------------- the step

_WRITE = """
INSERT INTO profile_result (firma_uid, profile, profile_version, result,
                            method, reason, evidence)
VALUES (:uid, :profile, :version, :result, :method, :reason,
        CAST(:evidence AS jsonb))
ON CONFLICT (firma_uid, profile, profile_version) DO NOTHING
RETURNING id
"""


def _write(connection, group, profile, result, method, reason, evidence,
           numbers):
    written = connection.execute(text(_WRITE), {
        "uid": group["firma_uid"], "profile": profile.key,
        "version": profile.version, "result": result, "method": method,
        "reason": reason, "evidence": json.dumps(
            {"stage": method, "home": group["home"], **evidence},
            ensure_ascii=False, default=str)}).first()
    numbers["written" if written else "judged_meanwhile"] += 1
    numbers[f"{profile.key}: {result} by {method}"] += 1


def _asked(numbers, evidence):
    numbers["asked"] += 1
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        numbers[key] += evidence.get(key) or 0
    for flag in ("refused", "cut_off", "unreadable"):
        numbers[flag] += bool(evidence.get(flag))


# What a firm waits for when a run may not ask the AI (phase 9, V2): the
# monthly refresh judges with the free stages only; the AI asks with
# Dafina's word and a budget, every time.
WAITING_FOR_THE_AI = "waiting: for the AI (Dafina's word)"


def judge_industry(connection, profile, group, numbers,
                   free_only=False) -> None:
    hard = hard_no(profile, group)
    if hard:
        _write(connection, group, profile, "no", "rules",
               f"Harte Regel: {hard['typ']}", hard, numbers)
        return
    if group["home"] is None:
        numbers["waiting: no home page"] += 1
        return
    if len(group["text"]) < MIN_TEXT:
        numbers["waiting: little text on the home page"] += 1
        return
    score = None
    if profile.embedding_threshold is not None:
        score = similarity(profile.embedding_model, profile.description,
                           group["text"])
        if score < profile.embedding_threshold:
            _write(connection, group, profile, "no", "embedding",
                   f"score {score:.3f} below {profile.embedding_threshold}",
                   {"score": score, "threshold": profile.embedding_threshold,
                    "model": profile.embedding_model}, numbers)
            return
    if free_only:
        numbers[WAITING_FOR_THE_AI] += 1
        return
    result, reason, evidence = classify_ai.industry(profile, group)
    _asked(numbers, evidence)
    _write(connection, group, profile, result, "ai", reason,
           {**evidence, "score": score}, numbers)


def judge_automation(connection, profile, group, numbers,
                     free_only=False) -> None:
    """The old chain's second check, after a "yes": with no text, the firm
    stays unjudged (the old chain: "unsicher" without asking)."""
    if group["home"] is None or len(group["text"]) < MIN_TEXT:
        numbers["waiting: automation check without a page"] += 1
        return
    if free_only:
        numbers[WAITING_FOR_THE_AI] += 1
        return
    result, reason, evidence = classify_ai.automation(profile, group)
    _asked(numbers, evidence)
    _write(connection, group, profile, result, "ai", reason, evidence,
           numbers)


@jobs.handler(KIND)
def classify_step(session, item) -> dict:
    """Judge one firm for what is left: the industry profiles, then the
    automation check when one of them said "yes"."""
    connection = session.connection()
    uid = item.payload["firma_uid"]
    keys = item.payload.get("profiles")
    free_only = bool(item.payload.get("free_only"))
    numbers = Counter(firms=1)
    group = facts_of(connection, [uid]).get(uid)
    if group is None:
        numbers["merged_since"] += 1
        return dict(numbers)
    current = profiles.current(connection)
    todo = pending(group, results_of(connection, [uid])[uid], current, keys)
    for key in todo["industry"]:
        judge_industry(connection, current[key], group, numbers, free_only)
    todo = pending(group, results_of(connection, [uid])[uid], current, keys)
    if todo["automation"]:
        judge_automation(connection, current[profiles.AUTOMATION], group,
                         numbers, free_only)
    if not numbers.get("written") and not any(
            key.startswith("waiting") for key in numbers):
        numbers["judged_before"] += 1
    return dict(numbers)


# ------------------------------------------------------------------ plan

def _current_or_refuse(connection) -> dict:
    current = profiles.current(connection)
    if set(current) != set(profiles.KEYS):
        raise ClassifyRefused(
            "the profiles are not in the database yet: write them first "
            "with werkzeuge/lead-engine-companies.py profiles")
    return current


def plan(connection, codes=None, keys=None, scope="all",
         free_only=False) -> discovery.Job:
    """The judging run: one step for every firm whose judgments are not all
    the old chain's - so that the same run goes on where it stopped; each
    step judges what is left of its firm. The numbers before (what the hard
    rules decide, what waits for a page, what the AI is asked at most and
    costs at most) are in the run's params.

    free_only (phase 9, V2: the monthly refresh): the hard rules and the
    first stage only; what they leave waits for the AI, which asks only
    with Dafina's word. A run of its own: its key says so."""
    current = _current_or_refuse(connection)
    uids = in_zone(connection, codes) if codes is not None else None
    groups = facts_of(connection, uids, with_text=False)
    results = results_of(connection, uids)
    numbers = Counter(firms=len(groups))
    chosen = []
    question = {key: len(current[key].ai_question) for key in current}
    frame = len(classify_ai.industry_prompt(current["it"], {
        "name": "", "categories": [], "website": "", "text": ""}))
    chars = profiles.TEXT_CHARS
    for uid in sorted(groups):
        group = groups[uid]
        todo = pending(group, results.get(uid, {}), current, keys)
        if todo["only_history"]:
            numbers["judged_by_the_old_chain"] += 1
            continue
        chosen.append(uid)
        if not group["profiles"]:
            numbers["no_profile_of_its_sources"] += 1
        ask_automation = todo["automation"]
        for key in todo["industry"]:
            numbers["pairs_left"] += 1
            if hard_no(current[key], group):
                numbers["no_by_the_hard_rules"] += 1
            elif group["home"] is None:
                numbers["waiting_for_a_home_page"] += 1
            else:
                numbers["to_ask_at_most"] += 1
                numbers["estimated_input_tokens"] += (
                    classify_ai.TOKENS_ADDED + math.ceil(
                        (question[key] + frame + 200 + chars)
                        / classify_ai.CHARS_PER_TOKEN))
                ask_automation = ask_automation or (
                    profiles.AUTOMATION, current[profiles.AUTOMATION]
                    .version) not in results.get(uid, {})
        if ask_automation and group["home"] is not None:
            numbers["automation_checks_at_most"] += 1
            numbers["to_ask_at_most"] += 1
            numbers["estimated_input_tokens"] += (
                classify_ai.TOKENS_ADDED + math.ceil(
                    (question[profiles.AUTOMATION] + 100 + chars)
                    / classify_ai.CHARS_PER_TOKEN))
    numbers["estimated_output_tokens"] = (numbers["to_ask_at_most"]
                                          * classify_ai.OUTPUT_TOKENS)
    thresholds = {key: [profile.version, profile.embedding_model,
                        profile.embedding_threshold]
                  for key, profile in sorted(current.items())}
    params = {"scope": scope, "profiles": keys, **dict(numbers),
              "free_only": free_only,
              "model": classify_ai.MODEL, "effort": classify_ai.EFFORT,
              "estimated_usd_at_most": round(classify_ai.cost(
                  numbers["estimated_input_tokens"],
                  numbers["estimated_output_tokens"]), 4),
              "versions_and_thresholds": thresholds}
    digest = hashlib.sha1(json.dumps(
        [thresholds, keys, classify_ai.MODEL, classify_ai.EFFORT, chosen]
    ).encode()).hexdigest()[:12]
    payload = {"free_only": True} if free_only else {}
    steps = [(uid, {"firma_uid": uid, "profiles": keys, **payload})
             for uid in chosen]
    free = "free-" if free_only else ""
    return discovery.Job(SOURCE, f"{scope}-{free}{digest}", steps, params)


# ------------------------------------------------------------- the guard

_state = {"since": None}


def reset() -> None:
    _state["since"] = None


def guard(connection) -> dict:
    """What a judging run must leave as it is: every judgment there was
    (a judgment is only ever added: ON CONFLICT DO NOTHING), every other
    table but its steps and its own runs. The run begins at the first
    count, by the database's clock."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("profile_result", "job_item",
                                   "discovery_run")}
    parts["profile_result"] = (f"(SELECT * FROM profile_result WHERE "
                               f"checked_at < '{_state['since'].isoformat()}')")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)


def compare_guard(connection) -> dict:
    """A comparison writes nothing but its steps and its runs."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("job_item", "discovery_run")}
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{COMPARE}')")
    return discovery.checksum(connection, parts)


# ---------------------------------------------------- measuring (V9)

_HISTORY_JUDGED = merge.CHAIN + """
SELECT ch.primary_uid, r.profile, r.result
FROM profile_result r JOIN chain ch ON ch.firma_uid = r.firma_uid
WHERE r.method = 'history' AND r.result IN ('yes', 'no')
  AND r.profile = ANY(CAST(:keys AS text[]))
  AND r.profile_version = 1
  AND (CAST(:uids AS text[]) IS NULL
       OR ch.primary_uid = ANY(CAST(:uids AS text[])))
ORDER BY md5(ch.primary_uid || r.profile), ch.primary_uid, r.profile
"""


def history_judged(connection, keys, uids=None) -> list[tuple]:
    """[(primary uid, profile, result)] the old chain judged yes or no in
    version 1, in a fixed mixed order (md5)."""
    seen, found = set(), []
    for row in connection.execute(text(_HISTORY_JUDGED), {
            "keys": list(keys),
            "uids": sorted(uids) if uids is not None else None}):
        if (row.primary_uid, row.profile) in seen:
            continue
        seen.add((row.primary_uid, row.profile))
        found.append((row.primary_uid, row.profile, row.result))
    return found


def measure(connection, codes=None, keys=profiles.INDUSTRY,
            model_name=DEFAULT_MODEL) -> dict:
    """For each industry profile: how close the pages of the firms the old
    chain judged come to its description, and the threshold below which at
    most MOST_YES_BELOW of its "yes" fall. Free: the model runs here."""
    current = _current_or_refuse(connection)
    uids = in_zone(connection, codes) if codes is not None else None
    judged = history_judged(connection, keys, uids)
    groups = facts_of(connection, {uid for uid, _, _ in judged})
    scores = defaultdict(lambda: {"yes": [], "no": []})
    without = Counter()
    for uid, key, result in judged:
        group = groups.get(uid)
        if group is None or len(group["text"]) < MIN_TEXT:
            without[key] += 1
            continue
        scores[key][result].append(similarity(
            model_name, current[key].description, group["text"]))
    report = {}
    for key in keys:
        yes = sorted(scores[key]["yes"])
        no = sorted(scores[key]["no"])
        found = {"model": model_name, "yes": len(yes), "no": len(no),
                 "without_text": without[key], "threshold": None}
        if len(yes) < FEWEST_YES:
            found["why_none"] = (f"only {len(yes)} old 'yes' with a page; at "
                                 f"least {FEWEST_YES} are needed")
        else:
            threshold = yes[math.floor(MOST_YES_BELOW * len(yes))]
            found.update(
                threshold=round(threshold, 4),
                yes_below=sum(score < threshold for score in yes),
                no_below=sum(score < threshold for score in no),
                share_of_no_decided_free=round(
                    sum(score < threshold for score in no) / len(no), 3)
                if no else None)
        for name, values in (("yes", yes), ("no", no)):
            if values:
                found[f"{name}_quartiles"] = [
                    round(values[math.floor(q * (len(values) - 1))], 4)
                    for q in (0, 0.25, 0.5, 0.75, 1)]
        report[key] = found
    return report


def compare_plan(connection, codes=None, keys=profiles.INDUSTRY,
                 size=SAMPLE, scope="all") -> discovery.Job:
    """The comparison of V9: up to size pairs the old chain judged, half
    "yes" and half "no", with a home page, in a fixed mixed order; the AI
    judges each again."""
    current = _current_or_refuse(connection)
    uids = in_zone(connection, codes) if codes is not None else None
    judged = history_judged(connection, keys, uids)
    groups = facts_of(connection, {uid for uid, _, _ in judged},
                      with_text=False)
    chosen, taken = [], Counter()
    for uid, key, result in judged:
        if groups.get(uid, {}).get("home") is None:
            continue
        if taken[result] >= size // 2:
            continue
        taken[result] += 1
        chosen.append((uid, key, result))
    frame = len(classify_ai.industry_prompt(current["it"], {
        "name": "", "categories": [], "website": "", "text": ""}))
    tokens = sum(classify_ai.TOKENS_ADDED + math.ceil(
        (len(current[key].ai_question) + frame + 200 + profiles.TEXT_CHARS)
        / classify_ai.CHARS_PER_TOKEN) for _, key, _ in chosen)
    params = {"scope": scope, "pairs": len(chosen), "yes": taken["yes"],
              "no": taken["no"], "model": classify_ai.MODEL,
              "effort": classify_ai.EFFORT,
              "estimated_usd_at_most": round(classify_ai.cost(
                  tokens, len(chosen) * classify_ai.OUTPUT_TOKENS), 4)}
    digest = hashlib.sha1(json.dumps(
        [chosen, classify_ai.MODEL, classify_ai.EFFORT]).encode()
    ).hexdigest()[:12]
    steps = [(f"{uid}-{key}", {"firma_uid": uid, "profile": key,
                               "history": result})
             for uid, key, result in chosen]
    return discovery.Job(COMPARE, f"{scope}-{digest}", steps, params)


@jobs.handler(COMPARE)
def compare_step(session, item) -> dict:
    """One pair: the AI's judgment next to the old chain's. Kept here, in
    the step, never in profile_result."""
    connection = session.connection()
    uid, key = item.payload["firma_uid"], item.payload["profile"]
    history = item.payload["history"]
    found = {"pairs": 1, "firma_uid": uid, "profile": key,
             "history": history}
    group = facts_of(connection, [uid]).get(uid)
    if group is None or len(group["text"]) < MIN_TEXT:
        return {**found, "little_text": 1}
    profile = profiles.current(connection)[key]
    result, reason, evidence = classify_ai.industry(profile, group)
    return {**found, "asked": 1, "ai": result, "reason": reason,
            "agree": int(result == history),
            f"history_{history}_ai_{result}": 1,
            "input_tokens": evidence.get("input_tokens") or 0,
            "output_tokens": evidence.get("output_tokens") or 0,
            "cost_usd": evidence.get("cost_usd") or 0.0,
            "home": group["home"]}


def compared(connection, run_id) -> list[dict]:
    """The pairs of a comparison run, as its steps kept them."""
    return [row.result for row in connection.execute(text(
        "SELECT result FROM job_item WHERE job_kind = :kind AND job_key = "
        ":key AND status = 'done' ORDER BY id"),
        {"kind": COMPARE, "key": f"run-{run_id}"})]
