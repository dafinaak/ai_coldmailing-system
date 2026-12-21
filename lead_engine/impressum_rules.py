"""Reading an Impressum with rules (phase 4, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, step 4, approved by Dafina
on 21.12.2026 with V7 and V9. The rules are ours (V9); from CompanyScout
only a few patterns were taken over, each read and tested here: the legal
forms, the written-out "@" ("[at]", "(at)"), the e-mails Cloudflare hides,
and the blocks of customer quotes that are left out.

Who is taken is Dafina's rule of 26.11.2026 (AGENTS.md, "Kush merret nga
Impressum-i"):

- the persons at the head of the firm: Inhaber, Mitinhaber,
  Geschäftsführer, geschäftsführende Gesellschafter, "vertreten durch",
  CEO, Managing Director, Vorstand, Geschäftsleitung, Gründer, the
  Gesellschafter of a GbR and the Partner of a Partnerschaftsgesellschaft;
- at a firm of one person (no legal form, or "e.K."), the person who stands
  there as the provider is the owner, also without the word "Inhaber" and
  also when the page calls them only "verantwortlich";
- not taken, when named only as such: Prokurist (not in the Lead Engine
  either, Dafina 15.12.2026), Aufsichtsrat, "Verantwortlich für den Inhalt"
  at a firm with a legal form, the data protection officer, web design,
  photos, contact persons, support and sales; first names written short
  ("G. Hellberg") stay out.

The page is read as lines, the way a person reads it: a heading starts a
part ("Kontakt", "Registereintrag", "Haftung für Inhalte"), and what stands
under it belongs to it. Where the legal part ends (liability, copyright,
privacy policy) the reading stops. Parts about others (insurance, chamber,
web design, photos, dispute settlement) give no persons, firms, phones or
addresses. Every value keeps the line it was read from.

A page the rules cannot decide is marked unsure, with the reasons. Only
those pages may go to the AI (step 6), and only with Dafina's word.

Two helpers may be given to read() (step 5, lead_engine/impressum_nlp.py);
the rules work without them, and neither decides alone:

- entities, the persons, firms and places a language model (spaCy) sees in
  a text. It gives a second opinion on every head the rules took: where it
  sees a firm or a place and nowhere a person, the page is unsure. And at a
  firm of one person where the rules found no name, it finds the owner on
  the lines just above the firm's address; the name it finds must still
  pass the rules' own check of a name.
- split, which splits an address the rules could not split (libpostal). Its
  postcode must stand on the line as five digits.

Nothing here visits a page or writes to the database.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import re
import unicodedata
from typing import Optional
from urllib.parse import unquote

from bs4 import BeautifulSoup, Comment

from lead_engine import clean, email_format, roles

RULES_VERSION = "2026-12-21.2"

# Why a page is unsure. Each one sends the page to the AI, if Dafina allows.
NO_HEAD = "no head of the firm found"
SEVERAL_FIRMS = "more than one firm on the page"
SEVERAL_OWNERS = ("more than one person could be the owner of a firm "
                  "without a legal form")
PLACEHOLDER = "a template name (Max Mustermann) stands where a name should"
PARTNER_NO_FORM = "partners are named, but no legal form was found"
ROLE_BETWEEN_NAMES = "a role stands between two names: whose is it?"
OTHER_ADDRESS = ("the person responsible stands with another postcode than "
                 "the firm")
SHORT = "the page has almost no text (perhaps it needs JavaScript)"
NOT_IMPRESSUM = "the page does not look like an Impressum"
NOT_A_PERSON = ("the language model sees a firm or a place where the rules "
                "read the name of a head")

# Why a name was left out.
ABBREVIATED = "first name written short"
A_FIRM = "a firm, not a person"
TEMPLATE = "template name"
SHAREHOLDER = "shareholder of a firm with a legal form"
CONTENT_AT_FIRM = ("responsible for the content at a firm with a legal "
                   "form")
CONTENT_BESIDES = "responsible for the content, besides the head"
NOT_AT_HEAD = "not at the head of the firm"
# Why a head another reader found (the AI, step 6) is not taken.
NOT_ON_PAGE = "the page does not write this name"
ROLE_NOT_ON_PAGE = "the page does not write this role next to the name"
OTHER_ROLE = ("the rules read a role next to this name that is not a "
              "head's")
_NOTED = frozenset({ABBREVIATED, A_FIRM, TEMPLATE})

# --------------------------------------------------------------- the page

_DROPPED = ("script", "style", "noscript", "template", "svg", "iframe",
            "object", "embed", "canvas", "nav", "form", "button", "select",
            "textarea", "blockquote", "head")
_BLOCKS = ("address", "article", "aside", "dd", "div", "dl", "dt",
           "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5",
           "h6", "header", "hr", "li", "main", "ol", "p", "pre", "section",
           "table", "td", "th", "tr", "ul")
# Blocks of other people's words: customer quotes, reviews, cookie
# banners. A "Geschäftsführer" in a customer quote is a customer, not the
# head of this firm (the ihre-helden.de case of the old chain).
_OTHERS = re.compile(
    r"(?:^|[-_])(?:testimonials?|kundenstimmen?|kundenmeinungen?|reviews?|"
    r"bewertungen?|rezensionen?|quotes?|zitate?|cookies?|cookiebanner|"
    r"consent|borlabs|cmplz|newsletter)(?:$|[-_])", re.I)
# A block that holds these is the Impressum itself and is never dropped.
_LEGAL_MARK = re.compile(r"§\s*5|angaben\s+gem|handelsregister|\bHR[AB]\b",
                         re.I)
_PIECES = re.compile(r"\s*[|•·]\s*")
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))


def _tidy(text) -> str:
    text = unicodedata.normalize("NFC", str(text or "")).translate(
        _INVISIBLE)
    return " ".join(text.replace("\u00a0", " ").split())


def _fold(text) -> str:
    """Small letters, umlauts written out, single spaces: for comparing."""
    flat = _tidy(text).casefold()
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        flat = flat.replace(umlaut, written)
    return flat


def _cloudflare(hex_text) -> Optional[str]:
    """An address Cloudflare hid: the first byte is the key of the rest."""
    try:
        data = bytes.fromhex(str(hex_text or "").strip())
    except ValueError:
        return None
    if len(data) < 2:
        return None
    try:
        return bytes(byte ^ data[0] for byte in data[1:]).decode("utf-8")
    except UnicodeDecodeError:
        return None


def _phone_key(text) -> Optional[str]:
    """'+49 (0)511 12 34-5' and '0511 12345' -> '+49511123456'."""
    written = str(text or "").strip()
    digits = re.sub(r"\D", "", written.replace("(0)", ""))
    if written.startswith("00"):
        digits, international = digits[2:], True
    else:
        international = written.startswith("+")
    if not 6 <= len(digits) <= 15:
        return None
    if international:
        return "+" + digits
    if digits.startswith("0"):
        return "+49" + digits[1:]
    return None


def _page(html) -> tuple[list[str], set[str]]:
    """The visible lines of the page, and the phone numbers of its tel:
    links. Hidden and linked addresses are written into the line where
    their link stands, so every address keeps its line."""
    soup = BeautifulSoup(html or "", "lxml")
    for node in soup.find_all(string=lambda text: isinstance(text, Comment)):
        node.extract()
    for tag in soup.find_all(_DROPPED):
        tag.decompose()
    total = len(soup.get_text(" ", strip=True))
    for tag in list(soup.find_all(True)):
        if tag.decomposed or tag.name in ("html", "body", "main"):
            continue
        marks = (tag.get("class") or []) + [str(tag.get("id") or "")]
        if any(_OTHERS.search(mark) for mark in marks):
            text = tag.get_text(" ", strip=True)
            if len(text) < 0.4 * total and not _LEGAL_MARK.search(text):
                tag.decompose()
    for tag in soup.find_all(attrs={"data-cfemail": True}):
        found = _cloudflare(tag.get("data-cfemail"))
        tag.replace_with(found or "")
    tel_keys = set()
    for link in soup.find_all("a", href=True):
        href = str(link["href"]).strip()
        shown = _deobfuscate(link.get_text(" ", strip=True)).casefold()
        if "/cdn-cgi/l/email-protection#" in href:
            found = _cloudflare(href.split("#", 1)[1])
            if found and found.casefold() not in shown:
                link.append(" " + found)
        elif href.lower().startswith("mailto:"):
            found = clean.address(unquote(href[7:].split("?", 1)[0]))
            if found and found not in shown:
                link.append(" " + found)
        elif href.lower().startswith("tel:"):
            number = unquote(href[4:]).strip()
            key = _phone_key(number)
            if key:
                tel_keys.add(key)
                if not re.search(r"\d", shown):
                    link.append(" " + number)
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(_BLOCKS):
        tag.insert_before("\n")
        tag.append("\n")
    lines = []
    for raw in soup.get_text(" ").split("\n"):
        for piece in _PIECES.split(raw):
            line = _tidy(piece)
            if line:
                lines.append(line)
    return lines, tel_keys


# ---------------------------------------------------------------- headings

def _de(pattern: str) -> str:
    """The pattern, also for umlauts written out ("ä" or "ae" ...)."""
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")):
        pattern = pattern.replace(umlaut, f"(?:{umlaut}|{written})")
    return pattern.replace("ß", "(?:ß|ss)")


_ARTICLE = (r"(?:den|die|der|das|dem|ihren|ihre|ihrem|seinen|seine|seinem|"
            r"unseren|unsere|unser)")
_CONTENT_TAIL = (r"(?:\s+(?:für|i\.\s?S\.|im\s+Sinne|gem(?:\.|äß)|nach|laut)"
                 r"\b[^:\n]{0,140}?(?=\s*:))?")
_ROLE_PHRASES = (
    r"(?:gesetzlich\s+)?vertreten\s+durch(?:\s+" + _ARTICLE + r")?"
    r"(?:\s+(?:allein|einzel|gesamt)?vertretungsberechtigte[nrms]?)?"
    r"(?:\s+(?:persönlich\s+haftende[nrms]?|geschäftsführende[nrms]?))?"
    r"(?:\s+(?:Geschäftsführer(?:in|innen)?|Geschäftsführung|"
    r"Gesellschafter(?:in|innen)?|Vorstand|Vorstände|"
    r"Vorstandsvorsitzende[nrms]?|Komplementär(?:in)?|Inhaber(?:in)?|"
    r"Partner(?:in|innen)?))?",
    r"(?:allein|einzel|gesamt)?vertretungsberechtigt(?:e[nrms]?)?"
    r"(?:\s+(?:Geschäftsführer(?:in|innen)?|Gesellschafter(?:in|innen)?|"
    r"Personen?|Vorstand|Vorstände|Vorstandsmitglieder))?",
    r"geschäftsführende[nrms]?\s+Gesellschafter(?:in|innen)?",
    r"persönlich\s+haftende[nrms]?\s+Gesellschafter(?:in|innen)?",
    r"(?:(?:allein|alleinige[nrms]?|stellvertretende[nrms]?|"
    r"kaufmännische[nrms]?|technische[nrms]?)\s+)?Geschäftsführer(?:in|innen)?",
    r"Mitglied(?:er)?\s+der\s+Geschäftsleitung",
    r"Geschäftsführung|Geschäftsleitung|Geschäftsleiter(?:in)?",
    r"Komplementär(?:in|e)?",
    r"Mitinhaber(?:in|innen)?|Inhaber(?:in|innen)?|Inh\.",
    r"Eigentümer(?:in)?",
    r"Gesellschafter(?:in|innen)?",
    r"Partner(?:in|innen)?",
    r"Vorstandsvorsitzende[nrms]?|Vorsitzende[nrms]?\s+des\s+Vorstand(?:e?s)?|"
    r"Vorstandsmitglied(?:er)?|Mitglied(?:er)?\s+des\s+Vorstand(?:e?s)?|"
    r"Vorstände|Vorstand",
    r"Mitgründer(?:in|innen)?|Gründer(?:in|innen)?|Co-?Founder|Founder",
    r"CEO|Chief\s+Executive\s+Officer|Managing\s+Directors?|"
    r"Managing\s+Partners?|Owner|Represented\s+by",
    r"Prokurist(?:in|en|innen)?|Prokura",
    r"Aufsichtsratsvorsitzende[nrms]?|"
    r"Vorsitzende[nrms]?\s+des\s+Aufsichtsrat(?:e?s)?|Aufsichtsrat|Beirat",
    r"Ansprechpartner(?:in|innen)?|Kontaktperson(?:en)?",
    r"(?:externe[rnms]?\s+)?Datenschutzbeauftragte[nrms]?",
    r"(?:inhaltlich|redaktionell)\s+verantwortlich(?:e[nrms]?)?"
    + _CONTENT_TAIL,
    r"verantwortlich(?:e[nrms]?)?" + _CONTENT_TAIL,
    r"V\.\s?i\.\s?S\.\s?d\.\s?P\.?",
    r"Herausgeber(?:in)?|Diensteanbieter(?:in)?|Dienstanbieter(?:in)?",
)
_ROLE = re.compile(r"(?<![\w-])(?:" + "|".join(_de(p) for p in _ROLE_PHRASES)
                   + r")(?![\w-])", re.I)
_ROLE_JOIN = re.compile(r"^\s*(?:/|&|,|und|bzw\.?|sowie|-|–)\s*$", re.I)

# Headings, on folded text (small letters, umlauts written out).
_CUT = re.compile(
    r"(?:haftung(?:sausschluss|shinweise?|sbeschraenkung)?"
    r"(?: fuer (?:die )?(?:inhalte|links))?|disclaimer|"
    r"urheberrecht\w*|copyright|datenschutz(?:erklaerung|hinweise?|"
    r"bestimmungen|richtlinie|information(?:en)?)?|privacy(?: policy)?|"
    r"cookies?(?: policy|-?richtlinie)?|nutzungsbedingungen|agb|"
    r"allgemeine geschaeftsbedingungen|rechtliche hinweise zur nutzung)")
_THIRD = re.compile(
    r"\w*versicher\w*|\w*haftpflicht\w*|\w*kammer\w*|aufsichtsbehoerde|"
    r"aufsicht\b|berufsbezeichnung|berufsrecht\w*|berufsordnung|"
    r"\bhost\w*|webhosting|provider|\bweb ?design\w*|\bdesign\w*|"
    r"gestaltung|realisi\w*|umsetzung|konzept\w*|programmier\w*|"
    r"\bentwicklung|technische\w*|\btechnik\b|website (?:by|von)|"
    r"erstellt (?:von|durch)|bildnachweis\w*|bildquelle\w*|bildrechte|"
    r"\bbilder\b|\bfotos?\b|fotograf\w*|\bphotos?\b|photograph\w*|"
    r"\bgrafik\w*|illustration\w*|\bicons?\b|\bschrift\w*|\bfonts?\b|"
    r"\btexte?\b|\bseo\b|agentur|streitschlichtung|streitbeilegung|"
    r"schlichtung\w*|verbraucherstreit\w*|online-streit\w*|\bsupport\b|"
    r"\bvertrieb\w*|\bsales\b|\bmarketing\b|\bpresse\w*|\w+partner\w*|"
    r"kontaktperson\w*|bankverbindung|\biban\b|mitgliedschaft\w*|"
    r"\bverband\b|datenschutzbeauftragte\w*")
# A line without a colon is a heading about others only when it is made of
# such words alone: "Webdesign Müller" is a firm's name, not a heading.
_THIRD_WORD = (r"(?:konzept(?:ion)?|design|webdesign|gestaltung|realisierung|"
               r"umsetzung|programmierung|entwicklung|hosting|seo|texte?|"
               r"fotos?|fotografie|bilder|bildnachweise?|bildquellen?|"
               r"bildrechte|grafik(?:en)?|illustrationen?|icons?)")
_THIRD_HEADING = re.compile(
    _THIRD_WORD + r"(?:\s*(?:,|&|und|/|\+)\s*" + _THIRD_WORD + r")*|"
    r"technische umsetzung|(?:eu-)?streitschlichtung|"
    r"(?:online-)?streitbeilegung|verbraucherstreitbeilegung.*|"
    r"(?:angaben zur )?(?:berufs)?haftpflichtversicherung|versicherung|"
    r"(?:zustaendige )?(?:aufsichtsbehoerde|kammer)|berufsbezeichnung.*|"
    r"berufsrechtliche regelungen|datenschutzbeauftragte[rn]?|"
    r"bankverbindung|mitgliedschaften?|"
    r"(?:website|webseite|homepage) (?:by|von|erstellt).*|"
    r"erstellt (?:von|durch).*")
_PROVIDER = re.compile(
    r"impressum|imprint|angaben gem\w*.*|informationen gem\w*.*|"
    r"pflichtangaben.*|anbieter\w*|anbieterkennzeichnung|betreiber\w*.*|"
    r"anschrift|adresse|postanschrift|kontaktadresse|firmensitz|hauptsitz|"
    r"geschaeftssitz|sitz.*|firma|firmenname|unternehmen|"
    r"name und anschrift.*|legal notice|site notice")
_CONTACT = re.compile(
    r"kontakt\w*|tel\.?|telefon\w*|fon|phone|telephone|fax|telefax|"
    r"e-?mail|mail|internet|web|webseite|website|homepage|mobil\w*|handy|"
    r"erreichbarkeit|so erreichen sie uns|contact")
_REGISTER = re.compile(r".*(?:register\w*|eintrag\w*|eingetragen\w*|"
                       r"amtsgericht|\bhr[ab]\b).*")
_TAX = re.compile(r".*(?:umsatzsteuer\w*|\bust\w*|steuer\w*|\bvat\b|"
                  r"wirtschafts-?id\w*|finanzamt).*")
_LABEL = re.compile(r"^([^:]{1,90}?)\s*:\s*(.*)$")


def _kind(label, is_label=True) -> Optional[str]:
    """The kind of part a label ("Kontakt:") or a heading line starts."""
    flat = re.sub(r"\([^)]*\)", " ", _fold(label))
    flat = " ".join(flat.split()).strip(" .:-–*#")
    if not flat:
        return None
    if _CUT.fullmatch(flat):
        return "cut"
    written = _tidy(label).rstrip(" :")
    found = _ROLE.match(written + ":")
    if found and not (written + ":")[found.end():].strip(" .:-–"):
        return "role"
    if (_THIRD.search(flat) if is_label else _THIRD_HEADING.fullmatch(flat)):
        return "third"
    if _PROVIDER.fullmatch(flat):
        return "provider"
    if _CONTACT.fullmatch(flat):
        return "contact"
    if _REGISTER.fullmatch(flat):
        return "register"
    if _TAX.fullmatch(flat):
        return "tax"
    return None


@dataclass(frozen=True)
class _Line:
    index: int
    text: str
    value: str             # the text after its label, or the whole line
    kind: Optional[str]    # the kind of its own label or heading
    section: str           # the kind of the part it stands in
    heading: bool          # a label without a value
    opened_by: int         # the line that opened its part


def _label(text) -> tuple[Optional[str], str]:
    found = _LABEL.match(text)
    if not found:
        return None, text
    label, value = found.group(1), found.group(2)
    if (value.startswith("//") or "@" in label
            or (re.search(r"\d", label) and "§" not in label)):
        return None, text
    return label, value


def _lines(texts) -> list[_Line]:
    out, section, opened_by = [], "top", 0
    for index, text in enumerate(texts):
        label, value = _label(text)
        kind = _kind(label) if label is not None else None
        if label is None and len(text) <= 80:
            kind = _kind(text, is_label=False)
            if kind is not None:
                value = ""
        heading = kind is not None and not value.strip()
        if label is not None and kind is None:
            kind = "other"
        if kind is not None:
            section, opened_by = kind, index
        out.append(_Line(index, text, value, kind, section, heading,
                         opened_by))
    return out


# ------------------------------------------------------------------ names

_UPPER_START = re.compile(r"^[^\W\d_]")
_PARTICLES = frozenset({
    "von", "van", "de", "der", "den", "zu", "zum", "zur", "vom", "di", "da",
    "del", "della", "la", "le", "ten", "ter", "op", "dos", "das", "du", "el",
    "al", "y", "bin", "ibn", "af", "av"})
_SALUTATIONS = frozenset({
    "herr", "herrn", "frau", "hr", "fr", "mr", "mrs", "ms", "den", "die",
    "der", "das", "dem", "ihren", "ihre", "ihrem", "seinen", "seine",
    "seinem", "unseren", "unsere", "unser"})
# Words that make a "name" a firm (the old chain's FIRMEN_WOERTER of
# pipeline/sources/impressum.py, and more).
_FIRM_WORDS = frozenset({
    "gmbh", "mbh", "ag", "kg", "ug", "gbr", "ohg", "e.k.", "ek", "co", "co.",
    "&", "und", "holding", "verwaltungs", "verwaltungsgesellschaft",
    "systemhaus", "service", "services", "solutions", "immobilien",
    "group", "gruppe", "consulting", "partner", "team",
    "kgaa", "se", "partg", "mbb", "ev", "e.v.", "eg", "ltd", "limited",
    "inc", "gesellschaft", "haftungsbeschraenkt", "beteiligungs",
    "beteiligung", "verwaltung", "management", "it", "edv", "software",
    "systeme", "systems", "system", "technik", "technologies",
    "technology", "technologie", "computer", "computers", "digital",
    "media", "medien", "agentur", "agency", "studio", "werbung",
    "marketing", "beratung", "berater", "netzwerk", "network", "networks",
    "data", "daten", "online", "web", "design", "stiftung", "verein",
    "institut", "zentrum", "center", "centre", "praxis", "kanzlei", "buero",
    "shop", "store", "handel", "vertrieb", "logistik", "elektro",
    "elektronik", "telekommunikation", "kommunikation", "informatik",
    "informationstechnik", "datentechnik", "netze", "cloud", "security",
    "sicherheit", "support", "hosting", "international", "deutschland",
    "germany", "europe", "firma", "unternehmen", "company", "projekt",
    "projekte", "dienstleistungen", "dienstleistung", "manufaktur",
    "werkstatt", "labs", "lab", "consult", "kontor", "office",
    "entwicklung", "betreuung", "loesungen", "solution", "dienste",
    "dienst"})
# A word that ends in one of the longer firm words is a firm's word too:
# "Webdesign", "Computerservice", "Netzwerktechnik".
_FIRM_ENDINGS = tuple(sorted(word for word in _FIRM_WORDS
                             if len(word) >= 5 and word.isalpha()))
# Words of an Impressum that are never part of a person's name.
_NOT_NAME_WORDS = frozenset({
    "impressum", "angaben", "anschrift", "adresse", "kontakt", "telefon",
    "telefax", "fax", "email", "e-mail", "mail", "internet", "website",
    "webseite", "homepage", "sitz", "registergericht", "amtsgericht",
    "handelsregister", "registernummer", "umsatzsteuer", "steuernummer",
    "inhalt", "inhalte", "haftung", "datenschutz", "geschaeftsfuehrer",
    "geschaeftsfuehrerin", "geschaeftsfuehrung", "vorstand", "inhaber",
    "inhaberin", "gesellschafter", "verantwortlich", "vertreten",
    "strasse", "postfach", "gemaess", "nach", "abs", "absatz", "rstv",
    "mstv", "tmg", "ddg", "hrb", "hra", "bank", "iban", "bic", "konto",
    "copyright", "rechte", "hinweis", "hinweise", "streitschlichtung",
    "plattform", "verbraucher", "stand", "seite", "home", "startseite",
    "suche", "login", "sprache", "english", "deutsch", "montag", "dienstag",
    "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "uhr",
    "oeffnungszeiten", "januar", "februar", "maerz", "april", "mai", "juni",
    "juli", "august", "september", "oktober", "november", "dezember",
    "herausgeber", "anbieter", "diensteanbieter", "betreiber", "redaktion",
    "prokurist", "prokuristin", "partnerin"})
_TEMPLATES = frozenset({
    "max mustermann", "erika mustermann", "erika musterfrau",
    "maria musterfrau", "hans mustermann", "martina mustermann",
    "john doe", "jane doe", "vorname nachname", "firstname lastname"})
_STREET_WORD = re.compile(r"(?:stra(?:ß|ss)e|str\.|allee|gasse|chaussee|"
                          r"platz)$", re.I)
_DEGREE = re.compile(r"^\((?:FH|TU|TH|Univ\.?|BA|DH|HS)\)$", re.I)


def _is_title(word) -> bool:
    if _DEGREE.match(word) or clean.is_title(word):
        return True
    return bool("." in word and re.match(r"^(?:Dipl|Dr|Prof|Mag)\b", word,
                                         re.I))


def _initial(word) -> bool:
    return bool(re.fullmatch(r"[^\W\d_]\.(?:-[^\W\d_]\.)*", word))


def _name_word(word) -> bool:
    for part in word.split("-"):
        core = part.replace("'", "").replace("’", "")
        if not core or not core.isalpha() or not part[0].isupper():
            return False
        if core.isupper():
            if len(core) < 2:
                return False
            continue
        if sum(char.isupper() for char in core) > 2 or not (
                part[1].islower() or part[1] in "'’"):
            return False
    return not _STREET_WORD.search(word)


@dataclass(frozen=True)
class Name:
    full_name: str
    name_key: str
    first_name: str
    last_name: str
    title: Optional[str]


def _person(chunk) -> tuple[Optional[Name], Optional[str]]:
    """The person's name in one piece of text, or why it is none."""
    words = chunk.split()
    while words and _fold(words[0]).rstrip(".") in _SALUTATIONS:
        words.pop(0)
    titles = []
    while words and _is_title(words[0]):
        titles.append(words.pop(0))
    while words and _is_title(words[-1].rstrip(",")):
        titles.append(words.pop().rstrip(","))
    if not words:
        return None, None
    folded = [_fold(word).strip(".,") for word in words]
    parts = {part for word in folded for part in re.split(r"[-/]", word)}
    if ((set(folded) | parts) & _FIRM_WORDS
            or any(part.endswith(_FIRM_ENDINGS) for part in parts)):
        return None, A_FIRM
    if (set(folded) | parts) & _NOT_NAME_WORDS:
        return None, "not a name"
    if _initial(words[0]):
        return None, ABBREVIATED
    if words[0].casefold() in _PARTICLES or words[-1].casefold() in _PARTICLES:
        return None, "not a name"
    named = 0
    for position, word in enumerate(words):
        if word.casefold() in _PARTICLES:
            continue
        if _initial(word) and 0 < position < len(words) - 1:
            continue
        if not _name_word(word):
            return None, "not a name"
        named += 1
    if not 2 <= named <= 4:
        return None, "not a name"
    if " ".join(folded) in _TEMPLATES:
        return None, TEMPLATE
    last = len(words) - 1
    while last - 1 >= 1 and words[last - 1].casefold() in _PARTICLES:
        last -= 1
    name = " ".join(words)
    return Name(full_name=" ".join(titles + words),
                name_key=clean.name_key(name),
                first_name=" ".join(words[:last]),
                last_name=" ".join(words[last:]),
                title=" ".join(titles) or None), None


