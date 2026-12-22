"""The pages of the Lead Engine in the team interface (phase 7, V1 and
V9-V12; 21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

- The pages read the Lead Engine's database directly; what they do lives
  in lead_engine/ (search, exclusions, export, dashboard, saved).
- They are there only where the Lead Engine is connected: with
  LEAD_ENGINE_PAGES=1 and its database settings in the .env (on the Mac).
  The server sets neither, and its container has no SQLAlchemy: nothing of
  lead_engine is imported before a page is opened.
- The role "berichte" never reaches them: web/auth.py lets it see
  /berichte only.
- No page starts a job (V10): what is missing is shown with its command.
- A page writes three things only (V12): a saved search, an exclusion added
  by hand, the record of an export. Everything else is read in a
  transaction that cannot write and gives up after 15 seconds.
- Writing a list sends nothing.
- Phase 8 (22.12.2026, docs/lead-engine-faza8-plan-2026-12-21.md, V1): the
  approvals, the uploads to Instantly and the campaigns are only shown
  here. Approving, uploading and Dafina's word for a start are given with
  werkzeuge/lead-engine-instantly.py; no page uploads or starts anything.
- Phase 9 (22.12.2026, docs/lead-engine-faza9-plan-2026-12-22.md, V6, V8,
  V9): the pages "Refresh" and "Quality", and the open alerts on top of
  the overview. The four buttons of "Refresh" - a refresh, a reading of
  Instantly, a backup, a look of the monitor - only write a request
  (run_request) with the name of who pressed them, and only the role "team"
  presses them. The next start of the schedule does the work, within 15
  minutes, and only free work: no paid step and no upload has a button.
"""
from __future__ import annotations

from datetime import datetime
import json
from math import ceil
from pathlib import Path
import threading
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from web import auth
from web.nav import lead_engine_pages_on, nav_kontext

router = APIRouter(prefix="/lead-engine")

PAGE_SIZE = 50
CONTEXT_SECONDS = 120
_LOCK = threading.Lock()

PROFILE_NAMES = {"it": "IT service providers",
                 "prozess": "Process consultants",
                 "unternehmensberater": "Management consultants"}
ROLE_NAMES = {"owner": "Owner", "ceo": "CEO",
              "managing_director": "Managing director",
              "founder": "Founder", "board": "Board", "partner": "Partner",
              "representative": "Represented by"}
REGION_MODES = (("", "All of Germany"), ("zone", "Zone"),
                ("codes", "Postcodes"), ("prefix", "Postcode prefix"),
                ("city", "City"), ("radius", "Radius around"),
                ("state", "Bundesland"), ("district", "Kreis"))
VIEWS = ("send", "impressum_only", "catch_all", "contacted", "listed",
         "prozess", "dropped", "waiting")
VIEW_NAMES = {"send": "Ready to send", "impressum_only":
              "Only by the Impressum's postcode",
              "catch_all": "Catch-all, not confirmed",
              "contacted": "Already contacted",
              "listed": "Already on a list",
              "prozess": "Kept by a Prozess list",
              "dropped": "Left out", "waiting": "Firms waiting"}
MISSING_NAMES = {"no_head": "no head found",
                 "no_name": "head without a full name",
                 "no_address": "no address yet",
                 "stale": "checked more than 90 days ago",
                 "catch_all": "catch-all domain",
                 "unchecked": "address not checked yet",
                 "not_valid": "address not valid"}
SOURCE_ORIGIN = {"published": "website", "generated": "engine",
                 "dropcontact": "Dropcontact", "history": "history"}
STEP_NAMES = {"releases": "What is new at the sources",
              "cc_index": "Common Crawl: the index of the new crawls",
              "cc_read": "Common Crawl: the firms",
              "overture": "Overture: the firms",
              "osm_download": "OSM: the newest file",
              "osm_read": "OSM: the firms",
              "impressum_fetch": "Impressum pages from the archive",
              "impressum_read": "Impressum pages read with rules (new only)",
              "companies_create": "New firms",
              "companies_merge": "Merges on strong evidence",
              "companies_proposals": "Proposals for a person",
              "home_pages": "Home pages from the archive",
              "classify_free": "The judgment, free stages only",
              "home_emails": "Addresses on the home pages",
              "mx": "Mail servers (DNS)",
              "learn": "Address formats learned",
              "candidates": "Address guesses",
              "tidy": "Old downloads taken away",
              "quality": "The month's numbers kept"}
