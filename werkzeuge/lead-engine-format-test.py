#!/usr/bin/env python3
"""Lead Engine, phase 0, step 0.3: how often is a personal address guessed
right from its format alone? (15.12.2026)

    .venv/bin/python werkzeuge/lead-engine-format-test.py

Uses only what we already have: every address Dropcontact found in past
runs, read through the Dropcontact register (pipeline/dropcontact_register.py,
read only). Contacts nobody: no mail is sent and no mail server is asked
about an address. The only outside call is a DNS lookup of each domain's
mail server (MX), to split the result by mail provider; the answers are
cached, so a second run asks nothing.

Honest measuring: the guess order is learned on one half of the domains
and tested on the other half, then the other way round (2 folds).

Writes to laeufe/lead-engine/phase0/ (not in git):
  format-test-<stamp>.json      all numbers
  format-examples-<stamp>.csv   20 random people: name, address, format, rank
  mx-cache.json                 domain -> MX hosts
"""
import csv
import hashlib
import json
import random
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from lead_engine import email_format as ef  # noqa: E402
from lead_engine import mail_provider as mp  # noqa: E402
from pipeline.dropcontact_register import load_register  # noqa: E402

OUT = PROJEKT / "laeufe" / "lead-engine" / "phase0"


def known_addresses():
    """(first, last, website domain, email) of every person with an address.
    The register keeps its answers private; this reads them, changes nothing."""
    register = load_register(PROJEKT)
    people = []
    for (first, last, domain), entry in register._answers.items():  # read only
        if entry.get("email"):
            people.append({"first": first, "last": last, "domain": domain,
                           "email": entry["email"].strip().casefold()})
    return people