_STOP = re.compile(
    r"\d|@|https?:|www\.|(?<![\w-])(?:Tel|Telefon|Fon|Fax|Telefax|Mobil|"
    r"Handy|E-?Mail|Mail|Web|Internet|Amtsgericht|Registergericht|"
    r"Handelsregister|HR[AB]|Sitz|USt|Ust|Steuer\w*|Anschrift|Adresse)"
    r"(?![\w-])", re.I)
_NAME_SPLIT = re.compile(
    r"\s*(?:[,;/|]|\s&\s|\s\+\s|(?<!\w)und(?!\w)|(?<!\w)sowie(?!\w)|"
    r"(?<!\w)u\.(?=\s)|(?<!\w)and(?!\w))\s*", re.I)
_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_EDGE = " .:-–—\"'„“”‚‘’*()[]"


@dataclass(frozen=True)
class _Names:
    names: list
    rejected: list         # (text, reason) worth keeping
    whole: bool            # every piece before any stop was a name


def _names(value) -> _Names:
    stop = _STOP.search(value)
    text = value[:stop.start()] if stop else value
    text = _BRACKETS.sub(" ", text)
    names, rejected, whole = [], [], True
    for chunk in _NAME_SPLIT.split(text):
        chunk = chunk.strip(_EDGE)
        if not chunk:
            continue
        name, reason = _person(chunk)
        if name:
            names.append(name)
            continue
        if reason is not None or not all(_is_title(w) for w in chunk.split()):
            whole = False
        if reason in _NOTED:
            rejected.append((chunk, reason))
    return _Names(names, rejected, whole and bool(names))


