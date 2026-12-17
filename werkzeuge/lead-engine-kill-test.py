#!/usr/bin/env python3
"""Lead Engine, phase 1: kill the real worker in the middle of a job and
prove that nothing is lost and nothing is done twice.

    .venv/bin/python werkzeuge/lead-engine-kill-test.py
    .venv/bin/python werkzeuge/lead-engine-kill-test.py --steps 200 --kill-at 40

Needs the running stack (werkzeuge/lead-engine-stack.sh up). Free; nothing
leaves this machine.

1. Puts a self-test job of STEPS steps into the Lead Engine database. Each
   step waits a moment and leaves one row in selftest.effect, a table of its
   own apart from the real ones (lead_engine/selftest.py).
2. The worker of the stack picks the job up by itself, as it would any job.
3. When KILL_AT steps are done, the worker container is killed: SIGKILL,
   no goodbye, no cleaning up (docker kill).
4. The container is started again, and the job is waited for until no step
   is pending any more.
5. Counts: every step done, each effect exactly once, nothing failed.

Afterwards the self-test is removed again (--keep leaves it). The numbers
are written to laeufe/lead-engine/phase1/ (not in git).

What it touches: the job kind "selftest" and the schema "selftest" of the
Lead Engine database, and the container lead-engine-worker. Nothing else.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from lead_engine import db, jobs, selftest  # noqa: E402

WORKER = "lead-engine-worker"
FOLDER = PROJECT / "laeufe" / "lead-engine" / "phase1"


def _docker(*words) -> str:
    done = subprocess.run(["docker", *words], capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"docker {' '.join(words)} failed: "
                         f"{done.stderr.strip()}")
    return done.stdout.strip()


def _worker_state() -> str:
    return _docker("inspect", "--format",
                   "{{.State.Status}} {{if .State.Health}}"
                   "{{.State.Health.Status}}{{end}}", WORKER)


def _wait(what, until, seconds, every=0.2):
    end = time.monotonic() + seconds
    while True:
        seen = until()
        if seen:
            return seen
        if time.monotonic() > end:
            raise SystemExit(f"waited {seconds} s for {what}, in vain")
        time.sleep(every)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--kill-at", type=int, default=40,
                        help="kill the worker when this many steps are done")
    parser.add_argument("--sleep-ms", type=int, default=100,
                        help="how long one step works")
    parser.add_argument("--keep", action="store_true",
                        help="leave the self-test in the database")
    asked = parser.parse_args(argv)
    if not 0 < asked.kill_at < asked.steps:
        parser.error("--kill-at has to be between 0 and --steps")

    if _worker_state() != "running healthy":
        raise SystemExit(f"{WORKER} is not running and healthy "
                         f"({_worker_state()}); start the stack first: "
                         "werkzeuge/lead-engine-stack.sh up")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    key = f"kill-test-{stamp}"
    timeline = {}
    started = time.monotonic()

    def note(event):
        timeline[event] = round(time.monotonic() - started, 1)
        print(f"{timeline[event]:7.1f} s  {event}", flush=True)

    with db.session() as session:
        def done():
            session.rollback()          # a fresh look every time
            return jobs.progress(session, selftest.KIND, key)["done"]

        selftest.enqueue(session, key, asked.steps, sleep_ms=asked.sleep_ms)
        session.commit()
        note(f"{asked.steps} steps put in (job {key})")

        _wait("the worker to start", lambda: done() > 0, 60)
        note("the worker has started on them")
        _wait(f"{asked.kill_at} steps", lambda: done() >= asked.kill_at, 300,
              every=0.05)
        _docker("kill", "--signal", "KILL", WORKER)
        done_when_killed = done()
        note(f"worker killed (SIGKILL) with {done_when_killed} of "
             f"{asked.steps} steps done")
        state = _worker_state()
        if not state.startswith("exited"):
            raise SystemExit(f"the worker is not dead after the kill: {state}")
        time.sleep(3)
        if done() != done_when_killed:
            raise SystemExit("steps were still being done after the kill")
        note(f"worker is down ({state.split()[0]}), nothing moves")

        _docker("start", WORKER)
        note("worker started again")
        _wait("the job to end", lambda: not jobs.progress(
            session, selftest.KIND, key)["pending"], 600, every=0.5)
        note("no step pending any more")

        session.rollback()
        report = selftest.report(session, key)
        problems = selftest.verdict(report, asked.steps, done_when_killed)
        result = {
            "job": key, "steps": asked.steps, "sleep_ms": asked.sleep_ms,
            "done_when_killed": done_when_killed, "report": report,
            "seconds": timeline, "problems": problems,
            "worked": not problems,
        }
        if not asked.keep:
            selftest.clean(session, key)
            session.commit()
            note("self-test removed from the database")

    FOLDER.mkdir(parents=True, exist_ok=True)
    written = FOLDER / f"{key}.json"
    written.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print()
    print(f"steps: {report['steps']}  done: {report['done']}  "
          f"failed: {report['failed']}  pending: {report['pending']}")
    print(f"effects stored: {report['effects']}, of them different: "
          f"{report['different_effects']}")
    print("started how often: " + ", ".join(
        f"{count} step(s) {started}x"
        for started, count in sorted(report["tries"].items())))
    print(f"numbers: {written}")
    if problems:
        print("FAILED:\n  " + "\n  ".join(problems))
        return 1
    print("WORKED: every step done exactly once, although the worker was "
          "killed in the middle")
    return 0


if __name__ == "__main__":
    sys.exit(main())
