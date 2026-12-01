#!/usr/bin/env python3
"""Measure Claude models against the names gpt-4.1-mini already read from
Impressum pages.

Why (26.11.2026): the pipeline moves from OpenAI (gpt-4.1-mini) to Claude,
paid from the API credit of the Claude Max plan. Before a model reads the
names of the 2,076 waiting firms, it reads a sample of the pages that
gpt-4.1-mini read between August and October 2026, and the answers are
compared. gpt-4.1-mini's answers are a reference, not the truth: every
disagreement is printed with the page text around each name, so a person
can judge who is right.

Same everything except the model: the same page reader
(ImpressumQuelle.impressum_text, Chrome fallback included) and the same
prompt (entscheider_lesen without a name hint, as werkzeuge/zona32-lauf.py
calls it). Known limit: a page may have changed since gpt-4.1-mini read it.

Costs money only with --run (cents for Claude Haiku 5.5, about 1-2 $ for
Claude Sonnet 5.5 on 100 pages). Without --run it reads the stored
answers, draws the sample, loads the pages and prints an estimate - no AI
call at all.

Usage:
    .venv/bin/python werkzeuge/impressum-model-measurement.py
    .venv/bin/python werkzeuge/impressum-model-measurement.py --run \\
        --models=claude-haiku-5-5,claude-sonnet-5-5
Options: --sample=100  --seed=20261123  --project-to=2076
         --effort=low|medium|high|xhigh|max  (default: the model's own)

Output, with real names (git-ignored): messungen/impressum-model-measurement/
"""
import json
import os
import random
import sqlite3
import sys
import threading
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

OUT = PROJECT / "messungen" / "impressum-model-measurement"
PAGES_CACHE = OUT / "pages.json"
# What werkzeuge/zona32-lauf.py writes when the page had no person on it.
NO_PERSON = "asnje person ne impressum"
DEFAULT_MODELS = ("claude-haiku-5-5",)
PAGE_READERS = 8
MODEL_WORKERS = 4
# Dry-run estimate only: German text, counted a little pessimistically.
CHARS_PER_TOKEN = 3.5
PAGE_CHARS_SENT = 6000           # entscheider_lesen sends text[:6000]
PROMPT_EXTRA_CHARS = 250         # firm name, domain and framing
OUTPUT_TOKENS_LOW, OUTPUT_TOKENS_HIGH = 300, 1500   # little / much thinking


# ------------------------------------------------------------ comparing

def plain(value):
    """'Jürgen Weiß' and 'Juergen Weiss' compare equal."""
    value = (value or "").lower()
    for letter, spelled in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        value = value.replace(letter, spelled)
    value = unicodedata.normalize("NFKD", value)
    return "".join(char for char in value if char.isalpha())


def people_only(people):
    return [person for person in people or []
            if isinstance(person, dict)
            and person.get("vorname") and person.get("nachname")]


def name_pairs(people):
    return {(plain(person["vorname"]), plain(person["nachname"]))
            for person in people_only(people)}


def verdict(reference, model):
    """How the model's names compare with the reference names."""
    ref, mod = name_pairs(reference), name_pairs(model)
    if ref == mod:
        return "same"
    if not mod:
        return "only reference found"
    if not ref:
        return "only model found"
    if ref & mod:
        return "partly"
    return "different"


def excerpts(text, people, width=140):
    """The page text around each surname, for a person to judge."""
    flat = " ".join((text or "").split())
    found = []
    for person in people_only(people):
        surname = person["nachname"]
        at = flat.lower().find(surname.lower())
        if at < 0:
            found.append(f"'{surname}' does not appear in the page text")
        else:
            found.append("..." + flat[max(0, at - width):
                                      at + len(surname) + width] + "...")
    return found


# -------------------------------------------------------- the reference