# ------------------------------------------------------------- legal forms

_FORMS = (
    ("GmbH & Co. KGaA", r"\bGmbH\s*&\s*Co\.?\s*KGaA\b", re.I),
    ("GmbH & Co. KG", r"\bGmbH\s*(?:&|und)\s*Co\.?\s*KG\b", re.I),
    ("UG (haftungsbeschränkt) & Co. KG",
     r"\bUG\s*\(haftungsbeschr(?:ä|ae|a)nkt\)\s*&\s*Co\.?\s*KG\b", re.I),
    ("AG & Co. KG", r"\bAG\s*&\s*Co\.?\s*KG\b", 0),
    ("SE & Co. KG", r"\bSE\s*&\s*Co\.?\s*KG\b", 0),
    ("UG (haftungsbeschränkt)", r"\bUG\s*\(haftungsbeschr(?:ä|ae|a)nkt\)",
     re.I),
    ("gGmbH", r"\bgGmbH\b", 0),
    ("GmbH", r"\bGmbH\b|\bGesellschaft\s+mit\s+beschr(?:ä|ae|a)nkter\s+"
             r"Haftung\b|\bmbH\b", re.I),
    ("UG", r"\bUG\b", 0),
    ("KGaA", r"\bKGaA\b", 0),
    ("SE", r"\bSE\b", 0),
    ("AG", r"\bAG\b|\bAktiengesellschaft\b", 0),
    ("OHG", r"\bOHG\b|\boHG\b", 0),
    ("KG", r"\bKG\b|\bKommanditgesellschaft\b", 0),
    ("PartG mbB", r"\bPartG\s*mbB\b|\bPartnerschaftsgesellschaft\s+mbB\b",
     re.I),
    ("PartG", r"\bPartG\b|\bPartnerschaftsgesellschaft\b", re.I),
    ("GbR", r"\bGbR\b|\bGesellschaft\s+b(?:ü|ue|u)rgerlichen\s+Rechts\b",
     re.I),
    ("eG", r"\beG\b", 0),
    ("e.V.", r"\be\.\s?V\.", 0),
    ("e.K.", r"\be\.\s?K(?:fm|fr|ffr)?\.?(?!\w)|\beK\b|"
             r"\beingetragene[rn]?\s+Kauf(?:mann|frau)\b", 0),
    ("Ltd.", r"\bLtd\b\.?|\bLimited\b", re.I),
    ("Inc.", r"\bInc\b\.?", 0),
)
_FORM_PATTERNS = tuple((name, re.compile(pattern, flags))
                       for name, pattern, flags in _FORMS)
