"""The addresses on the firms' home pages (phase 6, V3, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, step 3. The pages are
invented and stored as phase 5 stores them; nobody is visited.
"""
from datetime import datetime, timezone

from lead_engine import discovery, home_emails, impressum_rules, pages
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, engine,  # noqa: F401
                                      firm, head, sql, url_of)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)

PAGE = """<html><body>
<nav><a href="/">Start</a></nav>
<h1>Beispiel Systemhaus - IT für den Mittelstand</h1>
<p>Ihr Ansprechpartner: Jürgen Müller,
   <a href="mailto:juergen.mueller@beispiel.example">schreiben Sie uns</a></p>
<p>Fragen? info@beispiel.example oder anna@beispiel.example</p>
<p>Vertrieb: k.lang@beispiel.example</p>
<p>Privat: jm1970@gmail.com</p>
<footer>Kontakt: kontakt@beispiel.example -
  Webdesign: info@agentur.example</footer>
</body></html>"""


def home(engine, domain, html=PAGE, when=NOV):
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain=domain, url=f"https://{domain}/", kind="home",
            origin="live", html=html, fetched_at=when))


def run(engine, codes=None, again=False):
    with engine.begin() as connection:
        job = home_emails.plan(connection, codes)
    home_emails.reset()
    report = discovery.run_job(
        url_of(engine), job, make_backup=lambda: {"dump": "test"},
        kind=home_emails.KIND, again=again, sources=(home_emails.SOURCE,),
        guard=home_emails.guard)
    assert report["others_unchanged"], report
    return report


def test_every_address_of_the_visible_page():
    html = ("<html><body><p>Kontakt: anna.berg (at) beispiel (dot) example"
            "</p><p>Privat: anna@gmail.com</p><script>var x = "
            "'hidden@beispiel.example';</script>"
            "<a href='mailto:Info@Beispiel.example'>Mail</a></body></html>")
    assert impressum_rules.page_addresses(html) == [
        "anna.berg@beispiel.example", "info@beispiel.example"]


def test_the_addresses_of_a_home_page(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    juergen = head(engine, uid, "Jürgen", "Müller")
    head(engine, uid, "Anna", "Berg")
    home(engine, "beispiel.example")
    counts = run(engine)["counts"]
    found = addresses(engine)
    assert set(found) == {"juergen.mueller@beispiel.example",
                          "info@beispiel.example",
                          "kontakt@beispiel.example"}
    rows = sql(engine, "SELECT address, person_id, kind, origin, method, "
                       "status FROM email ORDER BY address")
    assert {(r.address, r.person_id, r.kind) for r in rows} == {
        ("info@beispiel.example", None, "generic"),
        ("kontakt@beispiel.example", None, "generic"),
        ("juergen.mueller@beispiel.example", juergen, "personal")}
    assert {(r.origin, r.method, r.status) for r in rows} == \
        {("published", "home_page", "unchecked")}
    # anna@ could be Anna's - but there are two heads; k.lang@ is nobody's.
    assert counts["emails_unassigned"] == 2
    # The designer's mailbox is not the firm's.
    assert counts["emails_generic_of_another_domain"] == 1


def test_one_name_part_is_enough_when_the_firm_has_one_head(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    anna = head(engine, uid, "Anna", "Berg")
    home(engine, "beispiel.example",
         "<html><body><p>Schreiben Sie an anna@beispiel.example</p>"
         "</body></html>")
    run(engine)
    rows = sql(engine, "SELECT person_id FROM email")
    assert [r.person_id for r in rows] == [anna]


def test_an_address_known_is_left_as_it_is(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    juergen = head(engine, uid, "Jürgen", "Müller")
    address(engine, "juergen.mueller@beispiel.example", uid, juergen,
            origin="history", status="valid")
    home(engine, "beispiel.example")
    counts = run(engine)["counts"]
    row = addresses(engine)["juergen.mueller@beispiel.example"]
    assert (row.origin, row.status) == ("history", "valid")
    assert counts["emails_known"] == 1


def test_a_second_run_adds_nothing_and_a_new_page_is_a_new_run(engine):
    uid = firm(engine, "Beispiel Systemhaus", "beispiel.example")
    head(engine, uid, "Jürgen", "Müller")
    home(engine, "beispiel.example")
    run(engine)
    before = addresses(engine)
    assert run(engine, again=True)["counts"].get("emails_added_generic",
                                                 0) == 0
    assert addresses(engine) == before
    home(engine, "beispiel.example",
         "<html><body><p>service@beispiel.example</p></body></html>",
         when=datetime(2026, 12, 1, tzinfo=timezone.utc))
    report = run(engine)
    assert not report.get("already_done")
    assert "service@beispiel.example" in addresses(engine)


def test_a_zone_reads_its_firms_only(engine):
    inside = firm(engine, "Drinnen GmbH", "drinnen.example",
                  postcode="30159")
    firm(engine, "Draussen GmbH", "draussen.example", postcode="80331")
    for name in ("drinnen.example", "draussen.example"):
        home(engine, name, f"<html><body><p>info@{name}</p></body></html>")
    run(engine, codes={"30159"})
    assert {row.firma_uid for row in sql(
        engine, "SELECT firma_uid FROM email")} == {inside}
