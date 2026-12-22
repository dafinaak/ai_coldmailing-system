"""Phase 9, V3: what is new at the free sources, and fetching it
(22.12.2026).

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026.

At the start of a refresh every source is asked what it has, and compared
with what was read:

- Common Crawl: the crawls listed at index.commoncrawl.org. Every crawl
  newer than the newest one read is read - usually one; when none was read
  yet, only the newest. The .de index of a crawl is fetched with the tool
  of phase 0 (werkzeuge/lead-engine-cc-index.py), as by hand.
- Overture: the newest release of its catalog. Each release holds all of
  Germany, so only the newest is read, and only when it was not read yet.
- OSM: Geofabrik's file of Germany, renewed every day. Its date
  (Last-Modified) names the file it is kept as; a file of that day that is
  there is not fetched again. fetch_osm() asks again right before the
  download, and checks the file against the md5 Geofabrik gives next to
  it: a file that does not match - renewed while it came - is taken away,
  and fetched again next time. Only a file that matched has its own name.

A source that cannot be asked is said so, and the others go on.

Only lookups and downloads of public data; nothing is paid, nothing is
sent. The tests give invented answers: no request leaves.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import os
from pathlib import Path
import re
import time
from typing import Callable, Optional

import requests
from sqlalchemy import text

from lead_engine import cc_index

PROJECT = Path(__file__).resolve().parent.parent
CC_COLLINFO = "https://index.commoncrawl.org/collinfo.json"
CRAWL_NAME = re.compile(r"^CC-MAIN-\d{4}-\d{2}$")
GEOFABRIK = "https://download.geofabrik.de/europe/germany-latest.osm.pbf"
OSM_FOLDER = PROJECT / "laeufe" / "lead-engine" / "osm"
OSM_FILE = re.compile(r"^germany-(\d{8})\.osm\.pbf$")
INDEX_FOLDER = PROJECT / "laeufe" / "lead-engine" / "cc-index"
USER_AGENT = "lead-engine-refresh/0.1"
TIMEOUT = 60


class ReleaseError(RuntimeError):
    """A source could not be asked, or a download is not whole."""


def get_json(url):
    answer = requests.get(url, headers={"User-Agent": USER_AGENT},
                          timeout=TIMEOUT)
    answer.raise_for_status()
    return answer.json()


def head(url) -> dict:
    answer = requests.head(url, headers={"User-Agent": USER_AGENT},
                           timeout=TIMEOUT, allow_redirects=True)
    answer.raise_for_status()
    return dict(answer.headers)


def get_text(url) -> str:
    answer = requests.get(url, headers={"User-Agent": USER_AGENT},
                          timeout=TIMEOUT)
    answer.raise_for_status()
    return answer.text


# --------------------------------------------------------- Common Crawl

def crawls_available(get: Callable = get_json) -> list[str]:
    """The crawls Common Crawl lists, oldest first."""
    found = get(CC_COLLINFO)
    names = {entry.get("id") for entry in found if isinstance(entry, dict)}
    return sorted(name for name in names
                  if name and CRAWL_NAME.match(name))


def crawls_read(connection) -> list[str]:
    """The crawls whose reading is done."""
    return sorted(connection.scalars(text(
        "SELECT DISTINCT params->>'key' FROM discovery_run "
        "WHERE source = 'common_crawl' AND status = 'done'")))


def crawls_to_read(available, read) -> list[str]:
    """Every crawl newer than the newest one read; the newest alone when
    none was read yet."""
    available = sorted(available)
    if not available:
        return []
    if not read:
        return [available[-1]]
    newest = max(read)
    return [crawl for crawl in available if crawl > newest]


# ------------------------------------------------------------- Overture

def overture_newest(get: Optional[Callable] = None) -> str:
    """The newest release of Overture's catalog."""
    from pipeline.sources import overture
    release, _url = overture._release_and_url(None, get or overture.fetch_json)
    return release


def overture_read(connection, release) -> bool:
    return bool(connection.scalar(text(
        "SELECT EXISTS (SELECT 1 FROM discovery_run WHERE source = "
        "'overture' AND params->>'key' = :key AND status = 'done')"),
        {"key": release}))


# ------------------------------------------------------------------ OSM

def osm_day(headers: dict) -> datetime:
    """The day of Geofabrik's file, from its Last-Modified."""
    said = {key.lower(): value for key, value in headers.items()}
    if "last-modified" not in said:
        raise ReleaseError("Geofabrik's answer has no Last-Modified")
    moment = parsedate_to_datetime(said["last-modified"])
    return moment.astimezone(timezone.utc)


def osm_file_for(day: datetime, folder=None) -> Path:
    return Path(folder or OSM_FOLDER) / f"germany-{day:%Y%m%d}.osm.pbf"