# Forms where the partners themselves lead the firm.
_PARTNERS_LEAD = frozenset({"GbR", "PartG", "PartG mbB", "OHG"})
_ONE_PERSON = frozenset({None, "e.K."})
# Where a line stops being a firm's name.
_NOT_FIRM = re.compile(
    r"©|\(c\)|copyright|alle rechte|amtsgericht|registergericht|"
    r"handelsregister|\bHR[AB]\b|registernummer|\bust|umsatzsteuer|"
    r"steuernummer|vertreten|geschäftsführ|geschaeftsfuehr|gesellschafter|"
    r"komplementär|komplementaer|persönlich haft|inhaber|verantwortlich|"
    r"versicher|kammer|hosting|webdesign|realisiert|erstellt|datenschutz|"
    r"eingetragen|ein unternehmen der|eine marke der|tochter|mitglied|"
    r"partner (?:von|der|des)|im auftrag", re.I)
_NAME_PREFIX = re.compile(
    r"^(?:Impressum|Imprint|Firma|Firmenname|Unternehmen|Anbieter|"
    r"Diensteanbieter|Dienstanbieter|Herausgeber|Betreiber|Name|Anschrift|"
    r"Company)\s*[:|–\-]?\s*", re.I)
_LEADING_FIRM = re.compile(r"verwaltung|beteiligung|komplementär|"
                           r"komplementaer|holding", re.I)


def legal_form(text) -> Optional[str]:
    for name, pattern in _FORM_PATTERNS:
        if pattern.search(text or ""):
            return name
    return None


# Small words a firm's name may hold ("Gesellschaft für Informatik mbH");
# more small words than one make it a sentence, not a name.
_NAME_SMALL_WORDS = frozenset({
    "und", "für", "fuer", "der", "die", "das", "des", "dem", "den", "von",
    "vom", "zu", "zur", "zum", "am", "an", "im", "in", "auf", "aus", "bei",
    "mit", "co", "co.", "mbh", "mbb", "e.k.", "e.v.", "eg", "gmbh", "ggmbh",
    "e.", "k.", "v.", "&", "+", "-", "–"})


def _firm(text) -> Optional[tuple[str, str]]:
    """(legal name, legal form) when the line names a firm."""
    cut = _NOT_FIRM.search(text)
    head = text[:cut.start()] if cut else text
    head = _NAME_PREFIX.sub("", head.strip())
    for name, pattern in _FORM_PATTERNS:
        found = pattern.search(head)
        if found:
            legal_name = head[:found.end()].strip(" ,;:-–")
            words = legal_name.split()
            small = [word for word in words if word[:1].islower()
                     and word.casefold() not in _NAME_SMALL_WORDS]
            if (len(legal_name) > 150 or len(words) > 10 or len(small) > 1
                    or not legal_name[:found.start()].strip(" ,;:-–")):
                return None
            return legal_name, name
    return None


