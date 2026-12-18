"""Per-zone source report: which source brought which new companies.

Jira AP-215 (10.09.2026). Oliver's question is which source is worth its
money. For one zone this counts every company once - with the identity
rule of master.db, `(domain or name).lower()` - and says:

    which sources found it       maps, overpass, mailcom ...
    whether we had it before     from an older collection, or from a
                                 LOWER zone - the same order the final
                                 lists use (the lower zone keeps a person)

A company counts for the zone only if one of its zone records has a
postal code. OSM often has none, and its search box is the square of the
whole postal region (zone 35: 120 km radius instead of 48) - so without a
PLZ nothing proves the firm sits in the zone. Those are left out and
counted apart (Dafina, 10.09.2026; the same gate the final lists have).

Read-only: it opens the firmen.json files of the collection folders and
changes nothing.

    zone folders     laeufe/leadquellen/zona<NR>-*/firmen.json
    older ones       every other collection folder, e.g. plr-30-31

Gelbe Seiten folders are never counted: the source is out of the chain
since 04.09.2026 (AGENTS.md). Its data lives in gelbeseiten-arkiv/,
outside laeufe/; the name check here is a second brake, the same one
werkzeuge/zona32-export.py has.

Collections outside the zones count as "before". That is true for all of
them today (plr-30-31 from July, the Germany sample from 19.08.2026). A
collection made after a zone would make its overlap count as known too -
which still means "we had it from elsewhere", not "this source found it".

Per profile, with Overture (Overture plan, C4, 10.12.2026). Every count is
for one profile: its own folders of the zone, and as "before" the same
profile's folders of a lower zone (lauf_ordner.gehoert_zu). Until then
every "zona<N>-*" folder counted, so zone 30's IT numbers held the
consultants' firms too. Next to what each source found, the report says
whom it shares its firms with ("shared_with"), how many it shares with two
or more other sources, how many firms each combination of sources found,
and - from the zone's newest final list - which combination found the firm
of each final contact. No source is named in the code: Overture is one more
tag next to "maps" and "overpass", for every zone.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from pipeline.dropcontact_register import person_key
from pipeline.guthaben import verbrauch
from pipeline.lauf_ordner import gehoert_zu
from pipeline.zielgruppen import zielgruppe
from pipeline.zonen import PLZ_ORDNER, PROJEKT

_ZONE_FOLDER = re.compile(r"^zona(\d+)-")


class NoFolders(ValueError):
    """The zone has no collection folder of this profile."""


def _kennung(company: dict) -> str:
    # Same rule as master_db._kennung(): lowercase, nothing stripped.
    return (company.get("domain") or company.get("name") or "").lower()


def _companies(folder: Path) -> list:
    try:
        data = json.loads((folder / "firmen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _collection_folders(leadquellen_dir) -> list:
    root = Path(leadquellen_dir)
    if not root.exists():
        return []
    return sorted(pfad.parent for pfad in root.glob("*/firmen.json")
                  if "gelbeseiten" not in pfad.parent.name)


def _zone_folders(zone: str, leadquellen_dir, profile: str = "it") -> tuple:
    """(the zone's own collection folders of this profile, the earlier ones:
    the collections outside the zones and the same profile's folders of a
    lower zone)."""
    own, earlier = [], []
    for folder in _collection_folders(leadquellen_dir):
        match = _ZONE_FOLDER.match(folder.name)
        if match is None:
            earlier.append(folder)
        elif not gehoert_zu(folder.name, match.group(1), profile):
            continue
        elif match.group(1) == zone:
            own.append(folder)
        elif int(match.group(1)) < int(zone):
            earlier.append(folder)
    if not own:
        # A silent zero would read like "the sources found nothing".
        raise NoFolders(
            f"Zone {zone}, profile {profile}: no collection folder of this "
            f"profile with a firmen.json in {leadquellen_dir}")
    return own, earlier


def _sources_of(folders) -> dict:
    """kennung -> the source tags its records in these folders carry."""
    sources: dict = {}
    for folder in folders:
        for company in _companies(folder):
            key = _kennung(company)
            if key:
                tags = company.get("quellen") or [company.get("quelle") or "?"]
                sources.setdefault(key, set()).update(tags)
    return sources


def _combination(tags) -> str:
    """{"overture", "maps"} -> "maps+overture"."""
    return "+".join(sorted(tags))


def _confirmed(own: list) -> dict:
    """kennung -> True when one of the zone's records gives it a PLZ."""
    confirmed: dict = {}
    for folder in own:
        for company in _companies(folder):
            key = _kennung(company)
            if key:
                # Maps records carry no flag: every one of them had a PLZ
                # from the zone list. Only OSM marks a firm without one.
                confirmed[key] = (confirmed.get(key, False)
                                  or company.get("plz_bestaetigt", True)
                                  is not False)
    return confirmed


