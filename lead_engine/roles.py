"""Which group a person's role belongs to (Lead Engine, 16.12.2026).

The order and the words of the first groups are the old ranking of
pipeline/decision_maker.py, as the platform plan asks (part 4.6): owner,
CEO, managing director, founder, then one group for everybody else in the
management. That last group is split here, and words the old ranking never
knew are added. They come from the role texts of the old chain's data
(16.12.2026): "Vertreten durch" stood there 619 times, "Inh." 64 times and
"GF" 10 times. The old ranking left these heads of firms unranked.

Who is at the head of a firm, and who is not, is Dafina's rule of
26.11.2026 (AGENTS.md, "Kush merret nga Impressum-i"):

- heads: Inhaber, Geschäftsführer, "vertreten durch", CEO, Vorstand,
  Gründer, Gesellschafter of a GbR, Partner of a Partnerschaftsgesellschaft;
- not taken, when mentioned only as such: Prokurist (again for the Lead
  Engine on 15.12.2026), Aufsichtsrat, contact persons;
- "Verantwortlich für den Inhalt" is not a head at a firm with a legal
  form, but at a firm of one person it is the owner. The role text alone
  cannot tell the two apart, so it keeps a group of its own.

The words for the supervisory board, the legal representative and the
person responsible for the content are those of pipeline/master_db.py
(KEIN_CHEF, VERTRETUNG, NUR_INHALT), written out here so that this module
does not depend on the old chain's builder.
"""
import re

OWNER = "owner"
CEO = "ceo"
MANAGING_DIRECTOR = "managing_director"
FOUNDER = "founder"
BOARD = "board"
PARTNER = "partner"
REPRESENTATIVE = "representative"
MANAGEMENT = "management"
CONTENT = "content_responsible"
UNKNOWN = "unknown"
PROKURIST = "prokurist"
SUPERVISORY = "supervisory"
CONTACT = "contact"

GROUPS = (OWNER, CEO, MANAGING_DIRECTOR, FOUNDER, BOARD, PARTNER,
          REPRESENTATIVE, MANAGEMENT, CONTENT, UNKNOWN, PROKURIST,
          SUPERVISORY, CONTACT)
HEADS = frozenset({OWNER, CEO, MANAGING_DIRECTOR, FOUNDER, BOARD, PARTNER,
                   REPRESENTATIVE})
# Never a person row. Their names stay only in the raw source they came
# from, so they can be taken out again if the rule ever changes.
NOT_STORED = frozenset({PROKURIST, SUPERVISORY, CONTACT})

# The old ranking: substring words, in order of rank.
_OLD_ORDER = (
    (OWNER, ("inhaber", "owner", "eigentuem")),
    (CEO, ("ceo", "chief executive")),
    (MANAGING_DIRECTOR, ("geschaeftsfuehr", "managing director",
                         "geschaeftsleit", "betriebsleit")),
    (FOUNDER, ("gruender", "founder")),
)
_OLD_REST = ("vorstand", "direktor", "director", "leiter", "leader",
             "executive", "prokurist", "head of", "partner")

_SUPERVISORY = ("aufsichtsrat", "beirat")
_BOARD = ("vorstand", "managing board", "vorsitz")
_CONTACT = ("ansprechpartner", "kontaktperson")
_REPRESENTATIVE = ("vertret", "represented by")
_CONTENT = ("verantwortlich", "veranwortlich", "inhaltlich", "redaktion",
            "herausgeber", "dienstanbieter")
_OWNER_SHORT = re.compile(r"\binh\b|einzelunternehm")
_GF = re.compile(r"\bgf\b")
# "Partner" as a word: not the "partner" inside "Ansprechpartner" or
# "Sparringspartnerin".
_PARTNER = re.compile(r"\bpartner(in)?\b")


def _flat(text) -> str:
    """Small letters, umlauts written out, single spaces."""
    flat = str(text or "").casefold()
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        flat = flat.replace(umlaut, written)
    return " ".join(flat.split())


def _has(text, words) -> bool:
    return any(word in text for word in words)


def role_group(role) -> str:
    """The group of one role text; "unknown" when there is no role."""
    text = _flat(role)
    if not text:
        return UNKNOWN
    # The supervisory board controls the head; it does not lead. Checked
    # first: "Vorsitzender des Aufsichtsrats" holds a board word too.
    if _has(text, _SUPERVISORY):
        return SUPERVISORY
    for group, words in _OLD_ORDER:
        if _has(text, words):
            return group
    if _has(text, _OLD_REST):
        if _has(text, _BOARD):
            return BOARD
        if _PARTNER.search(text):
            return PARTNER
        if _has(text, _CONTACT):
            return CONTACT
        if "prokur" in text:
            return PROKURIST
        return MANAGEMENT
    if _OWNER_SHORT.search(text):
        return OWNER
    if _GF.search(text):
        return MANAGING_DIRECTOR
    if "gesellschafter" in text:
        return PARTNER
    if _has(text, _BOARD):
        return BOARD
    if _has(text, _REPRESENTATIVE):
        return REPRESENTATIVE
    if "management" in text:
        return MANAGEMENT
    if "prokur" in text:
        return PROKURIST
    if _has(text, _CONTENT):
        return CONTENT
    if _has(text, _CONTACT):
        return CONTACT
    return UNKNOWN


def stored(group) -> bool:
    """May a person of this group be stored as a person?"""
    return group not in NOT_STORED