def _firm_key(name) -> str:
    folded = _fold(name)
    for name_of_form, pattern in _FORM_PATTERNS:
        folded = pattern.sub(" ", folded)
    words = re.findall(r"[a-z0-9]+", folded)
    return " ".join(w for w in words if w not in {"gmbh", "co", "kg", "mbh",
                                                  "ug", "ag"})


# ----------------------------------------------------- register, address

_REGISTER_NUMBER = re.compile(
    r"(?<![\w-])(HRB|HRA|GnR|GsR|PR|VR)\s*(?:Nr\.?|Nummer)?\s*[:.\-]?\s*"
    r"(\d{1,7}(?:\s?[A-Z]{1,2}\b)?)(?![\d-])")
_REGISTER_CONTEXT = re.compile(r"regist|amtsgericht|eingetragen|\bHR[AB]\b",
                               re.I)
_COURT = re.compile(
    r"(?:Amtsgericht(?:s|es)?|Registergericht|(?<![\w-])AG(?![\w-]))\.?\s*"
    r"(?:[:,]\s*)?(?:(?:Amtsgericht|AG)\s+)?"
    r"(?P<city>[A-ZÄÖÜ][\wäöüß.\-]*(?:\s*\([A-ZÄÖÜ][\wäöüß.\- ]*\)|"
    r"\s+(?:am|an\s+der|im|in\s+der|ob\s+der|vor\s+der)\s+"
    r"[A-ZÄÖÜ][\wäöüß.\-]*|\s+(?!(?:HR[AB]|GnR|PR|VR|Nr|Nummer|Unter|"
    r"Register\w*|Handels\w*|Sitz|USt\w*|Ust\w*|Steuer\w*|Gesch\w*|"
    r"Vertret\w*|Inhaber\w*|Tel\w*|Fax|E-Mail|Mail|Vorstand|Aufsicht\w*|"
    r"Umsatz\w*|Eingetragen\w*)\b)[A-ZÄÖÜ][\wäöüß\-]*){0,2})")
_POSTCODE = re.compile(r"(?<![\w-])(?:D\s?-\s?|DE\s?-\s?)?(\d{5})(?!\d)\s+"
                       r"(?=[^\W\d_])")
_NOT_POSTCODE = re.compile(
    r"(?:HR[AB]|GnR|PR|VR|Nr\.?|Nummer|IdNr\.?|\bID|Steuernummer|Konto|BLZ|"
    r"IBAN)\s*[:.]?\s*$", re.I)
_CITY_END = re.compile(r"[,;]|\s(?:Tel|Telefon|Fon|Fax|E-?Mail|Phone|www\.|"
                       r"Deutschland|Germany)\b", re.I)
_STREET = re.compile(r"^(?:[^\W\d_][^\d]{1,60}?)\s?\d{1,4}\s?[a-zA-Z]?"
                     r"(?:\s?[-–/]\s?\d{1,4}\s?[a-zA-Z]?)?$")


def _address(line) -> Optional[tuple[Optional[str], str, str]]:
    """(street, postcode, city) of a line with a German postcode."""
    for found in _POSTCODE.finditer(line):
        before = line[:found.start()]
        if _NOT_POSTCODE.search(before):
            continue
        rest = line[found.end():]
        end = _CITY_END.search(rest)
        city = (rest[:end.start()] if end else rest).strip(" .,-–")
        if not city or len(city) > 50:
            continue
        street = before.rstrip(" ,;-–").split(",")[-1].strip()
        return (street if _STREET.match(street) else None), found.group(1), city
    return None


# ----------------------------------------------------------- phones, mails

_PHONE_LABEL = re.compile(
    r"(?<![\w-])(?:Tel(?:efon)?|Fon|Phone|Telephone|Mobil(?:telefon|funk)?|"
    r"Mobile|Handy|Hotline|Zentrale|Rufnummer|T(?=\s*:))\.?\s*"
    r"(?:\([^)]{0,20}\))?\s*[:.]?", re.I)
_FAX_LABEL = re.compile(r"(?<![\w-])(?:Fax|Telefax|Faxnummer|F(?=\s*:))\.?"
                        r"\s*[:.]?", re.I)
_MAIL_LABEL = re.compile(r"(?<![\w-])E-?Mail|(?<![\w-])Mail(?![\w-])", re.I)
_PHONE = re.compile(r"(?:\+|00)?\s?\(?\d[\d\s()/.\-–‐]{4,28}\d")
_DATE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{2,4}$")
_AT = re.compile(r"\s*(?:\[at\]|\(at\)|\{at\}|\[ät\]|\(ät\)|\[@\]|\(@\)|"
                 r"\s@\s)\s*", re.I)
_DOT = re.compile(r"\s*(?:\[dot\]|\(dot\)|\{dot\}|\[punkt\]|\(punkt\))\s*",
                  re.I)
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,24}"
                    r"(?![\w-])")
# Mailboxes of a firm, not of a person: the old chain's list
# (pipeline/campaign_eligibility.py, GENERIC_LOCALPARTS), and more.
GENERIC = frozenset({
    "info", "contact", "kontakt", "office", "buero", "büro", "sales",
    "vertrieb", "hello", "hallo", "hi", "support", "hilfe", "service",
    "mail", "email", "post", "team", "admin", "webmaster", "marketing",
    "presse", "press", "jobs", "karriere", "bewerbung", "buchhaltung",
    "rechnung", "invoice", "billing", "noreply", "no-reply",
    "newsletter", "anfrage", "kundenservice", "zentrale", "empfang",
    "impressum",
    "datenschutz", "privacy", "dsb", "career", "careers", "job",
    "bewerbungen", "ausbildung", "personal", "hr", "verwaltung",
    "rezeption", "auftrag", "auftraege", "bestellung", "bestellungen",
    "order", "orders", "shop", "kundendienst", "hotline", "helpdesk",
    "servicedesk", "service-desk", "abuse", "postmaster", "hostmaster",
    "security", "it", "edv", "technik", "sekretariat", "assistenz",
    "geschaeftsfuehrung", "geschäftsführung", "gf", "management",
    "leitung", "vorstand", "kanzlei", "praxis", "termin", "termine",
    "anfragen", "angebot", "angebote", "projekt", "projekte", "events",
    "feedback", "redaktion", "web", "website", "online", "inbox",
    "mailbox", "office-de", "info-de", "contact-de"})
_PRIVATE = re.compile(r"privat", re.I)


def _deobfuscate(text) -> str:
    return _DOT.sub(".", _AT.sub("@", text or ""))


def is_generic(local) -> bool:
    """A firm's mailbox: 'info', also 'info.hannover' or 'service24'."""
    local = (local or "").casefold()
    if local in GENERIC:
        return True
    return any(len(word) >= 4 and re.fullmatch(
        re.escape(word) + r"(?:[._-]\w+|\d+)", local) for word in GENERIC)


# ------------------------------------------------------------------ result

@dataclass(frozen=True)
class Found:
    """One value and the line of the page it was read from."""
    value: str
    line: int
    text: str


@dataclass(frozen=True)
class Person:
    full_name: str
    name_key: str
    first_name: str
    last_name: str
    title: Optional[str]
    role: str              # as the page writes it; "" when it writes none
    group: str
    how: str
    line: int
    text: str
    # The language model's opinion (step 5): "person", "not_person", or None
    # when it was not asked or saw nothing.
    nlp: Optional[str] = None


@dataclass(frozen=True)
class Mail:
    address: str
    kind: str              # personal | generic
    person_key: Optional[str]   # the head it belongs to, when it is clear
    pattern: Optional[str]
    same_domain: Optional[bool]
    line: int
    text: str


@dataclass(frozen=True)
class LeftOut:
    name: str
    role: str
    reason: str
    line: int


@dataclass
class Reading:
    legal_name: Optional[Found] = None
    legal_form: Optional[str] = None
    register_court: Optional[Found] = None
    register_number: Optional[Found] = None
    street: Optional[Found] = None
    postcode: Optional[Found] = None
    city: Optional[Found] = None
    phones: list = field(default_factory=list)
    emails: list = field(default_factory=list)
    persons: list = field(default_factory=list)
    left_out: list = field(default_factory=list)
    unsure: list = field(default_factory=list)
    lines: int = 0
    rules_version: str = RULES_VERSION
    address_by: Optional[str] = None     # rules | libpostal
    nlp_version: Optional[str] = None    # spaCy and libpostal, when asked

    @property
    def sure(self) -> bool:
        return not self.unsure

    def raw(self) -> dict:
        """Everything, as JSON can hold it."""
        return asdict(self)


def _shown(text) -> str:
    return text if len(text) <= 300 else text[:297] + "..."


# ---------------------------------------------------------------- reading