ROUTINE_NAMES = {"backup": "Backup of the day",
                 "instantly_status": "Instantly: the campaigns (hourly)",
                 "instantly_read": "Instantly: the whole reading (daily)",
                 "recheck": "Recheck of addresses on waiting lists",
                 "monitor": "Monitor"}
REQUEST_NAMES = {"refresh": "Refresh", "instantly": "Read Instantly",
                 "backup": "Backup", "monitor": "Check"}


class _Unavailable(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.message = message
        self.status = status


# ------------------------------------------------------------ helpers

def add_filters(env) -> None:
    """The template filters of these pages (plain Python: the server's
    container loads them too)."""
    env.filters["le_time"] = _time
    env.filters["le_day"] = _day
    env.filters["le_number"] = _number
    env.filters["le_amount"] = _amount


def _moment(value):
    if isinstance(value, str) and value:
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return value if isinstance(value, datetime) else None


def _time(value) -> str:
    moment = _moment(value)
    if moment is None:
        return "—"
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return f"{moment:%d.%m.%Y %H:%M}"


def _day(value) -> str:
    moment = _moment(value)
    return f"{moment:%d.%m.%Y}" if moment else "—"


def _number(value) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value if value is not None else "—")


def _amount(value) -> str:
    """A number of the page "Quality": whole numbers with their thousands,
    shares and money with at most four places."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if round(value, 4) == 0:     # also -0.0 and -0.00001
            return "0"
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return str(value)


def engine_of(request: Request):
    """The connection to the Lead Engine's database, made once; tests set
    app.state.lead_engine themselves."""
    app = request.app
    engine = getattr(app.state, "lead_engine", None)
    if engine is not None:
        return engine
    if not lead_engine_pages_on():
        raise _Unavailable("The Lead Engine is not connected here.", 404)
    with _LOCK:
        engine = getattr(app.state, "lead_engine", None)
        if engine is None:
            try:
                from sqlalchemy import create_engine
                from lead_engine import settings
                url = settings.database_url(settings.load())
            except Exception as error:
                raise _Unavailable(
                    f"The settings of the Lead Engine's database cannot be "
                    f"read ({type(error).__name__}).") from error
            engine = create_engine(url, pool_pre_ping=True, pool_size=2,
                                   max_overflow=2)
            app.state.lead_engine = engine
    return engine


def _page(request: Request, template: str, status_code=200, **values):
    return request.app.state.templates.TemplateResponse(
        request, f"lead_engine/{template}",
        {"nutzer": auth.aktueller_nutzer(request), "nav": nav_kontext(request),
         **values}, status_code=status_code)


def _refusals() -> tuple:
    from lead_engine import (email_candidates, exclusions, export, regions,
                             saved, search)
    return (search.SearchRefused, regions.RegionRefused,
            exclusions.ExclusionsRefused, export.ExportRefused,
            saved.Refused, email_candidates.CandidatesRefused)


def _answer(request: Request, build):
    """build(), or a page that says plainly why not."""
    try:
        return build()
    except _Unavailable as error:
        return _page(request, "unavailable.html", status_code=error.status,
                     message=error.message)
    except Exception as error:
        if isinstance(error, _refusals()):
            return _page(request, "unavailable.html", status_code=400,
                         message=str(error))
        from sqlalchemy.exc import DBAPIError
        if isinstance(error, DBAPIError):
            return _page(request, "unavailable.html", status_code=503,
                         message="The Lead Engine's database did not answer "
                                 "(in time). Try again in a moment.")
        raise


def _context(request: Request, fresh=False):
    """What the exclusions read outside the Lead Engine. A page reuses it
    for two minutes; an export always reads it fresh (V7.1)."""
    from lead_engine import exclusions
    app = request.app
    now = time.monotonic()
    cached = getattr(app.state, "lead_engine_context", None)
    if not fresh and cached and now - cached[0] < CONTEXT_SECONDS:
        return cached[1]
    readers = getattr(app.state, "lead_engine_readers", None) or {}
    context = exclusions.load_context(app.state.daten_dir, **readers)
    app.state.lead_engine_context = (now, context)
    return context


def _team_only(request: Request) -> str:
    """V8: lists are written and taken away by the role "team" only."""
    name = auth.aktueller_nutzer(request)
    role = auth.rolle_von(auth.lade_nutzer(request.app.state.daten_dir), name)
    if role != "team":
        raise _Unavailable("Only the team may do this.", 403)
    return name


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------- filters

def raw_filters(params) -> dict:
    """The filters as the form sends them (query or body)."""
    mode = (params.get("region_mode") or "").strip()
    region = None
    if mode:
        region = {"mode": mode}
        if mode == "radius":
            region.update(around=params.get("around"), km=params.get("km"))
        elif mode in ("zone", "codes", "prefix", "city", "state",
                      "district"):
            region[mode] = params.get(mode)
    return {"profiles": params.getlist("profiles"), "region": region,
            "include": params.get("include") or "",
            "exclude": params.get("exclude") or "",
            "legal_forms": params.getlist("legal_forms"),
            "role_mode": params.get("role_mode") or "priority",
            "role_groups": params.getlist("role_groups"),
            "catch_all": params.get("catch_all") == "1"}


def form_values(raw) -> dict:
    """What the form shows: the filters asked, or the defaults."""
    from lead_engine.search import HEAD_ORDER
    raw = raw or {}
    region = raw.get("region") or {}

    def words(value):
        return ", ".join(value) if isinstance(value, (list, tuple)) \
            else str(value or "")
    return {"profiles": list(raw.get("profiles") or ["it"]),
            "region_mode": region.get("mode", ""),
            "region": {key: (", ".join(value) if isinstance(value, list)
                             else value) for key, value in region.items()},
            "include": words(raw.get("include")),
            "exclude": words(raw.get("exclude")),
            "legal_forms": list(raw.get("legal_forms") or []),
            "role_mode": raw.get("role_mode") or "priority",
            "role_groups": list(raw.get("role_groups") or HEAD_ORDER),
            "catch_all": bool(raw.get("catch_all"))}


def query_of(filters) -> list:
    """The filters as query pairs, for the tabs and the pages."""
    data = filters.to_json()
    pairs = [("run", "1")]
    pairs += [("profiles", key) for key in data["profiles"]]
    region = data.get("region") or {}
    if region:
        pairs.append(("region_mode", region["mode"]))
        for key, value in region.items():
            if key == "mode":
                continue
            pairs.append((key, " ".join(value) if isinstance(value, list)
                          else str(value)))
    pairs += [("include", ", ".join(data["include"])),
              ("exclude", ", ".join(data["exclude"]))]
    pairs += [("legal_forms", form) for form in data["legal_forms"]]
    pairs.append(("role_mode", data["role_mode"]))
    pairs += [("role_groups", group) for group in data["role_groups"]]
    if data["catch_all"]:
        pairs.append(("catch_all", "1"))
    return pairs


# --------------------------------------------------------------- pages

@router.get("")
def lead_engine_root():
    return RedirectResponse("/lead-engine/search", status_code=303)


@router.get("/search")
def search_page(request: Request):
    params = request.query_params

    def build():
        from lead_engine import dashboard, export, regions, saved, search
        engine = engine_of(request)
        with dashboard.reading(engine) as connection:
            choices = regions.choices(connection)
            loaded = None
            if params.get("search_id"):
                loaded = saved.one(connection, _int(params["search_id"], 0))
                if loaded is None:
                    raise _Unavailable("No such saved search.", 404)
        raw = (loaded["filters"] if loaded else
               raw_filters(params) if params.get("run") else None)
        values = {"form": form_values(raw), "choices": choices,
                  "loaded": loaded, "profile_names": PROFILE_NAMES,
                  "role_names": ROLE_NAMES, "region_modes": REGION_MODES,
                  "legal_forms": search.LEGAL_FORMS, "result": None,
                  "error": None}
        if raw is None:
            return _page(request, "search.html", **values)
        try:
            filters = search.parse_filters(raw)
        except (search.SearchRefused, regions.RegionRefused) as error:
            return _page(request, "search.html", status_code=400,
                         **{**values, "error": str(error)})
        profile = filters.profiles[0] if len(filters.profiles) == 1 \
            else None
        context = _context(request)
        try:
            with dashboard.reading(engine) as connection:
                result = search.run(connection, filters, context,
                                    profile=profile,
                                    search_id=loaded["id"] if loaded
                                    else None)
        except regions.RegionRefused as error:
            return _page(request, "search.html", status_code=400,
                         **{**values, "error": str(error)})
        view = params.get("view") if params.get("view") in VIEWS else "send"
        groups = {key: [row for row in result.rows if row.sheet == key]
                  for key in VIEWS if key not in ("dropped", "waiting")}
        groups["dropped"], groups["waiting"] = result.dropped, result.waiting
        items = groups[view]
        pages = max(1, ceil(len(items) / PAGE_SIZE))
        number = min(max(1, _int(params.get("page"), 1)), pages)
        base = query_of(filters)
        if loaded:
            base = [("search_id", str(loaded["id"]))]
        return _page(request, "search.html", **{
            **values, "result": result, "filters": filters,
            "filters_json": json.dumps(filters.to_json(),
                                       ensure_ascii=False),
            "profile": profile, "view": view, "view_names": VIEW_NAMES,
            "views": [(key, len(groups[key])) for key in VIEWS],
            "items": items[(number - 1) * PAGE_SIZE: number * PAGE_SIZE],
            "page_number": number, "pages": pages,
            "base_query": urlencode(base),
            "warnings": export.warnings(result, english=True),
            "missing_names": MISSING_NAMES,
            "origin_names": SOURCE_ORIGIN})
    return _answer(request, build)


@router.post("/searches/save")
async def save_search(request: Request):
    form = await request.form()

    def work():
        from lead_engine import dashboard, saved, search
        engine = engine_of(request)
        name = _team_only(request)
        filters = search.parse_filters(json.loads(form.get("filters")
                                                  or "{}"))
        with dashboard.writing(engine) as connection:
            found = saved.save(connection, form.get("name"), filters, name)
        return RedirectResponse(f"/lead-engine/search?search_id={found}",
                                status_code=303)
    return await run_in_threadpool(_answer, request, work)


@router.get("/searches")
def searches_page(request: Request):
    archived = request.query_params.get("archived") == "1"

    def build():
        from lead_engine import dashboard, saved
        with dashboard.reading(engine_of(request)) as connection:
            found = saved.searches(connection, archived=archived)
        return _page(request, "searches.html", searches=found,
                     archived=archived, profile_names=PROFILE_NAMES)
    return _answer(request, build)


async def _archive(request: Request, search_id: int, back: bool):
    def work():
        from lead_engine import dashboard, saved
        engine = engine_of(request)
        _team_only(request)
        with dashboard.writing(engine) as connection:
            saved.archive(connection, search_id, back=back)
        return RedirectResponse(
            "/lead-engine/searches" + ("" if back else "?archived=1"),
            status_code=303)
    return await run_in_threadpool(_answer, request, work)


@router.post("/searches/{search_id}/archive")
async def archive_search(request: Request, search_id: int):
    return await _archive(request, search_id, back=False)


@router.post("/searches/{search_id}/restore")
async def restore_search(request: Request, search_id: int):
    return await _archive(request, search_id, back=True)


@router.post("/export")
async def export_list(request: Request):
    form = await request.form()

    def work():
        from lead_engine import export, search
        engine = engine_of(request)
        name = _team_only(request)
        filters = search.parse_filters(json.loads(form.get("filters")
                                                  or "{}"))
        if len(filters.profiles) != 1:
            raise export.ExportRefused(
                "a list is of one profile: choose only one profile")
        made = export.write(
            engine, filters, _context(request, fresh=True),
            name=form.get("name"), profile=filters.profiles[0],
            folder=Path(request.app.state.daten_dir) / export.FOLDER,
            fmt=form.get("format") or "xlsx",
            search_id=_int(form.get("search_id")), created_by=name)
        return RedirectResponse(f"/lead-engine/exports?made={made['id']}",
                                status_code=303)
    return await run_in_threadpool(_answer, request, work)


@router.get("/exports")
def exports_page(request: Request):
    made = _int(request.query_params.get("made"))

    def build():
        from lead_engine import dashboard, push_status, saved
        with dashboard.reading(engine_of(request)) as connection:
            found = saved.exports(connection)
            uploads = push_status.by_export(connection)
        return _page(request, "exports.html", exports=found, made=made,
                     uploads=uploads, profile_names=PROFILE_NAMES,
                     view_names=VIEW_NAMES)
    return _answer(request, build)


@router.get("/uploads")
def uploads_page(request: Request):
    """Phase 8: the uploads to Instantly, the campaigns, Dafina's word and
    the warnings - read only."""
    def build():
        from lead_engine import dashboard, instantly_history, push_status
        with dashboard.reading(engine_of(request)) as connection:
            pushes = push_status.results(connection)
            campaigns = push_status.campaigns(connection)
            warnings = push_status.warnings(connection)
            limit = push_status.engine_limit(connection)
            read_at = instantly_history.last_read(connection)
        return _page(request, "uploads.html", pushes=pushes,
                     campaigns=campaigns, warnings=warnings, limit=limit,
                     read_at=read_at)
    return _answer(request, build)


@router.get("/exports/{export_id}/download")
def download_export(request: Request, export_id: int):
    def build():
        from lead_engine import dashboard, export, saved
        engine = engine_of(request)
        _team_only(request)
        with dashboard.reading(engine) as connection:
            record = saved.an_export(connection, export_id)
        if record is None:
            raise _Unavailable("No such list.", 404)
        try:
            path = export.path_of(request.app.state.daten_dir,
                                  record["file_name"])
        except export.ExportRefused:
            raise _Unavailable("The file of this list is not on this "
                               "machine.", 404) from None
        kind = ("text/csv" if record["format"] == "csv" else
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet")
        return FileResponse(path, filename=record["file_name"],
                            media_type=kind)
    return _answer(request, build)


@router.get("/firms/{uid}")
def firm_page(request: Request, uid: str):
    def build():
        from lead_engine import dashboard
        with dashboard.reading(engine_of(request)) as connection:
            found = dashboard.firm(connection, uid)
        if found is None:
            raise _Unavailable("No such firm in the Lead Engine.", 404)
        return _page(request, "firm.html", firm=found,
                     role_names=ROLE_NAMES, origin_names=SOURCE_ORIGIN)
    return _answer(request, build)


@router.get("/overview")
def overview_page(request: Request):
    def build():
        from lead_engine import dashboard, monitor, push_status
        with dashboard.reading(engine_of(request)) as connection:
            found = dashboard.overview(connection)
            warnings = push_status.warnings(connection)
            alerts = monitor.open_alerts(connection)
        return _page(request, "overview.html", data=found,
                     upload_warnings=warnings, alerts=alerts,
                     profile_names=PROFILE_NAMES, role_names=ROLE_NAMES,
                     origin_names=SOURCE_ORIGIN)
    return _answer(request, build)


# ------------------------------------------- refresh and quality (phase 9)

def releases_said(found) -> list:
    """What a refresh found new at the sources, in short words."""
    found = found or {}
    said = []
    crawl = found.get("common_crawl")
    if isinstance(crawl, dict):
        if crawl.get("error"):
            said.append(f"Common Crawl not asked: {crawl['error']}")
        else:
            new = crawl.get("to_read") or []
            said.append("Common Crawl: " + (", ".join(map(str, new)) if new
                                            else "nothing new"))
    overture = found.get("overture")
    if isinstance(overture, dict):
        if overture.get("error"):
            said.append(f"Overture not asked: {overture['error']}")
        elif overture.get("newest"):
            said.append(f"Overture {overture['newest']}" + (
                ": read before" if overture.get("read_before") else ": new"))
    osm = found.get("osm")
    if isinstance(osm, dict):
        if osm.get("error"):
            said.append(f"OSM not asked: {osm['error']}")
        elif osm.get("day"):
            said.append(f"OSM of {osm['day']}" + (
                ": on disk" if osm.get("on_disk") else ": to download"))
    return said


def _refresh_page(request: Request, asked=None, error=None,
                  status_code=200):
    from lead_engine import dashboard, refresh
    with dashboard.reading(engine_of(request)) as connection:
        found = refresh.status(connection)
        instantly_refused = refresh.instantly_button_refused(connection)
        busy = refresh.busy_run(connection)
    shown = None
    if asked is not None:
        shown = next((row for row in found["requests"]
                      if row["id"] == asked), None)
    return _page(request, "refresh.html", status_code=status_code,
                 data=found, asked=shown, error=error,
                 actions=refresh.ACTIONS,
                 instantly_refused=instantly_refused,
                 busy=busy._asdict() if busy is not None else None,
                 releases_said=releases_said, step_names=STEP_NAMES,
                 routine_names=ROUTINE_NAMES, request_names=REQUEST_NAMES)


@router.get("/refresh")
def refresh_page(request: Request):
    asked = _int(request.query_params.get("asked"))
    return _answer(request, lambda: _refresh_page(request, asked=asked))


@router.post("/requests")
async def ask_for_work(request: Request):
    """A button of the page "Refresh" (V9): it only writes the request."""
    form = await request.form()

    def work():
        from lead_engine import dashboard, refresh
        engine = engine_of(request)
        name = _team_only(request)
        try:
            with dashboard.writing(engine) as connection:
                found = refresh.ask(connection, form.get("action"), name)
        except refresh.RequestRefused as error:
            return _refresh_page(request, error=str(error), status_code=400)
        return RedirectResponse(f"/lead-engine/refresh?asked={found['id']}",
                                status_code=303)
    return await run_in_threadpool(_answer, request, work)


@router.get("/quality")
def quality_page(request: Request):
    def build():
        from lead_engine import dashboard, quality
        with dashboard.reading(engine_of(request)) as connection:
            found = quality.months(connection)
        newest = found[0] if found else None
        return _page(request, "quality.html",
                     table=quality.side_by_side(found), newest=newest,
                     waiting=((newest or {}).get("usage") or {}).get(
                         "waiting_for_word") or [],
                     share=quality.CHANGE)
    return _answer(request, build)


def _exclusions_page(request: Request, error=None, status_code=200):
    from lead_engine import dashboard, saved
    with dashboard.reading(engine_of(request)) as connection:
        found = saved.exclusions(connection)
    return _page(request, "exclusions.html", status_code=status_code,
                 entries=found, kinds=saved.KINDS, manual=saved.MANUAL,
                 error=error)


@router.get("/exclusions")
def exclusions_page(request: Request):
    return _answer(request, lambda: _exclusions_page(request))


@router.post("/exclusions/add")
async def add_exclusion(request: Request):
    form = await request.form()

    def work():
        from lead_engine import dashboard, saved
        engine = engine_of(request)
        name = _team_only(request)
        try:
            with dashboard.writing(engine) as connection:
                saved.add_exclusion(connection, form.get("kind"),
                                    form.get("value"), form.get("reason"),
                                    name)
        except saved.Refused as error:
            return _exclusions_page(request, error=str(error),
                                    status_code=400)
        return RedirectResponse("/lead-engine/exclusions", status_code=303)
    return await run_in_threadpool(_answer, request, work)


@router.post("/exclusions/{entry_id}/remove")
async def remove_exclusion(request: Request, entry_id: int):
    def work():
        from lead_engine import dashboard, saved
        engine = engine_of(request)
        _team_only(request)
        try:
            with dashboard.writing(engine) as connection:
                saved.remove_exclusion(connection, entry_id)
        except saved.Refused as error:
            return _exclusions_page(request, error=str(error),
                                    status_code=400)
        return RedirectResponse("/lead-engine/exclusions", status_code=303)
    return await run_in_threadpool(_answer, request, work)
