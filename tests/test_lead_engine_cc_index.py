"""Lead Engine, phase 0: Common Crawl's URL index (15.12.2026).

Measured on 15.12.2026: the archive answers "503 SlowDown" as soon as a
file is read over several connections, while single requests work. So the
index files are fetched one at a time, over one connection. A file is about
0.5 GB, and a dropped connection must not cost the part already fetched.

Everything here runs without internet: the server is a fake, and the
Parquet files are small local files with the same column name.

What the tests guard:

  whole file      - the bytes on disk are exactly the bytes served, and the
                    file only gets its final name when it is complete;
  being polite    - "503" (and the other "try later" answers) means wait and
                    try again, with growing pauses, never hammering;
  resuming        - a dropped connection continues where it stopped (Range),
                    and a server that ignores Range does not glue two copies;
  giving up       - after the last try the partial data stays as .part and
                    no final file appears, so nothing half is ever used;
  .de files       - only files whose url_surtkey range touches "de," count,
                    read from the footers alone.
"""
from pathlib import Path

import duckdb
import pytest
import requests

from lead_engine import cc_index

DATA = bytes(range(256)) * 40          # 10,240 bytes


class FakeResponse:
    def __init__(self, status, body=b"", headers=None, drop_after=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self._drop_after = drop_after

    def iter_content(self, chunk_size=1):
        sent = 0
        while sent < len(self._body):
            if self._drop_after is not None and sent >= self._drop_after:
                raise requests.exceptions.ChunkedEncodingError("connection dropped")
            block = self._body[sent:sent + 512]
            sent += len(block)
            yield block

    def close(self):
        pass


class FakeServer:
    """Answers one scripted step per request:

    "ok"            serve the file (honouring Range with 206)
    "503", "429"    a "try later" answer
    "drop@N"        serve, but drop the connection after N bytes
    "short@N"       serve only N bytes, without any error
    "ignore-range"  answer 200 with the whole file even when Range was sent
    "416"           range not satisfiable
    """

    def __init__(self, script, data=DATA):
        self.script = list(script)
        self.data = data
        self.calls = []

    def get(self, url, headers=None, stream=False, timeout=None):
        headers = dict(headers or {})
        self.calls.append(headers)
        step = self.script.pop(0) if self.script else "ok"
        if step in ("503", "429", "500"):
            return FakeResponse(int(step))
        if step == "416":
            return FakeResponse(416, headers={"Content-Range": f"bytes */{len(self.data)}"})
        start = 0
        rng = headers.get("Range")
        if rng and step != "ignore-range":
            start = int(rng.split("=")[1].rstrip("-"))
        body = self.data[start:]
        if start:
            status = 206
            head = {"Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{len(self.data) - 1}/{len(self.data)}"}
        else:
            status = 200
            head = {"Content-Length": str(len(self.data))}
        if step.startswith("drop@"):
            return FakeResponse(status, body, head, drop_after=int(step[5:]))
        if step.startswith("short@"):
            return FakeResponse(status, body[:int(step[6:])], head)
        return FakeResponse(status, body, head)


def no_wait():
    waits = []
    return waits, waits.append


def test_downloads_the_whole_file_and_only_then_gives_it_its_name(tmp_path):
    dest = tmp_path / "part-00001.parquet"
    waits, pause = no_wait()
    stats = cc_index.download("https://x/f", dest, session=FakeServer(["ok"]), pause=pause)
    assert dest.read_bytes() == DATA
    assert not Path(str(dest) + ".part").exists()
    assert stats["bytes"] == len(DATA)
    assert stats["tries"] == 1
    assert waits == []


def test_waits_and_tries_again_on_503_with_growing_pauses(tmp_path):
    dest = tmp_path / "f.parquet"
    waits, pause = no_wait()
    server = FakeServer(["503", "503", "429", "ok"])
    stats = cc_index.download("https://x/f", dest, session=server, pause=pause)
    assert dest.read_bytes() == DATA
    assert stats["retries"] == {"503": 2, "429": 1}
    assert len(waits) == 3
    assert waits == sorted(waits) and waits[0] < waits[-1]


def test_resumes_after_a_dropped_connection_with_a_range_request(tmp_path):
    dest = tmp_path / "f.parquet"
    waits, pause = no_wait()
    server = FakeServer(["drop@3072", "ok"])
    stats = cc_index.download("https://x/f", dest, session=server, pause=pause)
    assert dest.read_bytes() == DATA
    assert "Range" not in server.calls[0]
    assert server.calls[1]["Range"] == "bytes=3072-"
    assert stats["resumed"] == 1


def test_a_short_body_without_error_is_not_taken_as_complete(tmp_path):
    dest = tmp_path / "f.parquet"
    waits, pause = no_wait()
    server = FakeServer(["short@4096", "ok"])
    cc_index.download("https://x/f", dest, session=server, pause=pause)
    assert dest.read_bytes() == DATA
    assert server.calls[1]["Range"] == "bytes=4096-"


def test_a_server_that_ignores_range_does_not_glue_two_copies(tmp_path):
    dest = tmp_path / "f.parquet"
    Path(str(dest) + ".part").write_bytes(b"\xff" * 500)
    waits, pause = no_wait()
    cc_index.download("https://x/f", dest, session=FakeServer(["ignore-range"]), pause=pause)
    assert dest.read_bytes() == DATA


def test_gives_up_after_the_last_try_and_keeps_the_partial_data(tmp_path):
    dest = tmp_path / "f.parquet"
    waits, pause = no_wait()
    server = FakeServer(["drop@1024", "drop@1024", "drop@1024"])
    with pytest.raises(RuntimeError, match="3 tries"):
        cc_index.download("https://x/f", dest, session=server, pause=pause, max_tries=3)
    assert not dest.exists()
    assert Path(str(dest) + ".part").stat().st_size > 0


def test_a_complete_part_file_is_finished_on_416(tmp_path):
    dest = tmp_path / "f.parquet"
    Path(str(dest) + ".part").write_bytes(DATA)
    waits, pause = no_wait()
    cc_index.download("https://x/f", dest, session=FakeServer(["416"]), pause=pause)
    assert dest.read_bytes() == DATA


def test_an_existing_file_is_not_downloaded_again(tmp_path):
    dest = tmp_path / "f.parquet"
    dest.write_bytes(DATA)
    server = FakeServer(["ok"])
    stats = cc_index.download("https://x/f", dest, session=server, pause=lambda s: None)
    assert server.calls == []
    assert stats["skipped"] is True


def test_a_missing_file_stops_at_once(tmp_path):
    class Missing(FakeServer):
        def get(self, url, headers=None, stream=False, timeout=None):
            self.calls.append(headers)
            return FakeResponse(404)
    server = Missing([])
    with pytest.raises(RuntimeError, match="404"):
        cc_index.download("https://x/f", tmp_path / "f.parquet", session=server,
                          pause=lambda s: None)
    assert len(server.calls) == 1


def test_only_the_warc_subset_counts():
    text = ("cc-index/table/cc-main/warc/crawl=C/subset=warc/part-1.parquet\n"
            "cc-index/table/cc-main/warc/crawl=C/subset=crawldiagnostics/part-2.parquet\n"
            "cc-index/table/cc-main/warc/crawl=C/subset=robotstxt/part-3.parquet\n")
    assert cc_index.warc_index_paths(text) == [
        "cc-index/table/cc-main/warc/crawl=C/subset=warc/part-1.parquet"]


def _parquet(path, keys):
    values = ", ".join(f"('{k}')" for k in keys)
    duckdb.sql(f"COPY (SELECT * FROM (VALUES {values}) t(url_surtkey)) "
               f"TO '{path}' (FORMAT parquet)")
    return str(path)


def test_counts_the_rows_of_a_downloaded_file(tmp_path):
    path = _parquet(tmp_path / "x.parquet", ["de,a)/", "de,b)/", "de,c)/", "de,d)/"])
    assert cc_index.parquet_rows(path) == 4


def test_picks_only_the_files_whose_range_touches_de(tmp_path):
    files = [
        _parquet(tmp_path / "a.parquet", ["cz,firma)/", "cz,zz)/"]),
        _parquet(tmp_path / "b.parquet", ["cz,zzz)/", "de,aaa)/impressum", "de,abc)/"]),
        _parquet(tmp_path / "c.parquet", ["de,b)/", "de,m)/kontakt", "de,z)/"]),
        _parquet(tmp_path / "d.parquet", ["dk,a)/", "es,b)/"]),
    ]
    found = cc_index.files_for_tld(duckdb.connect(), files, "de")
    assert [Path(f).name for f, n in found] == ["b.parquet", "c.parquet"]
    assert [n for f, n in found] == [3, 3]


def test_the_brake_waits_longer_after_a_refusal_and_stops_after_three_in_a_row():
    # Common Crawl asks its users to slow down at the first refusal ("403",
    # "503"), not to ask on (15.12.2026: 179 lookups in about 4 minutes
    # brought a "403" block of about 4-6 minutes)
    brake = cc_index.Brake(wait=2, wait_after_failure=60, stop_after=3)
    assert brake.ok() == 2
    assert brake.failed() == 60
    assert brake.ok() == 2            # a good answer starts the count anew
    assert brake.failed() == 60
    assert brake.failed() == 60
    assert brake.failed() is None     # three in a row: stop
    assert brake.in_a_row == 3


def test_footers_are_read_a_few_files_at_a_time_with_a_pause(tmp_path):
    # the .de files lie anywhere among a crawl's 300 index files (the part
    # numbers do not follow the key order), so every footer is read; at once
    # that would be a burst like the one that brought the "403" block
    files = [_parquet(tmp_path / f"p{n:02d}.parquet", [f"k{24 - n:02d},a)/"]) for n in range(25)]
    waits = []
    ranges = cc_index.file_ranges_slowly(duckdb.connect(), files, batch=10, wait=10,
                                         pause=waits.append, report=lambda line: None)
    assert len(ranges) == 25
    assert [r["min"] for r in ranges] == sorted(r["min"] for r in ranges)
    assert waits == [10, 10]


def test_a_refused_footer_batch_is_asked_again_and_three_refusals_stop(tmp_path):
    files = [_parquet(tmp_path / f"p{n}.parquet", [f"de,{n})/"]) for n in range(4)]
    later = str(tmp_path / "later.parquet")
    waits = []

    def pause(seconds):            # the file comes back during the long wait
        waits.append(seconds)
        if seconds == 60 and not Path(later).exists():
            _parquet(later, ["de,x)/"])
    ranges = cc_index.file_ranges_slowly(duckdb.connect(), files + [later], batch=2, wait=10,
                                         wait_after_failure=60, pause=pause,
                                         report=lambda line: None)
    assert len(ranges) == 5
    assert waits == [10, 10, 60]

    with pytest.raises(RuntimeError, match="refuses"):
        cc_index.file_ranges_slowly(duckdb.connect(), files[:2] + [str(tmp_path / "gone.parquet")],
                                    batch=2, wait=10, wait_after_failure=60,
                                    pause=lambda s: None, report=lambda line: None)