def zone_source_report(zone, leadquellen_dir=PLZ_ORDNER,
                       profile: str = "it") -> dict:
    """Count the companies of one zone and profile per source, known and new
    apart, with what the sources share and each combination of them."""
    zone = str(zone).strip()
    own, earlier = _zone_folders(zone, leadquellen_dir, profile)

    known = set()
    for folder in earlier:
        known.update(key for key in map(_kennung, _companies(folder)) if key)

    sources_of = _sources_of(own)
    confirmed = _confirmed(own)
    left_out = sum(1 for key in sources_of if not confirmed[key])
    sources_of = {key: tags for key, tags in sources_of.items()
                  if confirmed[key]}

    per_source: dict = {}
    shared_with: dict = {}
    several_others: dict = {}
    known_before = new_from_several = 0
    for key, tags in sources_of.items():
        is_new = key not in known
        known_before += not is_new
        for tag in tags:
            counts = per_source.setdefault(tag, {
                "found": 0, "only_this_source": 0, "new_only_this_source": 0})
            counts["found"] += 1
            if len(tags) == 1:
                counts["only_this_source"] += 1
                counts["new_only_this_source"] += is_new
            shared = shared_with.setdefault(tag, {})
            for other in tags - {tag}:
                shared[other] = shared.get(other, 0) + 1
            several_others[tag] = several_others.get(tag, 0) + (len(tags) > 2)
        new_from_several += is_new and len(tags) > 1

    return {
        "zone": zone,
        "profile": profile,
        "folders": [folder.name for folder in own],
        "companies": len(sources_of),
        "known_before": known_before,
        "new": len(sources_of) - known_before,
        "left_out_no_postal_code": left_out,
        "sources": dict(sorted(per_source.items())),
        # Which other sources found the same firms, per source.
        "shared_with": {tag: dict(sorted(shared.items()))
                        for tag, shared in sorted(shared_with.items())},
        # Firms of a source that two or more other sources found too.
        "with_two_or_more_others": dict(sorted(several_others.items())),
        "combinations": dict(sorted(Counter(
            _combination(tags) for tags in sources_of.values()).items())),
        "new_from_several_sources": new_from_several,
    }


def firm_sources(zone, leadquellen_dir=PLZ_ORDNER,
                 profile: str = "it") -> dict:
    """kennung -> the sources that found it in the zone ("maps+overture"),
    for every firm in the zone's folders of this profile. A firm without a
    postal code is in it too: the export shows it, so it says who found it."""
    own, _ = _zone_folders(str(zone).strip(), leadquellen_dir, profile)
    return {key: _combination(tags)
            for key, tags in _sources_of(own).items()}


def _host(value) -> str:
    """"https://www.Firma.de/kontakt" -> "firma.de". Only to find the firm of
    a list row; a firm's identity stays its kennung."""
    text = re.sub(r"^https?://", "", str(value or "").strip().lower())
    return re.sub(r"^www\.", "", text).split("/")[0].split("?")[0]


def _newest_list(zone: str, profile: str, lists_dir):
    """The newest final list "<prefix>Zona<zone>-FERTIG-<time>.xlsx" of this
    profile - never another zone's, never a merged range list."""
    from pipeline.zone_lists import zone_list_muster
    prefix = zielgruppe(profile).listen_prefix
    pattern = zone_list_muster(prefix)
    found = []
    for path in Path(lists_dir).glob(f"{prefix}Zona{zone}-FERTIG-*.xlsx"):
        match = pattern.match(path.name)
        if match and match.group(1) == zone:
            found.append((match.group(2), path.name, path))
    return max(found)[2] if found else None


