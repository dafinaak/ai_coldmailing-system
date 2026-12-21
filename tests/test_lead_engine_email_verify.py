"""The checks of the addresses (phase 6, V6, V7 and V8, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. Reacher is a fake here:
no mail server is asked. The one test with the real client shows that it
refuses before anything is sent while the switch for real checks is off.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
import requests

from lead_engine import discovery, email_verify, reacher
from lead_engine.email_verify import Limits
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, checks,  # noqa: F401
                                      days_ago, domain, engine, firm, head,
                                      one, ready, sql, url_of)

SAFE = {"is_reachable": "safe", "smtp": {"is_deliverable": True}}
INVALID = {"is_reachable": "invalid", "smtp": {"is_deliverable": False}}
CATCH_ALL = {"is_reachable": "risky", "smtp": {"is_catch_all": True}}
FULL = {"is_reachable": "risky", "smtp": {"has_full_inbox": True}}
UNKNOWN = {"is_reachable": "unknown", "smtp": {}}
# No waiting between the tries, and room for more than three checks of
# one domain - the limits have tests of their own.
QUICK = Limits(per_domain_hour=100, per_domain_day=100,
               retry_seconds=(0, 0, 0))


class FakeReacher:
    """Answers from a table; records every address it was asked about."""

    def __init__(self, answers=None, default=INVALID):
        self.answers, self.default, self.asked = answers or {}, default, []

    def __call__(self, address, *, loaded=None):
        self.asked.append(address)
        answer = self.answers.get(address, self.default)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        return {"address": address, "status": answer.get("is_reachable"),
                "raw": answer}


def run(engine, check, recheck=False, max_checks=None, limits=QUICK,
        read_again=False, loaded=None):
    with engine.begin() as connection:
        job = email_verify.plan(connection, recheck=recheck)
    email_verify.configure(check=check, loaded=loaded, max_checks=max_checks,
                           limits=limits)
    report = discovery.run_job(
        url_of(engine), job, make_backup=lambda: {"dump": "test"},
        kind=job.source, again=read_again, sources=(job.source,),
        guard=email_verify.guard, should_stop=email_verify.should_stop)
    assert report["others_unchanged"], report
    return report


def a_firm(engine, website="beispiel.example", provider="other",
           mx="mx.mail.example", name="Beispiel Systemhaus"):
    uid = firm(engine, name, website)
    ready(engine, uid)
    domain(engine, website, mx=mx, provider=provider)
    return uid


def guessed(engine, uid, person, *locals_, website="beispiel.example"):
    """Guesses of ours, the likeliest first."""
    for n, local in enumerate(locals_):
        address(engine, f"{local}@{website}", uid, person, origin="generated",
                confidence=0.5 - n * 0.1,
                method="first.last (joined/std, joined/std), overall")


def statuses(engine):
    return {a: (row.status, row.checked_by)
            for a, row in addresses(engine).items()}


# ----------------------------------------------------------- the answer

@pytest.mark.parametrize("raw, outcome", [
    (SAFE, "valid"), (INVALID, "invalid"), (CATCH_ALL, "catch_all"),
    (FULL, "risky"), (UNKNOWN, "unknown"), ({}, "unknown"),
    ({"is_reachable": "risky", "smtp": None}, "risky")])
def test_reachers_answer_in_our_words(raw, outcome):
    assert email_verify.outcome_of(raw) == outcome


def test_the_order_of_a_heads_addresses():
    now = days_ago(0)

    def row(id_, origin, status="unchecked", confidence=None, age=None):
        return SimpleNamespace(id=id_, origin=origin, status=status,
                               confidence=confidence,
                               last_check=None if age is None
                               else now - timedelta(days=age))
    rows = [row(1, "generated", confidence=0.2),
            row(2, "generated", confidence=0.4),
            row(3, "generated", confidence=0.0),
            row(4, "dropcontact"),
            row(5, "published"),
            row(6, "history", "valid", age=120),
            row(7, "history", "valid", age=20),
            row(8, "history", "invalid", age=200)]
    assert [r.id for r in email_verify.queue(rows, now)] == [6, 5, 4, 2, 1]
    assert [r.id for r in email_verify.queue(rows, now, False)] == [5, 4, 2, 1]


# ------------------------------------------------------------ the checks

def test_the_first_valid_ends_the_head(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller", "j.mueller", "mueller")
    fake = FakeReacher({"j.mueller@beispiel.example": SAFE})
    report = run(engine, fake)
    assert fake.asked == ["juergen.mueller@beispiel.example",
                          "j.mueller@beispiel.example"]
    assert statuses(engine) == {
        "juergen.mueller@beispiel.example": ("invalid", "reacher"),
        "j.mueller@beispiel.example": ("valid", "reacher"),
        "mueller@beispiel.example": ("unchecked", None)}
    assert report["status"] == "done"
    assert report["counts"]["persons_valid"] == 1
    assert [c.outcome for c in checks(engine)] == ["invalid", "valid"]
    assert {c.run_key for c in checks(engine)} == \
        {f"run-{report['run_id']}"}


def test_published_addresses_are_checked_before_our_guesses(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller")
    address(engine, "jm@beispiel.example", uid, person, origin="published")
    fake = FakeReacher(default=SAFE)
    run(engine, fake)
    assert fake.asked == ["jm@beispiel.example"]


def test_a_guess_with_no_chance_is_never_checked(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="generated",
            confidence=0.0)
    fake = FakeReacher()
    report = run(engine, fake)
    assert fake.asked == []
    assert report["steps_added"] == 0


def test_a_check_that_finds_a_catch_all_domain(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller", "j.mueller")
    fake = FakeReacher(default=CATCH_ALL)
    run(engine, fake)
    assert fake.asked == ["juergen.mueller@beispiel.example"]
    assert statuses(engine)["juergen.mueller@beispiel.example"] == \
        ("catch_all", "reacher")
    row = sql(engine, "SELECT catch_all, last_probe FROM domain_mail")[0]
    assert row.catch_all is True and row.last_probe is not None


def test_a_head_found_catch_all_is_done(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller", "j.mueller", "mueller")
    fake = FakeReacher(default=CATCH_ALL)
    run(engine, fake)
    with engine.begin() as connection:
        assert email_verify.plan(connection).steps == []
    run(engine, fake, read_again=True)
    assert fake.asked == ["juergen.mueller@beispiel.example"]
    assert [row.status for row in addresses(engine).values()] == \
        ["catch_all", "unchecked", "unchecked"]


def test_a_known_catch_all_domain_is_not_asked(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    probed = days_ago(5)
    domain(engine, "beispiel.example", catch_all=True, probed=probed)
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="published")
    fake = FakeReacher()
    run(engine, fake)
    assert fake.asked == []
    row = addresses(engine)["jm@beispiel.example"]
    assert (row.status, row.checked_by) == ("catch_all", "domain")
    assert abs((row.last_check - probed).total_seconds()) < 1
    assert [(c.checker, c.outcome) for c in checks(engine)] == \
        [("domain", "catch_all")]


def test_a_valid_answer_ends_an_old_catch_all_finding(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    ready(engine, uid)
    domain(engine, "beispiel.example", catch_all=True, probed=days_ago(100))
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="published")
    run(engine, FakeReacher(default=SAFE))
    assert sql(engine, "SELECT catch_all FROM domain_mail")[0].catch_all \
        is False


def test_try_again_later_then_unknown_for_good(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller", "j.mueller")
    fake = FakeReacher({"juergen.mueller@beispiel.example": UNKNOWN,
                        "j.mueller@beispiel.example": SAFE})
    run(engine, fake)
    assert fake.asked == ["juergen.mueller@beispiel.example"] * 4 + \
        ["j.mueller@beispiel.example"]
    found = [(c.address, c.outcome, c.temporary) for c in checks(engine)]
    assert found[:4] == [("juergen.mueller@beispiel.example", "unknown",
                          True)] * 3 + [("juergen.mueller@beispiel.example",
                                         "unknown", False)]
    assert statuses(engine)["juergen.mueller@beispiel.example"] == \
        ("unknown", "reacher")


def test_a_step_waits_for_the_next_try(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "juergen.mueller")
    fake = FakeReacher(default=UNKNOWN)
    report = run(engine, fake, limits=Limits())
    assert fake.asked == ["juergen.mueller@beispiel.example"]
    assert report["status"] == "running"
    [check] = checks(engine)
    assert check.temporary
    assert (check.retry_at - check.checked_at).total_seconds() == \
        pytest.approx(900, abs=5)
    assert statuses(engine)["juergen.mueller@beispiel.example"] == \
        ("unchecked", None)
    # A new start before the time asks nothing.
    report = run(engine, fake, limits=Limits())
    assert fake.asked == ["juergen.mueller@beispiel.example"]
    assert report["resumed"]


def test_an_address_that_bounced_is_never_checked_again(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="bounced", when=days_ago(200), checked_by="instantly")
    fake = FakeReacher(default=SAFE)
    for recheck in (False, True):
        run(engine, fake, recheck=recheck)
    assert fake.asked == []
    assert statuses(engine)["jm@beispiel.example"] == ("bounced", "instantly")


def test_a_check_older_than_90_days_is_made_again(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="valid", when=days_ago(120), checked_by="dropcontact")
    fake = FakeReacher(default=SAFE)
    assert run(engine, fake)["steps_added"] == 0
    run(engine, fake, recheck=True)
    assert fake.asked == ["jm@beispiel.example"]
    row = addresses(engine)["jm@beispiel.example"]
    assert (row.status, row.checked_by) == ("valid", "reacher")
    assert row.last_check > days_ago(1)


def test_only_the_heads_of_ready_firms(engine):
    uid = firm(engine, "Nicht bereit GmbH", "nicht.example")
    domain(engine, "nicht.example")
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "jm", website="nicht.example")
    with engine.begin() as connection:
        assert email_verify.plan(connection).steps == []


# ------------------------------------------------------------ the limits

def test_the_limit_of_a_domain_makes_the_step_wait(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "a", "b", "c", "d")
    fake = FakeReacher()
    report = run(engine, fake, limits=Limits(per_domain_hour=2))
    assert len(fake.asked) == 2
    assert report["status"] == "running"
    assert one(engine, "SELECT extract(epoch FROM not_before - now()) "
                       "FROM job_item WHERE status = 'pending'") > 3000


def test_a_big_provider_has_a_limit_over_its_domains(engine):
    for n in range(3):
        uid = a_firm(engine, f"firma{n}.example", provider="IONOS",
                     mx="mx00.ionos.de", name=f"Firma {n}")
        guessed(engine, uid, head(engine, uid, "Jürgen", f"Müller{n}"),
                "jm", website=f"firma{n}.example")
    fake = FakeReacher()
    run(engine, fake, limits=Limits(per_provider_hour=2))
    assert len(fake.asked) == 2
    assert {c.provider for c in checks(engine)} == {"IONOS"}


def test_a_provider_that_blocks_us_stops_the_run(engine):
    uid = a_firm(engine, provider="Google", mx="aspmx.l.google.com")
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "a", "b", "c", "d", "e")
    fake = FakeReacher(default=UNKNOWN)
    report = run(engine, fake, limits=Limits(per_domain_hour=100,
                                             retry_seconds=(),
                                             stop_fewest=3))
    assert len(fake.asked) == 3
    assert report["status"] == "running"
    assert "Google" in email_verify.why_stopped()


def test_the_most_checks_of_a_run(engine):
    uid = a_firm(engine)
    for n in range(4):
        guessed(engine, uid, head(engine, uid, "Jürgen", f"Müller{n}"),
                f"jm{n}")
    fake = FakeReacher()
    report = run(engine, fake, max_checks=3)
    assert len(fake.asked) == 3
    assert report["status"] == "running"
    assert "--max-checks" in email_verify.why_stopped()
    # A new start of the same run keeps the count.
    report = run(engine, fake, max_checks=3)
    assert len(fake.asked) == 3 and report["resumed"]


# ------------------------------------------------------------ the errors

def test_reacher_errors_are_never_invalid(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "jm")
    broken = reacher.ReacherError("Reacher answered 500")
    fake = FakeReacher(default=broken)
    report = run(engine, fake)
    assert report["status"] == "running"
    assert "Reacher" in email_verify.why_stopped()
    assert checks(engine) == []
    assert statuses(engine)["jm@beispiel.example"] == ("unchecked", None)


def test_a_slow_answer_is_try_again_later(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "jm")
    try:
        try:
            raise requests.ReadTimeout("slow")
        except requests.ReadTimeout as error:
            raise reacher.ReacherError("Reacher is not reachable") from error
    except reacher.ReacherError as wrapped:
        slow = wrapped
    run(engine, FakeReacher(default=slow), limits=Limits())
    [check] = checks(engine)
    assert (check.outcome, check.temporary) == ("unknown", True)


def test_while_the_switch_is_off_nothing_is_asked(engine):
    uid = a_firm(engine)
    person = head(engine, uid, "Jürgen", "Müller")
    guessed(engine, uid, person, "jm")
    loaded = SimpleNamespace(reacher_real_checks=False,
                             reacher_url="http://127.0.0.1:9")

    class NoHttp:
        def post(self, *args, **kwargs):
            raise AssertionError("nothing may be sent")

    def real(address, *, loaded=None):
        return reacher.check(address, loaded=loaded, http=NoHttp())
    report = run(engine, real, loaded=loaded)
    assert report["status"] == "running"
    assert "real checks are off" in email_verify.why_stopped()
    assert checks(engine) == []