def _start_mark(line) -> bool:
    """A line that shows the legal part has begun."""
    return bool(line.kind == "provider" or "§" in line.text
                or _firm(line.text) or _address(line.text)
                or re.search(r"\bHR[AB]\s*\d", line.text))


class _Reader:
    def __init__(self, texts, tel_keys, domain, entities=None, split=None):
        self.lines = _lines(texts)
        self.tel_keys = tel_keys
        self.domain = clean.domain(domain) if domain else None
        self.entities = entities
        self.split = split
        self.reading = Reading(lines=len(texts))
        self.found = []        # (Name, role, how, line, text)
        self.content = []      # (Name, role, line, text)
        self.unsure = []

    # where the legal part starts and ends
    def _bounds(self):
        """The first line of the legal part, and the line where it ends: a
        heading such as "Haftung für Inhalte". A menu's "Datenschutz" above
        the Impressum ends nothing: the part must have shown two of its
        marks first (provider, firm, address, register, a role)."""
        start = next((line.index for line in self.lines
                      if _start_mark(line)), None)
        if start is None:
            return None, len(self.lines)
        marks = 0
        for line in self.lines[start:]:
            if line.kind == "cut" and line.heading and marks >= 2:
                return start, line.index
            if _start_mark(line) or _role_matches(line.text):
                marks += 1
        return start, len(self.lines)

    def read(self) -> Reading:
        start, end = self._bounds()
        if start is None:
            self.unsure.append(NOT_IMPRESSUM)
            start = 0
        self.part = [line for line in self.lines[start:end]
                     if line.section != "third"]
        if sum(len(line.text) for line in self.part) < 80:
            self.unsure.append(SHORT)
        self._address()
        if self.address_at is None and self.split is not None:
            self._split_address()
        self._firms()
        self._register()
        self._persons()
        self._decide()
        if self.entities is not None:
            self._second_opinion()
        self._phones()
        self._mails()
        self.reading.unsure = list(dict.fromkeys(self.unsure))
        return self.reading

    def _firms(self):
        """The firm's legal name: the firm named in the provider part or
        just above the address, else the first one named."""
        keys, chosen = {}, None
        for position, line in enumerate(self.part):
            found = _firm(line.text)
            if not found:
                continue
            near = (self.address_at is not None
                    and 0 <= self.address_at - position <= 4)
            if chosen is None or (not chosen[2] and (
                    near or line.section == "provider")):
                chosen = (found, line, near or line.section == "provider")
            # The firm right under "Persönlich haftende Gesellschafterin:"
            # or "Vertreten durch:" is the general partner, not a second firm.
            opener = self.lines[line.opened_by]
            if (line.section == "role" and opener.heading
                    and line.index - opener.index <= 2) or (
                    _LEADING_FIRM.search(found[0])):
                continue
            keys.setdefault(_firm_key(found[0]), line.index)
        if chosen:
            (legal_name, form), line, _ = chosen
            self.reading.legal_name = Found(legal_name, line.index,
                                            _shown(line.text))
            self.reading.legal_form = form
        if len(keys) > 1:
            self.unsure.append(SEVERAL_FIRMS)

    def _class(self):
        return firm_class(self.reading)

    def _register(self):
        for position, line in enumerate(self.part):
            for found in _REGISTER_NUMBER.finditer(line.text):
                kind = found.group(1)
                if kind not in ("HRB", "HRA") and not (
                        line.section == "register"
                        or _REGISTER_CONTEXT.search(line.text)):
                    continue
                number = f"{kind} {found.group(2)}"
                self.reading.register_number = Found(number, line.index,
                                                     _shown(line.text))
                near = self.part[max(0, position - 2):position + 3]
                for other in sorted(near, key=lambda l: abs(
                        l.index - line.index)):
                    if other.section not in ("register", "top", "provider",
                                             "other") and other is not line:
                        continue
                    court = _court(other.text)
                    if court:
                        self.reading.register_court = Found(
                            court, other.index, _shown(other.text))
                        break
                return

    def _address(self):
        for position, line in enumerate(self.part):
            if line.section in ("register", "tax"):
                continue
            found = _address(line.text)
            if not found:
                continue
            street, postcode, city = found
            shown = _shown(line.text)
            if street is None and position > 0:
                above = self.part[position - 1]
                if (above.index == line.index - 1 and _STREET.match(
                        above.text) and not above.text.lower().startswith(
                        "postfach") and not _firm(above.text)):
                    street = above.text
            self.reading.postcode = Found(postcode, line.index, shown)
            self.reading.city = Found(city, line.index, shown)
            if street:
                self.reading.street = Found(street, line.index, shown)
            self.reading.address_by = "rules"
            self.address_at = position
            return
        self.address_at = None

    def _split_address(self):
        """The address the rules could not split, split by the helper: the
        first line with five digits that are no register number, read
        together with the line above it when that one holds the street."""
        for position, line in enumerate(self.part):
            if line.section in ("register", "tax", "contact"):
                continue
            codes = [found for found in re.finditer(r"(?<!\d)\d{5}(?!\d)",
                                                    line.text)
                     if not _NOT_POSTCODE.search(line.text[:found.start()])]
            if not codes:
                continue
            text = line.text
            above = self.part[position - 1] if position else None
            if (above is not None and above.index == line.index - 1
                    and _STREET.match(above.text) and not _firm(above.text)):
                text = f"{above.text}, {line.text}"
            found = self.split(text)
            if not found:
                continue
            street, postcode, city = found
            if postcode not in {code.group(0) for code in codes} or not city:
                continue
            shown = _shown(text)
            self.reading.postcode = Found(postcode, line.index, shown)
            self.reading.city = Found(city, line.index, shown)
            if street:
                self.reading.street = Found(street, line.index, shown)
            self.reading.address_by = "libpostal"
            self.address_at = position
            return

    # ---------------------------------------------------------- persons
    def _add(self, name, role, how, line):
        self.found.append((name, role, how, line.index, _shown(line.text)))

    def _note(self, rejected, role, line):
        """Names left out next to a role. On a line without a role only a
        short first name or a template name is worth keeping: a firm's
        name there is just the firm."""
        for text, reason in rejected:
            if not role and reason == A_FIRM:
                continue
            self.reading.left_out.append(LeftOut(text, role, reason,
                                                 line.index))
            if reason == TEMPLATE:
                self.unsure.append(PLACEHOLDER)

    def _persons(self):
        self.name_lines = {}     # position -> names of a line of only names
        self.given = given = set()   # positions whose names got a role
        pending = None           # the role of a heading above names
        for position, line in enumerate(self.part):
            matches = _role_matches(line.text)
            if matches:
                pending = self._role_line(position, line, matches, given)
                continue
            found = _names(line.text)
            self._note(found.rejected, "", line)
            if found.whole:
                self.name_lines[position] = found.names
                if pending is not None:
                    for name in found.names:
                        self._add(name, pending, "label_above", line)
                    given.add(position)
                    continue
            pending = None

    def _role_line(self, position, line, matches, given):
        text = line.text
        # A heading made only of a role: its names stand on the next lines,
        # or, when none follow, on the line above.
        if (len(matches) == 1 and matches[0][0] == 0
                and not text[matches[0][1]:].strip(" :.-–")):
            role = text[:matches[0][1]].strip(" :-–")
            above = self.name_lines.get(position - 1)
            below = None
            if position + 1 < len(self.part):
                nxt = self.part[position + 1]
                if not _role_matches(nxt.text):
                    below = _names(nxt.text)
                    below = below.names if below.whole else None
            if below:
                if above and position - 1 not in given:
                    self.unsure.append(ROLE_BETWEEN_NAMES)
                return role
            if above and position - 1 not in given:
                for name in above:
                    self._add(name, role, "name_above_role",
                              self.part[position - 1])
                given.add(position - 1)
                return None
            return role
        taken = []               # (name, role, how) of this line
        for number, (begin, end) in enumerate(matches):
            role = text[begin:end].strip(" :-–")
            stop = (matches[number + 1][0] if number + 1 < len(matches)
                    else len(text))
            after = _names(text[end:stop])
            self._note(after.rejected, role, line)
            if after.names:
                taken.extend((name, role, "role_line") for name in after.names)
                continue
            earlier = matches[number - 1][1] if number else 0
            before = text[earlier:begin].rstrip(" (,–-|:")
            if number == 0:
                found = _names(before)
                if found.whole:
                    taken.extend((name, role, "name_before_role")
                                 for name in found.names)
                continue
            pieces = [p for p in _NAME_SPLIT.split(_BRACKETS.sub(
                " ", before)) if p.strip(_EDGE)]
            if not pieces:
                continue
            name, _ = _person(pieces[-1].strip(_EDGE))
            if name is None:
                continue
            for index, (other, other_role, how) in enumerate(taken):
                if other.name_key == name.name_key:
                    taken[index] = (other, role, "name_before_role")
                    break
            else:
                taken.append((name, role, "name_before_role"))
        for name, role, how in taken:
            self._add(name, role, how, line)
        given.add(position)
        return None

    def _decide(self):
        form = self._class()
        heads, left_out = {}, self.reading.left_out
        rank = {group: number for number, group in enumerate(roles.GROUPS)}
        for name, role, how, index, shown in self.found:
            group = _group(role)
            flat = _fold(role)
            if group == roles.CONTENT:
                self.content.append((name, role, index, shown))
                continue
            reason = None
            if group in roles.NOT_STORED:
                reason = group
            elif group == roles.PARTNER and not re.search(
                    r"vertret|managing|komplementaer|persoenlich haft", flat):
                if form is None:
                    self.unsure.append(PARTNER_NO_FORM)
                elif form not in _PARTNERS_LEAD:
                    reason = SHAREHOLDER
            elif group not in roles.HEADS:
                reason = NOT_AT_HEAD
            if reason:
                left_out.append(LeftOut(name.full_name, role, reason, index))
                continue
            person = Person(name.full_name, name.name_key, name.first_name,
                            name.last_name, name.title, role, group, how,
                            index, shown)
            known = heads.get(name.name_key)
            if known is None or rank[group] < rank[known.group]:
                heads[name.name_key] = person
        if form is None:
            self._one_person(heads)
        else:
            for name, role, index, shown in self.content:
                if name.name_key not in heads:
                    left_out.append(LeftOut(name.full_name, role,
                                            CONTENT_AT_FIRM, index))
            if not heads:
                self.unsure.append(NO_HEAD)
        self.reading.persons = sorted(heads.values(), key=lambda p: (
            rank[p.group], p.line))

    def _one_person(self, heads):
        """A firm of one person: the provider is the owner."""
        if not heads:
            # The lines just above the address, and the two below it.
            if self.address_at is None:
                window = range(0, min(len(self.part), 8))
            else:
                window = range(max(0, self.address_at - 6),
                               min(len(self.part), self.address_at + 3))
            candidates = {}
            for position in window:
                line = self.part[position]
                if (line.section not in ("top", "provider")
                        or position in self.given):
                    continue
                for name in self.name_lines.get(position, []):
                    candidates.setdefault(name.name_key, (
                        name, "", "one_person_owner", line.index,
                        _shown(line.text)))
            for name, role, index, shown in self.content:
                if self._other_postcode(index):
                    self.unsure.append(OTHER_ADDRESS)
                candidates.setdefault(name.name_key, (
                    name, role, "content_one_person", index, shown))
            if not candidates and self.entities is not None:
                candidates = self._owners_seen(window)
            if len(candidates) == 1:
                name, role, how, index, shown = next(iter(candidates.values()))
                heads[name.name_key] = Person(
                    name.full_name, name.name_key, name.first_name,
                    name.last_name, name.title, role, roles.OWNER, how,
                    index, shown)
                return
            self.unsure.append(SEVERAL_OWNERS if candidates else NO_HEAD)
            return
        for name, role, index, shown in self.content:
            if name.name_key not in heads:
                self.reading.left_out.append(LeftOut(
                    name.full_name, role, CONTENT_BESIDES, index))

    def _owners_seen(self, window) -> dict:
        """The names the language model sees as persons on the owner's
        lines, when the rules found none there: each must pass the rules'
        check of a name (not short, not a firm, not a template)."""
        candidates = {}
        for position in window:
            line = self.part[position]
            if (line.section not in ("top", "provider")
                    or position in self.given):
                continue
            for begin, end, label in self.entities(line.text):
                if label != "PER":
                    continue
                name, _ = _person(line.text[begin:end].strip(_EDGE))
                if name is not None:
                    candidates.setdefault(name.name_key, (
                        name, "", "language_model_one_person", line.index,
                        _shown(line.text)))
        return candidates

    def _second_opinion(self):
        """The language model's opinion of every head the rules took: a
        person when it sees one on the head's line or in the name alone
        (without titles: "Dipl.-Ing." makes it see a firm); no person when
        it sees only a firm or a place there. Then the page is unsure: the
        rules may have taken a firm for a person."""
        checked = []
        for person in self.reading.persons:
            opinions = set()
            bare = " ".join(word for word in person.full_name.split()
                            if not _is_title(word)) or person.full_name
            for text in (self.lines[person.line].text, bare):
                span = _name_span(text, person.first_name, person.last_name)
                if span is None:
                    continue
                for begin, end, label in self.entities(text):
                    if begin < span[1] and end > span[0]:
                        opinions.add("person" if label == "PER"
                                     else "not_person")
            opinion = ("person" if "person" in opinions else
                       "not_person" if opinions else None)
            if opinion == "not_person":
                self.unsure.append(NOT_A_PERSON)
            checked.append(replace(person, nlp=opinion))
        self.reading.persons = checked

    def _other_postcode(self, index) -> bool:
        firm = self.reading.postcode
        if firm is None:
            return False
        for line in self.lines[index:index + 4]:
            found = _address(line.text)
            if found:
                return found[1] != firm.value
        return False

    # ----------------------------------------------------- phones, mails
    def _phones(self):
        seen = set()
        for line in self.part:
            if _PRIVATE.search(line.text):
                continue
            labels = sorted(
                [(m.start(), m.end(), "phone")
                 for m in _PHONE_LABEL.finditer(line.text)]
                + [(m.start(), m.end(), "fax")
                   for m in _FAX_LABEL.finditer(line.text)]
                + [(m.start(), m.end(), "mail")
                   for m in _MAIL_LABEL.finditer(line.text)])
            for found in _PHONE.finditer(line.text):
                number = found.group(0).strip()
                key = _phone_key(number)
                if not key or key in seen or _DATE.match(number):
                    continue
                label = None
                for begin, end, kind in labels:
                    if end <= found.start():
                        label = kind
                if label == "fax" or (label != "phone"
                                      and key not in self.tel_keys):
                    continue
                seen.add(key)
                self.reading.phones.append(Found(number, line.index,
                                                 _shown(line.text)))

    def _mails(self):
        heads = self.reading.persons
        seen = set()
        for line in self.part:
            if _PRIVATE.search(line.text):
                continue
            for found in _EMAIL.finditer(_deobfuscate(line.text)):
                address = clean.address(found.group(0).rstrip("."))
                if address is None or address in seen:
                    continue
                seen.add(address)
                local, host = address.split("@")
                same = (None if self.domain is None else
                        host == self.domain
                        or host.endswith("." + self.domain))
                if is_generic(local):
                    self.reading.emails.append(Mail(
                        address, "generic", None, None, same, line.index,
                        _shown(line.text)))
                    continue
                owner, pattern = _owner(local, heads, line.index)
                self.reading.emails.append(Mail(
                    address, "personal", owner, pattern, same, line.index,
                    _shown(line.text)))