def md5_of(path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _md5_said(md5_text) -> str:
    said = (md5_text or "").strip().split()
    if not said or not re.fullmatch(r"[0-9a-f]{32}", said[0]):
        raise ReleaseError("Geofabrik's md5 file cannot be read")
    return said[0]


def download_osm(dest, *, md5_text, download=cc_index.download,
                 session=None, pause=time.sleep, url=GEOFABRIK) -> dict:
    """Fetch Geofabrik's file and check it against the md5 asked for before
    the download. It comes under a name of its own (.download, and
    .download.part while it comes, so a cut-off download goes on) and gets
    its own name only once it matches: a file under that name is always
    whole. A file that does not match is taken away: it was renewed while
    it came, and is fetched again next time."""
    dest = Path(dest)
    expected = _md5_said(md5_text)
    coming = dest.with_name(dest.name + ".download")
    fetched = download(url, coming, session=session, pause=pause)
    found = md5_of(coming)
    if found != expected:
        coming.unlink(missing_ok=True)
        raise ReleaseError(f"{dest.name}: md5 {found} is not Geofabrik's "
                           f"{expected}; the file was taken away and is "
                           f"fetched again next time")
    os.replace(coming, dest)
    return {**fetched, "md5": found, "file": str(dest)}


def fetch_osm(folder=None, *, ask_head=head, ask_text=get_text,
              download=cc_index.download, session=None,
              pause=time.sleep) -> dict:
    """The newest file of Germany into the folder, asked right before the
    download: its day names it, and its md5 checks it. A file of that day
    that is there is not fetched again."""
    day = osm_day(ask_head(GEOFABRIK))
    dest = osm_file_for(day, folder)
    if dest.exists():
        return {"file": str(dest), "day": day.date().isoformat(),
                "on_disk": True}
    dest.parent.mkdir(parents=True, exist_ok=True)
    fetched = download_osm(dest, md5_text=ask_text(GEOFABRIK + ".md5"),
                           download=download, session=session, pause=pause)
    return {**fetched, "day": day.date().isoformat(), "on_disk": False}


def old_osm_files(folder=None, keep: Optional[Path] = None) -> list[Path]:
    """The files of Germany older than the one kept."""
    folder = Path(folder or OSM_FOLDER)
    if not folder.exists() or keep is None:
        return []
    keep = Path(keep).name
    return sorted(path for path in folder.iterdir()
                  if OSM_FILE.match(path.name) and path.name < keep)


# --------------------------------------------------------- what is new

def look(connection, *, get=get_json, ask_head=head, overture_get=None,
         osm_folder=None) -> dict:
    """What every source has, and what of it is new. A source that cannot
    be asked has an "error" and nothing new."""
    found = {"checked_at": datetime.now(timezone.utc).isoformat(
        timespec="seconds")}
    try:
        available = crawls_available(get)
        read = crawls_read(connection)
        found["common_crawl"] = {
            "newest": available[-1] if available else None,
            "newest_read": max(read) if read else None,
            "to_read": crawls_to_read(available, read)}
    except Exception as error:   # noqa: BLE001 - said, and the others go on
        found["common_crawl"] = {"error": _said(error), "to_read": []}
    try:
        release = overture_newest(overture_get)
        found["overture"] = {"newest": release,
                             "read_before": overture_read(connection,
                                                          release)}
    except Exception as error:   # noqa: BLE001
        found["overture"] = {"error": _said(error)}
    try:
        day = osm_day(ask_head(GEOFABRIK))
        path = osm_file_for(day, osm_folder)
        found["osm"] = {"day": day.date().isoformat(), "file": str(path),
                        "on_disk": path.exists()}
    except Exception as error:   # noqa: BLE001
        found["osm"] = {"error": _said(error)}
    return found


def _said(error) -> str:
    """An error as one short line - never a key, never a whole page."""
    first = (str(error).strip().splitlines() or [""])[0]
    return f"{type(error).__name__}: {first[:200]}"


def asked(found: dict) -> int:
    """How many of the three sources answered."""
    return sum(1 for name in ("common_crawl", "overture", "osm")
               if "error" not in (found.get(name) or {"error": True}))


def crawl_folders(folder=None) -> list[Path]:
    folder = Path(folder or INDEX_FOLDER)
    if not folder.exists():
        return []
    return sorted(path for path in folder.iterdir()
                  if path.is_dir() and CRAWL_NAME.match(path.name))


def old_crawl_folders(read, keep=3, folder=None) -> list[Path]:
    """The index folders of crawls read and done that are older than the
    newest `keep` read ones (V5). A crawl not read yet is never one."""
    if not read:
        return []
    newest = sorted(read)[-keep:]
    return [path for path in crawl_folders(folder)
            if path.name in set(read) and path.name not in newest
            and path.name < min(newest)]