def mx_lookup(domain: str):
    """[[priority, host], ...] sorted, [] for no MX, None when DNS failed."""
    try:
        answer = subprocess.run(["dig", "+short", "+time=3", "+tries=2", "MX", domain],
                                capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return None
    records = []
    for line in answer.stdout.splitlines():
        if line.startswith(";;"):
            return None
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit():
            records.append([int(parts[0]), parts[1].rstrip(".").casefold()])
    return sorted(records)


def mx_hosts(domains):
    cache_file = OUT / "mx-cache.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    missing = sorted(d for d in domains if d not in cache or cache[d] is None)
    if missing:
        print(f"DNS: asking the MX of {len(missing)} domains ...", flush=True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            for domain, records in zip(missing, pool.map(mx_lookup, missing)):
                cache[domain] = records
        cache_file.write_text(json.dumps(cache, indent=0, sort_keys=True))
    return cache


def fold(domain: str) -> int:
    return int(hashlib.md5(domain.encode()).hexdigest(), 16) % 2


def ranks(people, key=None):
    """Rank of each person's real address in the guess list learned on the
    other fold (within the same group when key is given)."""
    for person in people:
        person["fold"] = fold(person["email_domain"])
    for half in (0, 1):
        train = [p for p in people if p["fold"] != half]
        test = [p for p in people if p["fold"] == half]
        if key is None:
            order = ef.learn_order(p["format"] for p in train)
            for p in test:
                p["rank"] = ef.rank(p["first"], p["last"], p["local"], order)
        else:
            orders = defaultdict(list)
            for p in train:
                orders[key(p)].append(p["format"])
            for p in test:
                order = ef.learn_order(orders.get(key(p), []))
                p["rank_own"] = ef.rank(p["first"], p["last"], p["local"], order)


def share(people, test) -> float:
    return round(100 * sum(1 for p in people if test(p)) / len(people), 1) if people else 0.0


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    people = known_addresses()
    for p in people:
        p["local"], _, p["email_domain"] = p["email"].partition("@")
        p["format"] = ef.detect(p["first"], p["last"], p["local"])

    mx = mx_hosts({p["email_domain"] for p in people})
    for p in people:
        records = mx.get(p["email_domain"])
        host = records[0][1] if records else ""
        p["mx_domain"] = mp.mx_domain(host)
        p["provider"] = "DNS failed" if records is None else mp.provider_of(host)

    ranks(people)
    ranks(people, key=lambda p: p["provider"])

    total = len(people)
    detected = [p for p in people if p["format"]]
    patterns = Counter(p["format"][0] for p in detected)
    with_umlaut = [p for p in detected if any(c in p["first"] + p["last"] for c in "äöü")]
    umlaut_spelling = Counter(
        "short" if "short" in p["format"][1] + p["format"][2] else "std" for p in with_umlaut)

    result = {
        "when": datetime.now().isoformat(timespec="seconds"),
        "people_with_address": total,
        "email_domain_differs_from_website": sum(1 for p in people
                                                  if p["email_domain"] != p["domain"]),
        "fits_a_format_pct": share(people, lambda p: p["format"]),
        "first_guess_right_pct": share(people, lambda p: p["rank"] == 1),
        "within_3_guesses_pct": share(people, lambda p: p["rank"] and p["rank"] <= 3),
        "within_5_guesses_pct": share(people, lambda p: p["rank"] and p["rank"] <= 5),
        "never_guessed_pct": share(people, lambda p: p["rank"] is None),
        # the engine builds addresses on the website's domain: counted right
        # only when the mail domain is that same domain
        "first_guess_right_on_website_domain_pct": share(
            people, lambda p: p["rank"] == 1 and p["email_domain"] == p["domain"]),
        "within_3_on_website_domain_pct": share(
            people, lambda p: p["rank"] and p["rank"] <= 3 and p["email_domain"] == p["domain"]),
        "within_5_on_website_domain_pct": share(
            people, lambda p: p["rank"] and p["rank"] <= 5 and p["email_domain"] == p["domain"]),
        "patterns": {k: [n, round(100 * n / total, 1)] for k, n in patterns.most_common(12)},
        "umlaut_names": {"people": len(with_umlaut), **dict(umlaut_spelling)},
        "providers": {},
        "mx_domains_top": Counter(p["mx_domain"] or "(none)" for p in people).most_common(15),
    }
    by_provider = defaultdict(list)
    for p in people:
        by_provider[p["provider"]].append(p)
    for name, group in sorted(by_provider.items(), key=lambda kv: -len(kv[1])):
        top = Counter(p["format"][0] for p in group if p["format"]).most_common(1)
        result["providers"][name] = {
            "people": len(group),
            "first_guess_right_pct": share(group, lambda p: p["rank"] == 1),
            "first_guess_own_order_pct": share(group, lambda p: p["rank_own"] == 1),
            "within_3_guesses_pct": share(group, lambda p: p["rank"] and p["rank"] <= 3),
            "most_common_format": top[0][0] if top else None,
        }

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (OUT / f"format-test-{stamp}.json").write_text(json.dumps(result, indent=1))
    sample = random.Random(15).sample(people, min(20, total))
    with (OUT / f"format-examples-{stamp}.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["first", "last", "email", "format", "rank", "provider"])
        for p in sample:
            writer.writerow([p["first"], p["last"], p["email"],
                             p["format"][0] if p["format"] else "-", p["rank"] or "-",
                             p["provider"]])

    print(f"\npeople with an address: {total} "
          f"(address on another domain than the website: "
          f"{result['email_domain_differs_from_website']})")
    print(f"fits a known format:    {result['fits_a_format_pct']} %")
    print(f"first guess right:      {result['first_guess_right_pct']} %")
    print(f"within 3 guesses:       {result['within_3_guesses_pct']} %")
    print(f"within 5 guesses:       {result['within_5_guesses_pct']} %")
    print(f"never guessed:          {result['never_guessed_pct']} %")
    print(f"on the website's domain: 1st {result['first_guess_right_on_website_domain_pct']} %, "
          f"within 3 {result['within_3_on_website_domain_pct']} %, "
          f"within 5 {result['within_5_on_website_domain_pct']} %")
    print("\nformats:")
    for name, (n, pct) in result["patterns"].items():
        print(f"  {name:12} {n:5}  {pct:5} %")
    print(f"\nnames with an umlaut: {result['umlaut_names']}")
    print("\nby mail provider:            people  1st guess  1st (own order)  within 3  most common")
    for name, row in result["providers"].items():
        print(f"  {name:26} {row['people']:6}  {row['first_guess_right_pct']:8} %"
              f"  {row['first_guess_own_order_pct']:13} %  {row['within_3_guesses_pct']:7} %"
              f"  {row['most_common_format']}")
    print("\nmail server domains (top 15):")
    for name, n in result["mx_domains_top"]:
        print(f"  {name:32} {n}")
    print(f"\nwritten: {OUT / f'format-test-{stamp}.json'}")
    print(f"examples: {OUT / f'format-examples-{stamp}.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