def final_contacts(zone, leadquellen_dir=PLZ_ORDNER, profile: str = "it",
                   lists_dir=PROJEKT) -> dict:
    """The contacts on the zone's newest final list of this profile, each
    with the sources that found its firm in the zone.

    Read-only. A row finds its firm by the website, else by the company
    name; a row that finds none is named in "unmatched", never dropped."""
    zone = str(zone).strip()
    result = {"list": None, "contacts": [], "by_combination": {},
              "unmatched": []}
    path = _newest_list(zone, profile, lists_dir)
    if path is None:
        return result
    own, _ = _zone_folders(zone, leadquellen_dir, profile)
    sources = _sources_of(own)
    by_host: dict = {}
    by_name: dict = {}
    for folder in own:
        for company in _companies(folder):
            key = _kennung(company)
            if not key:
                continue
            for host in {_host(company.get("website")),
                         _host(company.get("domain"))} - {""}:
                by_host.setdefault(host, set()).add(key)
            name = str(company.get("name") or "").strip().lower()
            if name:
                by_name.setdefault(name, set()).add(key)

    import openpyxl
    from pipeline.zone_lists import CONTACTS
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        rows = book[CONTACTS].iter_rows(values_only=True)
        header = [str(cell or "") for cell in next(rows, ())]
        column = {name: header.index(name)
                  for name in ("Firma", "Person", "E-Mail", "Webseite")}
        counts: Counter = Counter()
        for row in rows:
            if not any(cell not in (None, "") for cell in row):
                continue
            firma = str(row[column["Firma"]] or "")
            keys = (by_host.get(_host(row[column["Webseite"]]))
                    or by_name.get(firma.strip().lower()) or set())
            tags = set().union(*(sources[key] for key in keys))
            found_by = _combination(tags)
            result["contacts"].append({
                "firma": firma, "person": str(row[column["Person"]] or ""),
                "email": str(row[column["E-Mail"]] or ""),
                "found_by": found_by})
            if found_by:
                counts[found_by] += 1
            else:
                result["unmatched"].append(firma)
    finally:
        book.close()
    result["list"] = path.name
    result["by_combination"] = dict(sorted(counts.items()))
    return result


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fehlende_quellen(leadquellen_dir, ordner_namen) -> list:
    """Welche dieser Sammel-Ordner fehlen oder haben keine firmen.json?

    Die Zonen-Werkzeuge haben ihre Quell-Ordner fest eingetragen. Faellt
    einer weg - umbenannt, geloescht, unter neuem Datum neu angelegt -,
    dann baut das Werkzeug die Liste ohne diese Quelle und sagt nichts.
    Am 09.10.2026 ist das drei Zonen auf einmal passiert: die
    OSM-Reparatur legte die Ordner der Zonen 72 und 85 unter dem neuen
    Datum an, Zone 86 zeigte auf einen Ordner ohne firmen.json. Zone 72
    verlor dadurch 16 Firmen, Zone 86 ganze 46, und beide Listen sahen
    fertig aus.
    """
    basis = Path(leadquellen_dir)
    fehlt = []
    for name in ordner_namen:
        if _read_json(basis / name / "firmen.json") is None:
            fehlt.append(name)
    return fehlt


def wiederverwendbar(ordner) -> bool:
    """Darf dieser fertige Sammel-Ordner als "schon gemacht" gelten?

    Nein, wenn eine Quelle einen Fehler gemeldet hat. Overpass antwortet
    unter Last mit 500 oder 504 und liefert dabei NULL Firmen, ohne die
    Kette zu stoppen - der Fehler landet nur in `quellen_fehler`. Der
    Ordner bleibt mit leerer firmen.json liegen, der naechste Lauf
    ueberspringt ihn, und die Zone hat fuer immer eine Quelle statt
    zwei. Nichts beschwert sich.

    Am 09.10.2026 ist das bei den ersten drei mittelgrossen Staedten
    passiert, bei allen drei beim ersten Versuch; die Zonen 72 und 85
    sind am 08.10.2026 so halb in die Sammellisten 70-79 und 80-89
    gekommen und fielen einen Tag lang niemandem auf.
    """
    ordner = Path(ordner)
    bericht = _read_json(ordner / "sammelbericht.json")
    if _read_json(ordner / "firmen.json") is None or bericht is None:
        return False
    return not (bericht.get("quellen_fehler") or {})


