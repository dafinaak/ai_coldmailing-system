"""Which format a personal address follows, and in which order to guess
(Lead Engine, phase 0 step 0.3; later step 2.1; 15.12.2026).

A format is a pattern ("first.last", "f.last", ...) plus the spelling of
each name part: mail admins write "Jürgen" as "juergen" or "jurgen", and
"Hans-Peter" as "hanspeter", "hans-peter", "hans" or "hp". A spelling label
reads "<parts>/<umlauts>": parts is joined, hyphen, first, last or
initials; umlauts is std (ü -> ue) or short (ü -> u).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

TITLES = {"dr", "prof", "dipl", "ing", "mag", "med", "rer", "nat", "phil", "jur",
          "habil", "hc", "h", "c", "mba", "msc", "bsc", "ba", "ma", "llm", "dent",
          "oec", "pol", "kfm", "kff", "inform", "wirt"}

# pattern -> how its local part is built (f/l: spelled name, fi/li: initial)
PATTERNS = {
    "first.last": "{f}.{l}",
    "f.last": "{fi}.{l}",
    "first": "{f}",
    "flast": "{fi}{l}",
    "firstlast": "{f}{l}",
    "last": "{l}",
    "first_last": "{f}_{l}",
    "first-last": "{f}-{l}",
    "f-last": "{fi}-{l}",
    "f_last": "{fi}_{l}",
    "last.first": "{l}.{f}",
    "lastfirst": "{l}{f}",
    "last_first": "{l}_{f}",
    "last-first": "{l}-{f}",
    "last.f": "{l}.{fi}",
    "lastf": "{l}{fi}",
    "first.l": "{f}.{li}",
    "firstl": "{f}{li}",
    "fl": "{fi}{li}",
}

_UMLAUTS = {"std": {"ä": "ae", "ö": "oe", "ü": "ue"}, "short": {"ä": "a", "ö": "o", "ü": "u"}}


def _is_title(token: str) -> bool:
    parts = [p for p in re.split(r"[.\-]", token) if p]
    return bool(parts) and all(p in TITLES for p in parts)


def _ascii(text: str, umlauts: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for umlaut, replacement in _UMLAUTS[umlauts].items():
        text = text.replace(umlaut, replacement)
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss"))
    return "".join(c for c in text if not unicodedata.combining(c))


PARTS = ("joined", "hyphen", "first", "last", "initials")
UMLAUTS = ("std", "short")


def _tokens(name: str, umlauts: str) -> list[str]:
    words = (name or "").casefold().split()
    kept = [w for w in words if not _is_title(w)] or words
    tokens = [re.sub(r"[^a-z0-9]", "", t)
              for t in re.split(r"[\s\-]+", _ascii(" ".join(kept), umlauts))]
    return [t for t in tokens if t]


def spell(name: str, label: str):
    """One name part written as the label says ("first/std" ...), or None
    when this name has no such spelling (initials of a single word).

    Unlike spellings(), which drops a spelling that repeats another, this
    gives every label: "Thomas" written "first/std" is "thomas", so a format
    learned from a "Hans-Peter" holds for a "Thomas" too (phase 6,
    21.12.2026)."""
    parts, _, umlauts = (label or "").partition("/")
    if parts not in PARTS or umlauts not in UMLAUTS:
        return None
    tokens = _tokens(name, umlauts)
    if not tokens or (parts == "initials" and len(tokens) < 2):
        return None
    return {"joined": "".join(tokens), "hyphen": "-".join(tokens),
            "first": tokens[0], "last": tokens[-1],
            "initials": "".join(t[0] for t in tokens)}[parts]


def spellings(name: str) -> list[tuple[str, str]]:
    """(label, spelling) for one name part, most likely first, no repeats."""
    seen: dict[str, str] = {}
    for parts in PARTS:
        for umlauts in UMLAUTS:
            label = f"{parts}/{umlauts}"
            spelled = spell(name, label)
            if spelled is not None:
                seen.setdefault(spelled, label)
    return [(label, spelled) for spelled, label in seen.items()]


def render(pattern: str, first: str, last: str) -> str:
    return PATTERNS[pattern].format(f=first, l=last, fi=first[0], li=last[0])


def detect(first: str, last: str, local: str):
    """(pattern, first spelling label, last spelling label) of a known local
    part, or None when it fits no pattern. The simplest spelling wins."""
    local = (local or "").casefold()
    firsts, lasts = spellings(first), spellings(last)
    if not local or not firsts or not lasts:
        return None
    for first_label, f in firsts:
        for last_label, l in lasts:
            for pattern in PATTERNS:
                if render(pattern, f, l) == local:
                    return pattern, first_label, last_label
    return None


def learn_order(detections) -> list[tuple]:
    """Formats ordered by how often they were seen (ties: first seen first)."""
    return [fmt for fmt, _ in Counter(d for d in detections if d).most_common()]


def candidates(first: str, last: str, order) -> list[str]:
    """Local parts to try for one person, in the learned order, no repeats.
    A format whose spelling this name does not have is skipped."""
    firsts, lasts = dict(spellings(first)), dict(spellings(last))
    guesses: list[str] = []
    for pattern, first_label, last_label in order:
        f, l = firsts.get(first_label), lasts.get(last_label)
        if f and l:
            guess = render(pattern, f, l)
            if guess not in guesses:
                guesses.append(guess)
    return guesses


def rank(first: str, last: str, local: str, order):
    """1 when the first guess is the real address, 2 for the second ...;
    None when the guess list never reaches it."""
    guesses = candidates(first, last, order)
    local = (local or "").casefold()
    return guesses.index(local) + 1 if local in guesses else None
