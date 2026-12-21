"""spaCy and libpostal beside the rules (phase 4, step 5, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, step 5 and V5, approved by
Dafina on 21.12.2026.

- spaCy, with its German model (de_core_news_md), gives a second opinion on
  every head the rules took, and finds the owner of a firm of one person
  when the rules found no name on the lines above the firm's address. Only
  its recogniser of names is loaded: the rest of the model is not needed.
- libpostal splits an address the rules could not split. It has no package
  that installs by itself; it is built once on the Mac and in the Docker
  image (V5). Where it is missing - on Windows - the rules read the address
  alone, and the reading says so.

How the rules use both, and what neither may do alone, is written in
lead_engine/impressum_rules.py. A read run needs spaCy and its model: a run
without them would read less carefully than the plan promises, so it is
refused, with the command that installs them. Which versions read a page is
part of the reading, and of the read run's key: other versions are another
run.

Nothing here visits a page, pays for anything or writes to the database.
"""
from __future__ import annotations

from functools import lru_cache
from importlib import metadata
import re
from typing import Optional

from lead_engine import impressum_rules

MODEL = "de_core_news_md"
MODEL_URL = ("https://github.com/explosion/spacy-models/releases/download/"
             "de_core_news_md-3.8.0/de_core_news_md-3.8.0-py3-none-any.whl")
INSTALL = ("install it with: .venv/bin/python -m pip install -r "
           "requirements-lead-engine.txt")
# Only the recogniser of names; it has its own layers (21.12.2026: the same
# names as the whole model, three times as fast).
_NOT_NEEDED = ("tok2vec", "tagger", "morphologizer", "parser", "lemmatizer",
               "attribute_ruler", "senter")

try:            # libpostal: on the Mac and in Docker, where it is built
    from postal.parser import parse_address
except ImportError:
    parse_address = None


class NlpMissing(RuntimeError):
    """spaCy or its German model is not installed."""


_loaded = {}


def model():
    """The German model, loaded once."""
    if "nlp" not in _loaded:
        try:
            import spacy
        except ImportError as error:
            raise NlpMissing(f"spaCy is not installed; {INSTALL}") from error
        try:
            _loaded["nlp"] = spacy.load(MODEL, exclude=list(_NOT_NEEDED))
        except OSError as error:
            raise NlpMissing(f"spaCy's German model {MODEL} is not "
                             f"installed; {INSTALL}") from error
    return _loaded["nlp"]


@lru_cache(maxsize=20_000)
def entities(text) -> tuple:
    """(begin, end, label) of every name the model sees in a text: PER a
    person, ORG a firm, LOC a place, MISC anything else."""
    return tuple((found.start_char, found.end_char, found.label_)
                 for found in model()(text).ents)


def _as_written(text, value) -> Optional[str]:
    """libpostal answers in small letters; the page's own spelling is kept."""
    found = re.search(r"\s*".join(re.escape(part) for part in value.split()),
                      text, re.I)
    return found.group(0) if found else None


def split_address(text) -> Optional[tuple]:
    """(street, postcode, city) of an address libpostal can split, or None.
    The postcode must be five digits, and the city must stand in the text."""
    if parse_address is None:
        return None
    parts = {}
    for value, label in parse_address(text, country="de"):
        parts.setdefault(label, value)
    postcode = re.sub(r"^de?-", "", parts.get("postcode", "").replace(" ",
                                                                      ""))
    city = _as_written(text, parts.get("city", "")) if parts.get(
        "city") else None
    if not re.fullmatch(r"\d{5}", postcode) or not city:
        return None
    street = " ".join(part for part in (
        _as_written(text, parts["road"]) if parts.get("road") else None,
        parts.get("house_number")) if part) or None
    return street, postcode, city


@lru_cache(maxsize=1)
def version() -> str:
    """The versions that read a page: spaCy, its model, and whether
    libpostal was there."""
    try:
        spacy_version = metadata.version("spacy")
        model_version = metadata.version(MODEL)
    except metadata.PackageNotFoundError as error:
        raise NlpMissing(f"{error.args[0] if error.args else error} is not "
                         f"installed; {INSTALL}") from error
    postal = "libpostal" if parse_address is not None else "no-libpostal"
    return f"spacy-{spacy_version}/{MODEL}-{model_version}/{postal}"


def read(html, domain=None) -> impressum_rules.Reading:
    """One Impressum page read by the rules, with spaCy's opinion and, where
    it is built, libpostal."""
    found = version()
    reading = impressum_rules.read(
        html, domain, entities=entities,
        split=split_address if parse_address is not None else None)
    reading.nlp_version = found
    return reading