def zone_enrichment_report(zone, leadquellen_dir=PLZ_ORDNER,
                           daten_dir=None, profile: str = "it") -> dict:
    """From the companies of one zone down to the e-mails, with the cost.

    Jira AP-216. Until 10.09.2026 these numbers were counted by hand.

        companies            proven in the zone - same count as the
                             source report
        eligible             IT profile fits, automation check said "no"
        with_decision_maker  eligible, with a named person and a website:
                             the ones the Dropcontact step may ask about
        asked                people sent in the zone's paid Dropcontact runs
        emails_found         addresses Dropcontact built in those runs
        reused_free          addresses taken over from the register, not paid
        ai_cost_usd          every AI call of the zone (kosten.json) - also
                             for firms that fell out later: it was spent
        credits              what the paid runs cost, from the balance before
                             and after each one (pipeline.guthaben.verbrauch);
                             None when no run's cost is known
        credit_runs_unknown  paid runs whose cost cannot be told - every run
                             from before 10.09.2026, when no balance was kept
    """
    zone = str(zone).strip()
    own, _ = _zone_folders(zone, leadquellen_dir, profile)
    confirmed = _confirmed(own)

    # The same merge as werkzeuge/zona32-dropcontact.py: an empty field is
    # filled from the next source, a filled one is never overwritten.
    merged: dict = {}
    for folder in own:
        for company in _companies(folder):
            key = _kennung(company)
            if not key or not confirmed.get(key):
                continue
            if key not in merged:
                merged[key] = dict(company)
                continue
            for field, value in company.items():
                if not merged[key].get(field) and value:
                    merged[key][field] = value

    eligible = [c for c in merged.values() if c.get("profil_passt")
                and c.get("offers_automation_services") == "no"]
    with_decision_maker = [
        c for c in eligible
        if c.get("website") and (c.get("entscheider") or [{}])[0].get("vorname")
        and (c.get("entscheider") or [{}])[0].get("nachname")]

    ai_cost = sum(float((_read_json(folder / "kosten.json") or {})
                        .get("kosten_usd") or 0) for folder in own)

    asked, paid, reused, known_cost, unknown = 0, set(), set(), [], 0
    for run in sorted(Path(leadquellen_dir).glob(
            zielgruppe(profile).lauf_glob(zone, "dropcontact"))):
        request = _read_json(run / "request-id.json")
        if isinstance(request, dict):
            asked += len(request.get("gesendet_nr") or [])
            cost = verbrauch(request.get("request_id"),
                             daten_dir or PROJEKT)
            if cost is None:
                unknown += 1
            else:
                known_cost.append(cost)
        for company in _read_json(run / "ergebnisse.json") or []:
            for lead in company.get("leads") or []:
                if lead.get("email"):
                    key = person_key(lead.get("first_name"),
                                     lead.get("last_name"),
                                     company.get("website"))
                    (reused if company.get("wiederverwendet_aus")
                     else paid).add(key)

    return {
        "zone": zone,
        "companies": sum(1 for ok in confirmed.values() if ok),
        "eligible": len(eligible),
        "with_decision_maker": len(with_decision_maker),
        "asked": asked,
        "emails_found": len(paid),
        "reused_free": len(reused - paid),
        "ai_cost_usd": round(ai_cost, 4),
        "credits": sum(known_cost) if known_cost or not unknown else None,
        "credit_runs_unknown": unknown,
    }


def format_enrichment(report: dict) -> str:
    """The enrichment lines of one zone, for the terminal."""
    if report["credits"] is None:
        credits = "not recorded"
    else:
        credits = str(report["credits"])
        if report["credit_runs_unknown"]:
            credits += (f" (+ {report['credit_runs_unknown']} runs not "
                        f"recorded)")
    lines = [
        f"  enrichment: {report['eligible']} of {report['companies']} "
        f"eligible, {report['with_decision_maker']} with a named decision "
        f"maker, {report['asked']} asked at Dropcontact, "
        f"{report['emails_found']} e-mails paid for, "
        f"{report['reused_free']} reused free",
        f"  cost: AI ${report['ai_cost_usd']:.2f}, Dropcontact credits: "
        f"{credits}",
    ]
    emails = report["emails_found"] + report["reused_free"]
    if emails:
        line = f"  per e-mail: AI ${report['ai_cost_usd'] / emails:.3f}"
        if (report["credits"] is not None and not report["credit_runs_unknown"]
                and report["emails_found"]):
            line += (f", {report['credits'] / report['emails_found']:.1f} "
                     f"credits per paid e-mail")
        lines.append(line)
    return "\n".join(lines)


def format_report(report: dict) -> str:
    """The report as a few plain lines for the terminal."""
    name = zielgruppe(report.get("profile", "it")).name
    lines = [f"Zone {report['zone']} ({name}): {report['companies']} "
             f"companies - {report['new']} new, {report['known_before']} "
             f"known before"]
    for source, counts in report["sources"].items():
        lines.append(
            f"  {source:<10} found {counts['found']:>4}   "
            f"only this source {counts['only_this_source']:>4}   "
            f"of those new {counts['new_only_this_source']:>4}")
        shared = ", ".join(
            f"{other} {count}"
            for other, count in report["shared_with"].get(source, {}).items())
        lines.append(
            f"  {'':<10} also found by: {shared or 'no other source'}   "
            f"by 2+ other sources: "
            f"{report['with_two_or_more_others'].get(source, 0)}")
    lines.append(f"  new, found by several sources: "
                 f"{report['new_from_several_sources']}")
    lines.append(f"  left out - no postal code, so not proven in the zone: "
                 f"{report['left_out_no_postal_code']}")
    lines.append("  by source combination: " + (" | ".join(
        f"{combination} {count}"
        for combination, count in report["combinations"].items()) or "-"))
    return "\n".join(lines)


def format_final_contacts(result: dict) -> str:
    """Where the final contacts come from, for the terminal."""
    if result["list"] is None:
        return "  final contacts: no final list of this zone and profile yet"
    combinations = " | ".join(
        f"{combination} {count}"
        for combination, count in result["by_combination"].items()) or "-"
    lines = [f"  final contacts ({result['list']}): "
             f"{len(result['contacts'])} contacts - by sources: "
             f"{combinations}"]
    if result["unmatched"]:
        lines.append(f"  not matched to a firm of the zone: "
                     f"{len(result['unmatched'])} "
                     f"({', '.join(result['unmatched'])})")
    return "\n".join(lines)