def reference_answers(root):
    """domain -> the people gpt-4.1-mini read; [] where it read the page
    and found nobody. Unreadable pages and errors are left out - there is
    nothing to compare with."""
    with_person, without = {}, set()
    for path in sorted(Path(root).rglob("04-impressum.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for domain, row in data.items():
            row = row or {}
            people = people_only(row.get("personen"))
            if people:
                with_person.setdefault(domain, people)
            elif row.get("grund") == NO_PERSON:
                without.add(domain)
    answers = dict(with_person)
    for domain in without - with_person.keys():
        answers[domain] = []
    return answers


def draw_sample(answers, size, seed):
    return random.Random(seed).sample(sorted(answers), min(size, len(answers)))


def firm_details(domains):
    """Name and website from master.db (read-only); the domain if missing."""
    details = {domain: {"name": domain, "website": f"https://{domain}"}
               for domain in domains}
    database = PROJECT / "daten" / "master.db"
    if not database.exists():
        return details
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        for domain in domains:
            row = connection.execute(
                "SELECT name, website FROM companies "
                "WHERE lower(domain) = ? OR lower(kennung) = ? LIMIT 1",
                (domain.lower(), domain.lower())).fetchone()
            if row:
                details[domain] = {"name": row[0] or domain,
                                   "website": row[1] or f"https://{domain}"}
    finally:
        connection.close()
    return details


def read_pages(sample, details):
    """The Impressum text of every sampled firm, read the way the pipeline
    reads it. Cached, so a second run compares on the very same pages."""
    from pipeline.sources.impressum import ImpressumQuelle

    cache = {}
    if PAGES_CACHE.exists():
        cache = json.loads(PAGES_CACHE.read_text(encoding="utf-8"))
    missing = [domain for domain in sample if domain not in cache]
    if missing:
        print(f"Reading {len(missing)} Impressum pages (no AI involved) ...",
              flush=True)
        reader = ImpressumQuelle(None)
        lock = threading.Lock()

        def read(domain):
            try:
                text = reader.impressum_text(details[domain]["website"]) or ""
            except Exception:      # noqa: BLE001 - unreadable is a result too
                text = ""
            with lock:
                cache[domain] = text

        with ThreadPoolExecutor(max_workers=PAGE_READERS) as pool:
            list(pool.map(read, missing))
        OUT.mkdir(parents=True, exist_ok=True)
        PAGES_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1),
                               encoding="utf-8")
    return {domain: cache.get(domain, "") for domain in sample}


def estimate(pages, models):
    from pipeline.ki import model_prices
    from pipeline.sources.impressum import SYSTEM_AUFTRAG

    readable = [text for text in pages.values() if text]
    lines = []
    for model in models:
        prices = model_prices(model)
        if prices is None:
            lines.append(f"  {model}: no known price in pipeline/ki.py")
            continue
        price_in, price_out = prices
        low = high = 0.0
        for text in readable:
            tokens_in = (len(SYSTEM_AUFTRAG) + min(len(text), PAGE_CHARS_SENT)
                         + PROMPT_EXTRA_CHARS) / CHARS_PER_TOKEN
            low += (tokens_in * price_in + OUTPUT_TOKENS_LOW * price_out) / 1e6
            high += (tokens_in * price_in
                     + OUTPUT_TOKENS_HIGH * price_out) / 1e6
        lines.append(f"  {model}: about {low:.2f}-{high:.2f} $ for "
                     f"{len(readable)} pages")
    return lines


# ------------------------------------------------------------- measuring

def run_model(model, effort, sample, details, pages):
    from pipeline.ki import KI
    from pipeline.ki_fehler import ist_infrastruktur_fehler
    from pipeline.sources.impressum import ImpressumQuelle

    ki = KI(model=model, effort=effort)
    if ki.anbieter != "anthropic":
        sys.exit(f"{model} would go to {ki.anbieter}, not to Claude - "
                 f"nothing was sent.")
    reader = ImpressumQuelle(ki)
    answers, lock = {}, threading.Lock()
    stop, stop_reason = threading.Event(), []

    def one(domain):
        if stop.is_set() or not pages.get(domain):
            return
        try:
            read = reader.entscheider_lesen(
                pages[domain], details[domain]["name"], domain)
            result = {"people": people_only(read.get("personen"))}
        except Exception as error:      # noqa: BLE001
            infrastructure, why = ist_infrastruktur_fehler(error)
            if infrastructure:
                # Empty credit or a wrong key: every further call fails too.
                stop.set()
                with lock:
                    stop_reason.append(f"{why} - {error}")
            result = {"error": str(error)[:300]}
        with lock:
            answers[domain] = result

    with ThreadPoolExecutor(max_workers=MODEL_WORKERS) as pool:
        list(pool.map(one, sample))
    return ki, answers, (stop_reason[0] if stop_reason else "")