def firm_class(reading) -> Optional[str]:
    """None: a firm of one person; else the legal form, or 'unknown' when
    the register shows a form the page does not write."""
    form = reading.legal_form
    if form not in _ONE_PERSON:
        return form
    number = reading.register_number
    if number and not number.value.startswith("HRA"):
        return "unknown"
    if number and form is None:
        return "unknown"
    return None


def judge(name_text, role, kind) -> tuple[Optional[Name], Optional[str],
                                          Optional[str]]:
    """The rules' checks of a head, for a name another reader found (the
    AI, step 6): the name must be a person's, written out; the role one of
    the head's (AGENTS.md, 26.11.2026). kind: firm_class() of the page.
    Returns (name, group, None) when the person is taken, else
    (name or None, None, the reason)."""
    name, why = _person(name_text)
    if name is None:
        return None, None, why or A_FIRM
    one_person = kind is None
    if not role:
        return (name, roles.OWNER, None) if one_person else (
            name, None, NOT_AT_HEAD)
    group = _group(role)
    if group == roles.CONTENT:
        return (name, roles.OWNER, None) if one_person else (
            name, None, CONTENT_AT_FIRM)
    if group in roles.NOT_STORED:
        return name, None, group
    if group == roles.PARTNER:
        if not re.search(r"vertret|managing|komplementaer|persoenlich haft",
                         _fold(role)) and kind not in _PARTNERS_LEAD:
            return name, None, SHAREHOLDER
    elif group not in roles.HEADS:
        return name, None, NOT_AT_HEAD
    return name, group, None


