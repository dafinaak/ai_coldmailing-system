"""How values are written into the Lead Engine database (16.12.2026).

One place for the rules the schema checks (lead_engine/models.py): a domain
in small letters without "www.", an address in small letters, a person's
name key in small letters without titles. Every job that writes such a
value cleans it here, so the same firm or the same person is recognised
whichever source brought it.

A domain stays as the firm wrote it, subdomain and all. It is NOT cut down
to the registered domain (lead_engine/coverage.py does that, for counting):
"firma.jimdo.de" and "andere.jimdo.de" are two firms.
"""
import re
import unicodedata

from lead_engine.email_format import TITLES

_SCHEME = re.compile(r"^[a-z][a-z0-9+.\-]*://")
_SPACE = re.compile(r"\s")
_SEPARATORS = re.compile(r"[,;/|\s]+")
# Degrees that are written without dots and cannot be a family name. "Ma"
# and "Ba" can be names, so without dots they stay part of the name.
_TITLES_WITHOUT_DOTS = {"dr", "prof", "dipl", "mba", "msc", "bsc", "llm"}


def domain(value):
    """'https://www.Firma.de/x' -> 'firma.de'; None when it is not a domain."""
    text = str(value or "").strip().lower()
    text = _SCHEME.sub("", text)
    text = re.split(r"[/?#]", text, maxsplit=1)[0]
    text = text.split(":", 1)[0]
    while text.startswith("www."):
        text = text[4:]
    text = text.strip(".")
    if not text or "." not in text or "@" in text or _SPACE.search(text):
        return None
    return text


def address(value):
    """' Info@Firma.DE ' -> 'info@firma.de'; None when it is not an address."""
    text = str(value or "").strip().lower()
    if text.startswith("mailto:"):
        text = text[len("mailto:"):]
    if text.count("@") != 1 or _SPACE.search(text):
        return None
    local, host = text.split("@")
    if not local or "." not in host.strip(".") or host != host.strip("."):
        return None
    return text


def addresses(value) -> list:
    """Every address in one field, cleaned, each once, in their order."""
    found = []
    for part in _SEPARATORS.split(str(value or "")):
        cleaned = address(part)
        if cleaned and cleaned not in found:
            found.append(cleaned)
    return found


def _is_title(word: str) -> bool:
    text = word.casefold()
    parts = [part for part in re.split(r"[.\-]", text) if part]
    if not parts:
        return False
    if "." not in text and "-" not in text:
        return text in _TITLES_WITHOUT_DOTS
    if len(parts) == 1 and len(parts[0]) == 1:
        return False            # "H." is an initial
    return all(part in TITLES for part in parts) or "".join(parts) in TITLES


def is_title(word) -> bool:
    """Is this one word a title ('Dr.', 'Dipl.-Ing.', 'MBA') and not a name?"""
    return _is_title(str(word or ""))


def _words(name) -> list:
    text = unicodedata.normalize("NFC", str(name or "")).replace(",", " ")
    return text.split()


def name_key(name) -> str:
    """How one person is recognised inside one firm: the name in small
    letters, single spaces, without titles."""
    words = _words(name)
    kept = [word for word in words if not _is_title(word)] or words
    return " ".join(kept).casefold()


def title(name):
    """The titles in front of or after a name ('Dr. med.'), or None."""
    words = _words(name)
    titles = [word for word in words if _is_title(word)]
    if not titles or len(titles) == len(words):
        return None
    return " ".join(titles)