def report(model, ki, answers, reference, sample, details, pages, project_to):
    verdicts = {}
    for domain in sample:
        answer = answers.get(domain)
        if pages.get(domain) and answer and "error" not in answer:
            verdicts[domain] = verdict(reference[domain], answer["people"])
    counts = Counter(verdicts.values())
    errors = {domain: answer["error"] for domain, answer in answers.items()
              if "error" in answer}
    compared = len(verdicts)
    cost = ki.cost_usd()
    per_page = cost / ki.calls if cost is not None and ki.calls else None

    print(f"Compared: {compared} pages | errors: {len(errors)}")
    for name in ("same", "partly", "only reference found",
                 "only model found", "different"):
        print(f"  {name:22s} {counts.get(name, 0)}")
    if compared:
        print(f"  agreement: {counts.get('same', 0) / compared:.1%}")
    print(f"Calls: {ki.calls} | tokens in: {ki.input_tokens:,} | "
          f"tokens out (thinking included): {ki.output_tokens:,}")
    if cost is None:
        print("Cost: unknown - no price for this model in pipeline/ki.py")
    else:
        print(f"Cost: {cost:.4f} $ | per page: {per_page:.5f} $ | "
              f"for {project_to:,} firms: about {per_page * project_to:.2f} $")
    if ki.fallback_answers:
        print(f"Answered by Anthropic's fallback model: {ki.fallback_answers}")

    disputes = [domain for domain, result in verdicts.items()
                if result != "same"]
    if disputes:
        print(f"\nDisagreements to judge by hand ({len(disputes)}):")
    for domain in disputes:
        model_people = answers[domain]["people"]
        print(f"\n- {details[domain]['name']} ({domain}): "
              f"{verdicts[domain]}")
        for label, people in (("gpt-4.1-mini", reference[domain]),
                              (model, model_people)):
            names = ", ".join(f"{p['vorname']} {p['nachname']}"
                              f" ({p.get('rolle') or '-'})"
                              for p in people_only(people)) or "nobody"
            print(f"    {label}: {names}")
        for line in excerpts(pages[domain],
                             people_only(reference[domain])
                             + people_only(model_people)):
            print(f"      {line}")
    for domain, error in list(errors.items())[:5]:
        print(f"  error {domain}: {error}")

    return {"verdicts": verdicts, "counts": dict(counts), "errors": errors,
            "calls": ki.calls, "input_tokens": ki.input_tokens,
            "output_tokens": ki.output_tokens, "cost_usd": cost,
            "fallback_answers": ki.fallback_answers}


# ------------------------------------------------------------------ main

def parse(args):
    options = SimpleNamespace(run=False, models=list(DEFAULT_MODELS),
                              sample=100, seed=20261123, effort=None,
                              project_to=2076)
    for arg in args:
        name, _, value = arg.partition("=")
        if arg == "--run":
            options.run = True
        elif name == "--models":
            options.models = [m.strip() for m in value.split(",") if m.strip()]
        elif name == "--sample":
            options.sample = int(value)
        elif name == "--seed":
            options.seed = int(value)
        elif name == "--effort":
            options.effort = value or None
        elif name == "--project-to":
            options.project_to = int(value)
        else:
            sys.exit(f"Unknown option: {arg}\n\n{__doc__}")
    return options


def main():
    from pipeline.env import lade_dotenv

    lade_dotenv(PROJECT / ".env")
    options = parse(sys.argv[1:])

    reference = reference_answers(PROJECT / "laeufe")
    sample = draw_sample(reference, options.sample, options.seed)
    with_person = sum(1 for domain in sample if reference[domain])
    print(f"Reference: {len(reference):,} firms read by gpt-4.1-mini. "
          f"Sample: {len(sample)} ({with_person} with a person, "
          f"{len(sample) - with_person} without), seed {options.seed}.")
    details = firm_details(sample)
    pages = read_pages(sample, details)
    print(f"Pages readable now: {sum(1 for d in sample if pages.get(d))}"
          f"/{len(sample)}")
    print("Estimated cost:")
    for line in estimate(pages, options.models):
        print(line)

    if not options.run:
        print("\nDry run: no AI call was made. Add --run to measure "
              "(that costs money).")
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is missing in .env - nothing was sent.")

    results = {"started": datetime.now().isoformat(timespec="seconds"),
               "seed": options.seed, "effort": options.effort,
               "sample": sample,
               "reference": {domain: reference[domain] for domain in sample},
               "models": {}}
    output = OUT / f"results-{datetime.now():%Y%m%d-%H%M%S}.json"
    stopped = ""
    for model in options.models:
        print(f"\n=== {model} (effort: {options.effort or 'model default'})",
              flush=True)
        ki, answers, stopped = run_model(model, options.effort, sample,
                                         details, pages)
        summary = report(model, ki, answers, reference, sample, details,
                         pages, options.project_to)
        results["models"][model] = {"answers": answers, **summary}
        if stopped:
            break
    OUT.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"\nSaved: {output}")
    if stopped:
        sys.exit(f"Stopped: {stopped}")


if __name__ == "__main__":
    main()