def assign_mails(mails, heads) -> list:
    """The personal addresses given again to the heads they clearly belong
    to: for heads another reader found (step 6)."""
    given = []
    for mail in mails:
        if mail.kind == "personal":
            owner, pattern = _owner(mail.address.split("@")[0], heads,
                                    mail.line)
            mail = replace(mail, person_key=owner, pattern=pattern)
        given.append(mail)
    return given


def fold(text) -> str:
    """Small letters, umlauts written out (ä ae, ß ss), single spaces: to
    compare names written in two ways ("Jörg Weiß", "Joerg Weiss")."""
    return _fold(text)


def _name_span(text, first, last) -> Optional[tuple[int, int]]:
    """Where a person's name stands in a text: the last name with the first
    name before it ("Weiß IT-Service, Inhaber Jörg Weiß": the second Weiß).
    None when the last name is not there as written."""
    spans = []
    for found in re.finditer(re.escape(last), text):
        begin = text.rfind(first, max(0, found.start() - 60), found.start())
        spans.append((begin if begin >= 0 else found.start(), found.end(),
                      begin >= 0))
    if not spans:
        return None
    begin, end, _ = ([span for span in spans if span[2]] or spans)[0]
    return begin, end


def _role_matches(text) -> list[tuple[int, int]]:
    """The roles of one line, neighbours joined ("Inhaber und
    Geschäftsführer")."""
    joined = []
    for found in _ROLE.finditer(text):
        begin, end = found.span()
        if joined and _ROLE_JOIN.match(text[joined[-1][1]:begin]):
            joined[-1] = (joined[-1][0], end)
        else:
            joined.append((begin, end))
    return joined


def _group(role) -> str:
    flat = _fold(role)
    if "komplementaer" in flat or "persoenlich haftend" in flat:
        return roles.PARTNER
    if re.search(r"v\.\s?i\.\s?s\.\s?d\.\s?p", flat) or (
            "diensteanbieter" in flat):
        return roles.CONTENT
    if re.search(r"datenschutz", flat):
        return roles.CONTACT
    return roles.role_group(role)


def _court(text) -> Optional[str]:
    if not _REGISTER_CONTEXT.search(text):
        return None
    found = _COURT.search(text)
    if not found:
        return None
    city = " ".join(found.group("city").split()).rstrip(".,")
    return f"Amtsgericht {city}"


def _owner(local, heads, line) -> tuple[Optional[str], Optional[str]]:
    """The head an address clearly belongs to, and its pattern."""
    matched = []
    for person in heads:
        found = email_format.detect(person.first_name, person.last_name,
                                    local)
        if found and found[0] != "fl":
            matched.append((person, found[0]))
    if len(matched) != 1:
        return None, None
    person, pattern = matched[0]
    if pattern in ("first", "last") and len(heads) > 1 and person.line != line:
        return None, None
    return person.name_key, pattern


def read(html, domain=None, *, entities=None, split=None) -> Reading:
    """What the rules read on one Impressum page. entities and split: the
    helpers of step 5 (see above), when they are there."""
    texts, tel_keys = _page(html)
    return _Reader(texts, tel_keys, domain, entities, split).read()


def visible_text(html) -> str:
    """The text a person sees on the page, line by line: little of it means
    the page is written by JavaScript (the live visit, step 3)."""
    texts, _ = _page(html)
    return "\n".join(texts)


def page_addresses(html) -> list[str]:
    """Every address of the whole visible page, also the hidden and the
    linked ones, each once, in their order - none from a line marked
    private. For pages that are no Impressum (phase 6, the home pages,
    21.12.2026): read() looks at the legal part only."""
    texts, _ = _page(html)
    found = []
    for line in texts:
        if _PRIVATE.search(line):
            continue
        for match in _EMAIL.finditer(_deobfuscate(line)):
            address = clean.address(match.group(0).rstrip("."))
            if address and address not in found:
                found.append(address)
    return found


def legal_lines(html) -> list:
    """The lines of the page's legal part, for the AI (step 6): less to pay
    for than the whole page, and without what others made (web design,
    photos) - the part the rules read. Each has .index (its line on the
    page) and .text."""
    texts, _ = _page(html)
    reader = _Reader(texts, set(), None)
    start, end = reader._bounds()
    return [line for line in reader.lines[start or 0:end]
            if line.section != "third"]


def legal_text(html) -> str:
    return "\n".join(line.text for line in legal_lines(html))


# ------------------------------------------------- a head another found

_WORD_SPLIT = re.compile(r"[\s,;:()\[\]|/]+")
_QUOTES = "\"'„“”‚‘’*"
_ROLE_PARTS = re.compile(r"\s*(?:/|&|,|\bund\b|\bsowie\b|\bbzw\b\.?)\s*")


def _words(text) -> list[tuple[str, str]]:
    """The words of a line: (as written, folded for comparing)."""
    found = []
    for piece in _WORD_SPLIT.split(text):
        word = piece.strip(_QUOTES)
        if word.strip(".-–"):
            found.append((word, _fold(word).strip(".-–")))
    return found


def _find_name(lines, first, last):
    """Every place the page writes a name another reader gave, and how:
    (the name with the titles and the salutation before it, the line, its
    number in lines). The words are compared folded ("Joerg" is "Jörg"),
    in the order first last or last, first."""
    firsts = [_fold(word).strip(".-–") for word in first.split()]
    lasts = [_fold(word).strip(".-–") for word in last.split()]
    firsts, lasts = [w for w in firsts if w], [w for w in lasts if w]
    if not firsts or not lasts:
        return
    for number, line in enumerate(lines):
        words = _words(line.text)
        folded = [word for _, word in words]
        for turned in (False, True):
            order = lasts + firsts if turned else firsts + lasts
            for begin in range(len(words) - len(order) + 1):
                if folded[begin:begin + len(order)] != order:
                    continue
                run = [word for word, _ in words[begin:begin + len(order)]]
                if turned:
                    run = run[len(lasts):] + run[:len(lasts)]
                run[-1] = run[-1].rstrip(".")
                before = begin
                while before > 0 and begin - before < 4 and (
                        _is_title(words[before - 1][0]) or
                        words[before - 1][1] in _SALUTATIONS):
                    before -= 1
                titles = [] if turned else [
                    word for word, _ in words[before:begin]]
                yield " ".join(titles + run), line, number


def _role_near(lines, number, role) -> bool:
    """Whether the page writes the role next to the name on lines[number]:
    on its line, on one of the four lines above (a heading over a list of
    names) or on the line below. A role of several ("Inhaber und
    Geschäftsführer") must stand there whole, part by part."""
    near = " ".join(_fold(line.text)
                    for line in lines[max(0, number - 4):number + 2])
    parts = [part.strip(" .:-–") for part in _ROLE_PARTS.split(_fold(role))]
    parts = [part for part in parts if part]
    return bool(parts) and all(part in near for part in parts)


def _read_otherwise(reading, name_key) -> Optional[str]:
    """The role the rules read next to this person that is not a head's
    (Prokurist, Aufsichtsrat, contact ...), when they read no head's role
    next to them."""
    if any(person.name_key == name_key for person in reading.persons):
        return None
    for left in reading.left_out:
        if left.reason in roles.NOT_STORED:
            name, _ = _person(left.name)
            if name is not None and name.name_key == name_key:
                return left.role
    return None


def check_head(reading, lines, first, last, role, how="ai"):
    """A head another reader found (the AI, step 6), through the rules'
    checks: the page writes the name, and the role next to it (an invented
    name or role is not taken); the name is a person's, written out, not a
    firm's or a template; the role is a head's (AGENTS.md, 26.11.2026); and
    the rules did not read a role next to the person that is not a head's -
    no Prokurist becomes a head. reading: the rules' reading of the page;
    lines: its legal_lines(). Returns (Person, None) or (None, LeftOut)."""
    role = " ".join((role or "").split())
    given = " ".join(f"{first or ''} {last or ''}".split())
    places = list(_find_name(lines, first or "", last or ""))
    if not places:
        return None, LeftOut(given, role, NOT_ON_PAGE, -1)
    # The place where the role stands next to the name; the first, when
    # it stands next to none.
    written, line, number = next(
        (place for place in places
         if role and _role_near(lines, place[2], role)), places[0])
    if role and not _role_near(lines, number, role):
        return None, LeftOut(written, role, ROLE_NOT_ON_PAGE, line.index)
    name, group, reason = judge(written, role, firm_class(reading))
    if reason is None and _read_otherwise(reading, name.name_key):
        reason = OTHER_ROLE
    if reason is not None:
        return None, LeftOut(written, role, reason, line.index)
    return Person(name.full_name, name.name_key, name.first_name,
                  name.last_name, name.title, role, group, how, line.index,
                  _shown(line.text)), None
