"""The tables of the Lead Engine: one Postgres database with PostGIS.

The eleven tables of the plan (docs/lead-engine-platform-plan-2026-12-15.md,
part 11) and twenty more:

- company_merge: every merge of two companies, with its evidence, so it
  can be undone (Dafina, 15.12.2026);
- job_item: the single steps of every background job, so an interrupted
  job goes on where it stopped (lead_engine/jobs.py);
- page: the Impressum, Kontakt and home pages as they were read, whole
  (phase 4, 21.12.2026; the home pages since phase 5; Dafina, 15.12.2026:
  the pages are kept);
- industry_profile: the profiles a firm is judged against, as data, each
  version a row of its own (phase 5, docs/lead-engine-faza5-plan-
  2026-12-21.md, V5);
- email_check: every check of every address - when, by whom, what it
  answered - also the tries that said "try again later" (phase 6,
  docs/lead-engine-faza6-plan-2026-12-21.md, V5);
- postcode_area, export, export_row: the postcodes behind a region, and
  every list written for the team with the people on it (phase 7,
  docs/lead-engine-faza7-plan-2026-12-21.md, V3 and V8).
- export_review, export_review_row, instantly_push, instantly_push_row,
  campaign_status, send_approval: a list as a person approved it, every
  upload of it into Instantly with what became of each person, the status
  of the campaigns as seen, and Dafina's word that a campaign may start
  (phase 8, docs/lead-engine-faza8-plan-2026-12-21.md, V2, V3, V4, V10).
- refresh_run, refresh_step, run_request, routine_run, alert,
  quality_snapshot: the monthly refresh and its steps, the buttons pressed
  on a page, the routines of the schedule, what the monitor found wrong,
  and the numbers of every month (phase 9, docs/lead-engine-faza9-plan-
  2026-12-22.md, V1-V10).

Rules the database itself holds, whatever the code above it does:

- A company is its firma_uid, the id stamm.db gives it ('f-' and 12 hex
  digits). A row number is not an identity (AGENTS.md, 08.09.2026).
- One domain has one active company. A merged company stays as a row and
  points at the one it was merged into: nothing is deleted, no firma_uid is
  lost, and undoing a merge is taking the pointer away.
- An automatic merge needs strong evidence: the same register number at the
  same court, or the same domain. Name plus postal code, and Splink, may
  only propose; a person confirms (Dafina, 15.12.2026).
- A Prokurist is not stored (AGENTS.md, 26.11.2026 and 15.12.2026).
- One address is one row, in small letters, so nobody is written to twice.
  A checked address carries the date of its check, or the 90-day rule
  could not see it going stale.

The schema changes in numbered steps (lead_engine/migrations/), never by
rebuilding: this database keeps its history.
tests/test_lead_engine_schema.py checks that this file and the steps
describe the same schema.
"""
from datetime import datetime
from typing import Any, Optional

from geoalchemy2 import Geography
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, Float,
                        ForeignKey, Identity, Index, Integer, LargeBinary,
                        MetaData, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Fixed names for keys and constraints, so a step can name what it changes
# and a refused row says which rule refused it.
NAMES = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMES)
    type_annotation_map = {
        str: Text,
        int: BigInteger,
        bool: Boolean,
        float: Float,
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[Any]: JSONB,
    }


def _id():
    return mapped_column(BigInteger, Identity(), primary_key=True)


def _now():
    """A moment the database sets itself when the row is written."""
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _changed():
    return mapped_column(DateTime(timezone=True), server_default=func.now(),
                         onupdate=func.now())


def _json(empty="{}"):
    return mapped_column(JSONB, server_default=text(f"'{empty}'::jsonb"))


def _one_of(column, *words):
    listed = ", ".join(f"'{word}'" for word in words)
    return CheckConstraint(f"{column} IN ({listed})", name=column)


def _company():
    return mapped_column(ForeignKey("company.firma_uid"))


class Company(Base):
    """One firm."""
    __tablename__ = "company"

    firma_uid: Mapped[str] = mapped_column(primary_key=True)
    # What the id was first given for: the cleaned domain, or, for firms
    # taken over from stamm.db, the key they have there - unchanged.
    kennung: Mapped[str] = mapped_column(unique=True)
    # Small letters, no spaces around it, no "www.". Empty: no website.
    domain: Mapped[Optional[str]]
    legal_name: Mapped[Optional[str]]
    trading_name: Mapped[Optional[str]]
    legal_form: Mapped[Optional[str]]
    register_court: Mapped[Optional[str]]
    register_number: Mapped[Optional[str]]
    street: Mapped[Optional[str]]
    postcode: Mapped[Optional[str]]
    city: Mapped[Optional[str]]
    country: Mapped[str] = mapped_column(server_default="DE")
    phone: Mapped[Optional[str]]
    website: Mapped[Optional[str]]
    size_band: Mapped[Optional[str]]
    # Longitude and latitude (WGS 84); distances come out in metres.
    location: Mapped[Optional[Any]] = mapped_column(
        Geography("POINT", srid=4326, spatial_index=False))
    # Set: this row was merged into that company and counts as part of it.
    merged_into: Mapped[Optional[str]] = _company()
    first_seen: Mapped[datetime] = _now()
    last_seen: Mapped[datetime] = _now()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        CheckConstraint("firma_uid ~ '^f-[0-9a-f]{12}$'",
                        name="firma_uid_shape"),
        CheckConstraint("merged_into IS NULL OR merged_into <> firma_uid",
                        name="not_merged_into_itself"),
        CheckConstraint(
            r"domain IS NULL OR "
            r"(domain = lower(btrim(domain)) AND domain !~ '^www\.')",
            name="domain_is_clean"),
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country_two_letters"),
        Index("uq_company_active_domain", "domain", unique=True,
              postgresql_where=text(
                  "merged_into IS NULL AND domain IS NOT NULL")),
        Index("ix_company_postcode", "postcode"),
        Index("ix_company_legal_name", "legal_name"),
        Index("ix_company_register", "register_court", "register_number",
              postgresql_where=text("register_number IS NOT NULL")),
        Index("ix_company_merged_into", "merged_into",
              postgresql_where=text("merged_into IS NOT NULL")),
        Index("ix_company_location", "location", postgresql_using="gist"),
    )


class CompanyMerge(Base):
    """One merge of two companies, or the proposal for one."""
    __tablename__ = "company_merge"

    id: Mapped[int] = _id()
    primary_uid: Mapped[str] = _company()
    merged_uid: Mapped[str] = _company()
    # proposed: waits for a person. merged: in force. rejected: a person
    # said no, do not propose it again. undone: was in force, taken back.
    status: Mapped[str]
    evidence_kind: Mapped[str]
    evidence: Mapped[dict[str, Any]] = _json()
    # 'auto', or who confirmed, rejected or undid it.
    decided_by: Mapped[str] = mapped_column(server_default="auto")
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[Optional[datetime]]
    undone_at: Mapped[Optional[datetime]]
    undone_reason: Mapped[Optional[str]]

    __table_args__ = (
        _one_of("status", "proposed", "merged", "rejected", "undone"),
        _one_of("evidence_kind", "register", "domain", "name_postcode",
                "splink", "manual"),
        CheckConstraint("primary_uid <> merged_uid", name="two_companies"),
        CheckConstraint(
            "status <> 'merged' OR evidence_kind IN ('register', 'domain') "
            "OR decided_by <> 'auto'",
            name="automatic_needs_strong_evidence"),
        CheckConstraint("(status = 'undone') = (undone_at IS NOT NULL)",
                        name="undone_has_date"),
        Index("uq_company_merge_one_active", "merged_uid", unique=True,
              postgresql_where=text("status = 'merged'")),
        Index("ix_company_merge_primary_uid", "primary_uid"),
    )


class DiscoveryRun(Base):
    """One run of a source: what was asked, how far it got."""
    __tablename__ = "discovery_run"

    id: Mapped[int] = _id()
    source: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="running")
    params: Mapped[dict[str, Any]] = _json()
    counts: Mapped[dict[str, Any]] = _json()
    errors: Mapped[list[Any]] = _json("[]")
    started_at: Mapped[datetime] = _now()
    completed_at: Mapped[Optional[datetime]]

    __table_args__ = (
        _one_of("status", "running", "done", "failed", "stopped"),
        CheckConstraint("(status = 'running') = (completed_at IS NULL)",
                        name="completed_has_date"),
        Index("ix_discovery_run_source_started_at", "source", "started_at"),
    )


class SourceRecord(Base):
    """What one source said about one firm, as it came."""
    __tablename__ = "source_record"

    id: Mapped[int] = _id()
    # common_crawl, osm, overture, google_places, stamm, mailcom, website ...
    source: Mapped[str]
    # The id inside that source: an OSM node, an Overture place, a page.
    source_id: Mapped[str]
    firma_uid: Mapped[Optional[str]] = _company()
    domain: Mapped[Optional[str]]
    url: Mapped[Optional[str]]
    # The postal code THIS source gives. A firm belongs to a zone through
    # the sources that place it there, and the zone report says which.
    postcode: Mapped[Optional[str]]
    crawl: Mapped[Optional[str]]
    fetched_at: Mapped[Optional[datetime]]
    content_digest: Mapped[Optional[str]]
    raw: Mapped[dict[str, Any]] = _json()
    discovery_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("discovery_run.id"))
    created_at: Mapped[datetime] = _now()
    # When a reading of the source last saw it, changed or not (phase 9,
    # V4): a place a newer reading no longer has keeps its row and an older
    # date. Empty: not read since phase 9.
    last_seen_at: Mapped[Optional[datetime]]

    __table_args__ = (
        UniqueConstraint("source", "source_id"),
        Index("ix_source_record_firma_uid", "firma_uid"),
        Index("ix_source_record_domain", "domain"),
        Index("ix_source_record_postcode", "postcode"),
        Index("ix_source_record_discovery_run_id", "discovery_run_id"),
    )


class Person(Base):
    """One person at the head of one firm."""
    __tablename__ = "person"

    id: Mapped[int] = _id()
    firma_uid: Mapped[str] = _company()
    full_name: Mapped[str]
    # How one person is recognised inside one firm: the name in small
    # letters, without titles.
    name_key: Mapped[str]
    first_name: Mapped[Optional[str]]
    last_name: Mapped[Optional[str]]
    title: Mapped[Optional[str]]
    salutation: Mapped[Optional[str]]
    # The role as the page writes it, and the group it counts as.
    role: Mapped[str]
    role_group: Mapped[str]
    # impressum, or another page of the firm (team, management), or history.
    found_on: Mapped[str] = mapped_column(server_default="impressum")
    source_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_record.id"))
    first_seen: Mapped[datetime] = _now()
    last_seen: Mapped[datetime] = _now()
    # No longer on the firm's newest page: perhaps gone. Never deleted.
    left_flag: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        UniqueConstraint("firma_uid", "name_key"),
        CheckConstraint("name_key = lower(name_key)", name="name_key_lower"),
        CheckConstraint("role_group <> 'prokurist'", name="no_prokurist"),
        Index("ix_person_role_group", "role_group"),
        Index("ix_person_source_record_id", "source_record_id"),
    )


class ProfileResult(Base):
    """Whether a firm fits an industry profile, and who judged it."""
    __tablename__ = "profile_result"

    id: Mapped[int] = _id()
    firma_uid: Mapped[str] = _company()
    profile: Mapped[str]
    profile_version: Mapped[int] = mapped_column(Integer, server_default="1")
    # No row at all: not checked. Only "yes" may go into a campaign.
    result: Mapped[str]
    # rules, embedding, ai, or history (taken over from the old chain).
    method: Mapped[str]
    reason: Mapped[Optional[str]]
    checked_at: Mapped[datetime] = _now()
    # What the judgment rests on (phase 5): the page read, the score of
    # the first stage, the AI's whole answer with its tokens and cost. An
    # answer that was paid for is kept, and never asked for again.
    evidence: Mapped[dict[str, Any]] = _json()

    __table_args__ = (
        UniqueConstraint("firma_uid", "profile", "profile_version"),
        _one_of("result", "yes", "no", "unsure"),
        Index("ix_profile_result_profile_result", "profile", "result"),
    )


class IndustryProfile(Base):
    """One version of one profile a firm is judged against (phase 5, V5).

    A version is never changed once a firm was judged with it: a new rule is
    a new version, a row of its own, and the judgments of the older one
    stay. Only the threshold of the first stage (embedding_threshold) is
    set later, once it was measured; it moves no judgment already made.
    """
    __tablename__ = "industry_profile"

    id: Mapped[int] = _id()
    # it, prozess, unternehmensberater - or not_automation_provider, the
    # check whether a firm sells automation itself.
    key: Mapped[str]
    version: Mapped[int] = mapped_column(Integer)
    # industry: does the firm fit? automation: is it a competitor?
    kind: Mapped[str]
    name: Mapped[str]
    # The OSM tags and Overture categories that bring a firm to this
    # profile: they decide which profiles a firm is judged for, not the
    # judgment (AGENTS.md, 03.09.2026).
    osm_tags: Mapped[list[Any]] = _json("[]")
    overture_categories: Mapped[list[Any]] = _json("[]")
    overture_exclude: Mapped[list[Any]] = _json("[]")
    # The rules of the first stage: the words that say "no" by themselves,
    # and the hint the AI gets for some categories.
    rules: Mapped[dict[str, Any]] = _json()
    # The question for the AI (second stage), and what the first stage's
    # language model compares a page with.
    ai_question: Mapped[str]
    description: Mapped[str]
    # Ask the automation check after a "yes" of this profile.
    automation_check: Mapped[bool] = mapped_column(
        server_default=text("false"))
    # Empty until measured: then the first stage says "no" below it.
    embedding_model: Mapped[Optional[str]]
    embedding_threshold: Mapped[Optional[float]]
    threshold_set_at: Mapped[Optional[datetime]]
    threshold_note: Mapped[Optional[str]]
    created_at: Mapped[datetime] = _now()

    __table_args__ = (
        UniqueConstraint("key", "version"),
        _one_of("kind", "industry", "automation"),
        CheckConstraint("version >= 1", name="version_from_1"),
        CheckConstraint(
            "(embedding_threshold IS NULL) = (embedding_model IS NULL) AND "
            "(embedding_threshold IS NULL) = (threshold_set_at IS NULL)",
            name="threshold_with_model_and_date"),
    )


class DomainMail(Base):
    """What is known about the mail of one domain."""
    __tablename__ = "domain_mail"

    # The domain the mail lives on. For one firm in ten that is not the
    # domain of the website (phase 0, test 0.3).
    domain: Mapped[str] = mapped_column(primary_key=True)
    mx_host: Mapped[Optional[str]]
    provider: Mapped[Optional[str]]
    # Empty: not probed. True: the server accepts every address, so no
    # single mailbox can be confirmed there.
    catch_all: Mapped[Optional[bool]]
    learned_format: Mapped[Optional[str]]
    format_confidence: Mapped[Optional[float]]
    format_evidence: Mapped[dict[str, Any]] = _json()
    last_probe: Mapped[Optional[datetime]]
    # When DNS was last asked for the mail server (phase 6). Set with an
    # empty mx_host: the domain has no mail server. Empty: never asked, or
    # DNS did not answer.
    mx_checked_at: Mapped[Optional[datetime]]
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        CheckConstraint("domain = lower(btrim(domain))", name="domain_lower"),
        CheckConstraint(
            "format_confidence IS NULL OR "
            "(format_confidence >= 0 AND format_confidence <= 1)",
            name="confidence_between_0_and_1"),
    )


class Email(Base):
    """One address: found on a page, built from a format, or from history."""
    __tablename__ = "email"

    id: Mapped[int] = _id()
    address: Mapped[str] = mapped_column(unique=True)
    person_id: Mapped[Optional[int]] = mapped_column(ForeignKey("person.id"))
    firma_uid: Mapped[Optional[str]] = _company()
    # personal: the address of one person. generic: info@, kontakt@ ... -
    # kept as the firm's contact, never given out as a person's address.
    kind: Mapped[str]
    origin: Mapped[str]
    # Which format built it, or which page showed it.
    method: Mapped[Optional[str]]
    confidence: Mapped[Optional[float]]
    status: Mapped[str] = mapped_column(server_default="unchecked")
    checked_by: Mapped[Optional[str]]
    last_check: Mapped[Optional[datetime]]
    source_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_record.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        CheckConstraint("address = lower(btrim(address))",
                        name="address_lower"),
        CheckConstraint("position('@' in address) > 1", name="address_has_at"),
        _one_of("kind", "personal", "generic"),
        _one_of("origin", "published", "generated", "dropcontact", "history"),
        _one_of("status", "unchecked", "valid", "catch_all", "invalid",
                "risky", "unknown", "bounced"),
        CheckConstraint("(kind = 'personal') = (person_id IS NOT NULL)",
                        name="personal_has_person"),
        CheckConstraint("status = 'unchecked' OR last_check IS NOT NULL",
                        name="checked_has_date"),
        Index("ix_email_status", "status"),
        Index("ix_email_person_id", "person_id"),
        Index("ix_email_firma_uid", "firma_uid"),
        Index("ix_email_source_record_id", "source_record_id"),
    )


class EmailCheck(Base):
    """One check of one address: when, by whom, and what it answered
    (phase 6, V5).

    The email row keeps the newest answer; this table keeps every one, also
    the tries that came back "try again later". The limits per mail domain
    and per provider (V7) are counted here, so a new start of a run keeps
    them, and every status can be traced to the check it rests on.
    """
    __tablename__ = "email_check"

    id: Mapped[int] = _id()
    email_id: Mapped[int] = mapped_column(ForeignKey("email.id"))
    # The domain of the address, and who ran its mail at the time.
    mail_domain: Mapped[str]
    provider: Mapped[Optional[str]]
    # reacher: the mail server was asked, without sending mail.
    # dropcontact: Dropcontact's answer. instantly: a sent mail came back.
    # domain: the address itself was not asked - its domain is known to
    # take every address (catch-all).
    checker: Mapped[str]
    outcome: Mapped[str]
    # The answer was "try again later" (greylisting, 4xx, no answer in
    # time): the address keeps its status and is asked again at retry_at.
    temporary: Mapped[bool] = mapped_column(server_default=text("false"))
    retry_at: Mapped[Optional[datetime]]
    checked_at: Mapped[datetime] = _now()
    # The run that made it, "run-<id>" of discovery_run, when a run did.
    run_key: Mapped[Optional[str]]
    raw: Mapped[dict[str, Any]] = _json()
    created_at: Mapped[datetime] = _now()

    __table_args__ = (
        CheckConstraint("mail_domain = lower(btrim(mail_domain))",
                        name="mail_domain_lower"),
        _one_of("checker", "reacher", "dropcontact", "instantly", "domain"),
        _one_of("outcome", "valid", "catch_all", "invalid", "risky",
                "unknown", "bounced"),
        CheckConstraint("NOT temporary OR "
                        "(outcome = 'unknown' AND retry_at IS NOT NULL)",
                        name="temporary_is_unknown_with_a_retry"),
        Index("ix_email_check_email_id", "email_id"),
        Index("ix_email_check_mail_domain", "mail_domain", "checked_at"),
        Index("ix_email_check_provider", "provider", "checked_at"),
        Index("ix_email_check_run_key", "run_key"),
    )


class SendEvent(Base):
    """What happened to one sent email, as Instantly reports it."""
    __tablename__ = "send_event"

    id: Mapped[int] = _id()
    address: Mapped[str]
    email_id: Mapped[Optional[int]] = mapped_column(ForeignKey("email.id"))
    firma_uid: Mapped[Optional[str]] = _company()
    campaign_id: Mapped[str]
    campaign_name: Mapped[Optional[str]]
    event: Mapped[str]
    occurred_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(server_default="instantly")
    raw: Mapped[dict[str, Any]] = _json()
    created_at: Mapped[datetime] = _now()

    __table_args__ = (
        UniqueConstraint("source", "campaign_id", "address", "event",
                         "occurred_at", name="uq_send_event_once"),
        CheckConstraint("address = lower(btrim(address))",
                        name="address_lower"),
        _one_of("event", "sent", "delivered", "bounced", "replied",
                "unsubscribed"),
        Index("ix_send_event_address", "address"),
        Index("ix_send_event_email_id", "email_id"),
        Index("ix_send_event_firma_uid", "firma_uid"),
    )


class Search(Base):
    """A saved search: a set of filters, not a new collection run."""
    __tablename__ = "search"

    id: Mapped[int] = _id()
    name: Mapped[str] = mapped_column(unique=True)
    # Region, profiles, roles, email quality, exclusions.
    filters: Mapped[dict[str, Any]] = _json()
    created_by: Mapped[Optional[str]]
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()
    # Set: put aside. A search is never deleted - its exports point at it
    # (phase 7, V9).
    archived_at: Mapped[Optional[datetime]]


class PostcodeArea(Base):
    """One postcode and one place it covers, with where it lies (phase 7,
    V3): what turns a city, a radius, a Bundesland or a Kreis into a list
    of postcodes. Read from a file (GeoNames, or the table of the old chain,
    pipeline/daten/plz_koordinaten.csv); one postcode can cover several
    places."""
    __tablename__ = "postcode_area"

    id: Mapped[int] = _id()
    country: Mapped[str] = mapped_column(server_default="DE")
    postcode: Mapped[str]
    place: Mapped[str]
    # Bundesland and Kreis: only the GeoNames file has them.
    state: Mapped[Optional[str]]
    district: Mapped[Optional[str]]
    lat: Mapped[Optional[float]]
    lon: Mapped[Optional[float]]
    # geonames, plz_koordinaten - the file it was read from.
    source: Mapped[str]
    loaded_at: Mapped[datetime] = _now()

    __table_args__ = (
        UniqueConstraint("source", "country", "postcode", "place"),
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country_two_letters"),
        CheckConstraint("btrim(postcode) <> '' AND btrim(place) <> ''",
                        name="postcode_and_place"),
        Index("ix_postcode_area_postcode", "postcode"),
        Index("ix_postcode_area_state", "state"),
        Index("ix_postcode_area_district", "district"),
    )


class Export(Base):
    """One list written for the team (phase 7, V8): who wrote it, when,
    with which filters, and how many rows went to which sheet. Kept for
    good: without it nobody knows who is on a list already (V7), and phase
    8 has nothing to take its lists from."""
    __tablename__ = "export"

    id: Mapped[int] = _id()
    search_id: Mapped[Optional[int]] = mapped_column(ForeignKey("search.id"))
    # The search's name when it was written, or the name given to it.
    name: Mapped[str]
    # One industry profile: a list is for one offer.
    profile: Mapped[str]
    filters: Mapped[dict[str, Any]] = _json()
    created_by: Mapped[Optional[str]]
    created_at: Mapped[datetime] = _now()
    # The file, as a path below the folder of the exports.
    file_name: Mapped[str]
    format: Mapped[str]
    counts: Mapped[dict[str, Any]] = _json()
    # How fresh what it rests on was: the blocklist, the Instantly history.
    freshness: Mapped[dict[str, Any]] = _json()

    __table_args__ = (
        _one_of("profile", "it", "prozess", "unternehmensberater"),
        _one_of("format", "xlsx", "csv"),
        Index("ix_export_search_id", "search_id"),
    )


class ExportRow(Base):
    """One person of one export, and the sheet it went to."""
    __tablename__ = "export_row"

    id: Mapped[int] = _id()
    export_id: Mapped[int] = mapped_column(ForeignKey("export.id"))
    # send: "Versandfertig". The others are the sheets a row is moved to,
    # with its reason (V3, V6, V7): nothing is dropped without a trace.
    sheet: Mapped[str]
    firma_uid: Mapped[Optional[str]] = _company()
    person_id: Mapped[Optional[int]] = mapped_column(ForeignKey("person.id"))
    email_id: Mapped[Optional[int]] = mapped_column(ForeignKey("email.id"))
    address: Mapped[Optional[str]]
    reason: Mapped[Optional[str]]

    __table_args__ = (
        _one_of("sheet", "send", "impressum_only", "catch_all", "contacted",
                "listed", "prozess"),
        CheckConstraint("address IS NULL OR address = lower(btrim(address))",
                        name="address_lower"),
        Index("ix_export_row_export_id", "export_id"),
        Index("ix_export_row_address", "address"),
        Index("ix_export_row_person_id", "person_id"),
    )


class ExportReview(Base):
    """A list after a person has looked at it (phase 8, V2): the file as it
    was approved - its name and its fingerprint - who approved it, and when.
    Only the rows of an approved file can go to Instantly; a file changed
    after the approval is no longer the one approved."""
    __tablename__ = "export_review"

    id: Mapped[int] = _id()
    export_id: Mapped[int] = mapped_column(ForeignKey("export.id"))
    # The file, as a path below the folder of the exports.
    file_name: Mapped[str]
    file_digest: Mapped[str]
    reviewed_by: Mapped[str]
    reviewed_at: Mapped[datetime] = _now()
    counts: Mapped[dict[str, Any]] = _json()

    __table_args__ = (
        CheckConstraint("file_digest ~ '^sha256:[0-9a-f]{64}$'",
                        name="file_digest_sha256"),
        CheckConstraint("btrim(reviewed_by) <> ''", name="reviewed_by_named"),
        Index("ix_export_review_export_id", "export_id"),
    )


class ExportReviewRow(Base):
    """One row of an approved list: the export's row it is, and the Anrede
    the person left in the file."""
    __tablename__ = "export_review_row"

    id: Mapped[int] = _id()
    review_id: Mapped[int] = mapped_column(ForeignKey("export_review.id"))
    export_row_id: Mapped[int] = mapped_column(ForeignKey("export_row.id"))
    # The line of the sheet "Versandfertig" it stood on.
    line: Mapped[int] = mapped_column(Integer)
    address: Mapped[str]
    anrede: Mapped[str]

    __table_args__ = (
        UniqueConstraint("review_id", "export_row_id"),
        CheckConstraint("address = lower(btrim(address))",
                        name="address_lower"),
        CheckConstraint("btrim(anrede) <> ''", name="anrede_filled"),
        Index("ix_export_review_row_review_id", "review_id"),
    )


class InstantlyPush(Base):
    """One upload of an approved list into one campaign of Instantly (phase
    8, V3): which campaign, in which state it was, who asked, and how it
    ended. An upload never starts a campaign (AGENTS.md, 17.08.2026)."""
    __tablename__ = "instantly_push"

    id: Mapped[int] = _id()
    review_id: Mapped[int] = mapped_column(ForeignKey("export_review.id"))
    campaign_id: Mapped[str]
    campaign_name: Mapped[Optional[str]]
    # The campaign's status when the upload began (0 Draft, 2 Paused).
    campaign_status: Mapped[Optional[int]] = mapped_column(Integer)
    pushed_by: Mapped[str]
    started_at: Mapped[datetime] = _now()
    completed_at: Mapped[Optional[datetime]]
    # running, done; stopped: a check stopped it on the way (the campaign
    # was started, the file changed ...); failed: Instantly refused.
    status: Mapped[str] = mapped_column(server_default="running")
    counts: Mapped[dict[str, Any]] = _json()
    error: Mapped[Optional[str]]

    __table_args__ = (
        _one_of("status", "running", "done", "stopped", "failed"),
        CheckConstraint("btrim(pushed_by) <> ''", name="pushed_by_named"),
        Index("ix_instantly_push_review_id", "review_id"),
        Index("ix_instantly_push_campaign_id", "campaign_id"),
    )


class InstantlyPushRow(Base):
    """One person of one upload, and what became of them."""
    __tablename__ = "instantly_push_row"

    id: Mapped[int] = _id()
    push_id: Mapped[int] = mapped_column(ForeignKey("instantly_push.id"))
    review_row_id: Mapped[int] = mapped_column(
        ForeignKey("export_review_row.id"))
    firma_uid: Mapped[Optional[str]] = _company()
    person_id: Mapped[Optional[int]] = mapped_column(ForeignKey("person.id"))
    email_id: Mapped[Optional[int]] = mapped_column(ForeignKey("email.id"))
    address: Mapped[str]
    # An address of our engine, not confirmed by Dropcontact: the first
    # sends and the bounce limit count these (V7).
    engine: Mapped[bool] = mapped_column(server_default="false")
    # pending: about to go; uploaded: Instantly took it; not_added:
    # Instantly left it out (it has it, blocklist, duplicate); dropped: our
    # checks took it out; held: our limits keep it back for a later upload
    # (V7); failed: its batch was refused.
    outcome: Mapped[str] = mapped_column(server_default="pending")
    reason: Mapped[Optional[str]]
    batch: Mapped[Optional[int]] = mapped_column(Integer)
    # Instantly's id of the contact, when it took it.
    lead_id: Mapped[Optional[str]]
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        UniqueConstraint("push_id", "review_row_id"),
        _one_of("outcome", "pending", "uploaded", "not_added", "dropped",
                "held", "failed"),
        CheckConstraint("address = lower(btrim(address))",
                        name="address_lower"),
        Index("ix_instantly_push_row_push_id", "push_id"),
        Index("ix_instantly_push_row_address", "address"),
        Index("ix_instantly_push_row_person_id", "person_id"),
    )


class CampaignStatus(Base):
    """The status of a campaign of Instantly each time it was seen to change
    (phase 8, V10): 0 Draft, 1 Active, 2 Paused, 3 Completed, 4 Running
    Subsequences, -1 Accounts Unhealthy, -2 Bounce Protect, -99 Account
    Suspended."""
    __tablename__ = "campaign_status"

    id: Mapped[int] = _id()
    campaign_id: Mapped[str]
    name: Mapped[Optional[str]]
    status: Mapped[int] = mapped_column(Integer)
    seen_at: Mapped[datetime] = _now()
    # history: the reading of Instantly; push: an upload, before a batch;
    # status: the hourly look at the campaigns of the schedule (phase 9).
    source: Mapped[str]

    __table_args__ = (
        _one_of("source", "history", "push", "status"),
        Index("ix_campaign_status_campaign_id", "campaign_id", "seen_at"),
    )


class SendApproval(Base):
    """Dafina's word that a campaign may start (phase 8, V4): written down,
    it starts nothing. A campaign with contacts of the Lead Engine that is
    seen active without it is shown at once (AGENTS.md, 17.08.2026)."""
    __tablename__ = "send_approval"

    id: Mapped[int] = _id()
    campaign_id: Mapped[str]
    approved_by: Mapped[str]
    approved_at: Mapped[datetime] = _now()
    note: Mapped[Optional[str]]
    withdrawn_at: Mapped[Optional[datetime]]
    withdrawn_by: Mapped[Optional[str]]

    __table_args__ = (
        CheckConstraint("btrim(approved_by) <> ''", name="approved_by_named"),
        Index("ix_send_approval_campaign_id", "campaign_id"),
    )


class RefreshRun(Base):
    """One refresh of the whole index (phase 9, V1-V3): the month's, or one
    a person asked for on a page. What was new at the sources is kept with
    it, so a run that is cut off goes on with the same versions."""
    __tablename__ = "refresh_run"

    id: Mapped[int] = _id()
    # month-2027-01, or request-<id of the run_request>.
    key: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    # running; done; stopped: a step failed its last try and waits for a
    # person (werkzeuge/lead-engine-monthly.py resume).
    status: Mapped[str] = mapped_column(server_default="running")
    releases: Mapped[dict[str, Any]] = _json()
    counts: Mapped[dict[str, Any]] = _json()
    requested_by: Mapped[Optional[str]]
    started_at: Mapped[datetime] = _now()
    completed_at: Mapped[Optional[datetime]]

    __table_args__ = (
        _one_of("kind", "monthly", "requested"),
        _one_of("status", "running", "done", "stopped"),
        CheckConstraint("(status = 'running') = (completed_at IS NULL)",
                        name="completed_has_date"),
    )


class RefreshStep(Base):
    """One step of a refresh: which command, how it ended, how often it was
    tried. Only free steps that touch nobody outside are ever here (V2)."""
    __tablename__ = "refresh_step"

    id: Mapped[int] = _id()
    refresh_run_id: Mapped[int] = mapped_column(ForeignKey("refresh_run.id"))
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str]
    # pending; done; skipped: nothing new for it; failed: its last try
    # failed too.
    status: Mapped[str] = mapped_column(server_default="pending")
    # The failed tries; a start that was only not finished is no try.
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    not_before: Mapped[Optional[datetime]]
    started_at: Mapped[Optional[datetime]]
    finished_at: Mapped[Optional[datetime]]
    exit_code: Mapped[Optional[int]] = mapped_column(Integer)
    counts: Mapped[dict[str, Any]] = _json()
    error: Mapped[Optional[str]]
    # The output of its commands, below laeufe/lead-engine/phase9/.
    log_file: Mapped[Optional[str]]

    __table_args__ = (
        UniqueConstraint("refresh_run_id", "name"),
        UniqueConstraint("refresh_run_id", "position"),
        _one_of("status", "pending", "done", "skipped", "failed"),
        Index("ix_refresh_step_refresh_run_id", "refresh_run_id"),
    )


class RunRequest(Base):
    """A button pressed on a page (phase 9, V9): it only asks. The schedule
    does the work at its next start, and only free work."""
    __tablename__ = "run_request"

    id: Mapped[int] = _id()
    action: Mapped[str]
    requested_by: Mapped[str]
    requested_at: Mapped[datetime] = _now()
    taken_at: Mapped[Optional[datetime]]
    finished_at: Mapped[Optional[datetime]]
    outcome: Mapped[Optional[str]]

    __table_args__ = (
        _one_of("action", "refresh", "instantly", "backup", "monitor"),
        CheckConstraint("btrim(requested_by) <> ''",
                        name="requested_by_named"),
        Index("ix_run_request_open", "id",
              postgresql_where=text("finished_at IS NULL")),
    )


class RoutineRun(Base):
    """One run of a routine of the schedule (phase 9): the day's backup,
    the hourly look at the campaigns of Instantly, the daily reading, the
    recheck of addresses about to be used, the monitor."""
    __tablename__ = "routine_run"

    id: Mapped[int] = _id()
    name: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="running")
    counts: Mapped[dict[str, Any]] = _json()
    error: Mapped[Optional[str]]
    request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("run_request.id"))
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[Optional[datetime]]

    __table_args__ = (
        _one_of("name", "backup", "instantly_status", "instantly_read",
                "recheck", "monitor"),
        _one_of("status", "running", "done", "failed", "skipped"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)",
                        name="finished_has_date"),
        Index("ix_routine_run_name_started_at", "name", "started_at"),
    )


class Alert(Base):
    """Something the monitor found wrong (phase 9, V6), kept once while it
    lasts: when it was first and last seen, and whether it was told. Its
    text has numbers, never the name of a person."""
    __tablename__ = "alert"

    id: Mapped[int] = _id()
    kind: Mapped[str]
    # What exactly: a step, a campaign; empty when the kind says it all.
    key: Mapped[str] = mapped_column(server_default="")
    message: Mapped[str]
    numbers: Mapped[dict[str, Any]] = _json()
    first_seen: Mapped[datetime] = _now()
    last_seen: Mapped[datetime] = _now()
    times: Mapped[int] = mapped_column(Integer, server_default="1")
    notified_at: Mapped[Optional[datetime]]
    resolved_at: Mapped[Optional[datetime]]

    __table_args__ = (
        Index("uq_alert_open", "kind", "key", unique=True,
              postgresql_where=text("resolved_at IS NULL")),
        Index("ix_alert_last_seen", "last_seen"),
    )


class QualitySnapshot(Base):
    """The numbers of a month (phase 9, V8): part 15 of the plan, the costs
    and the use of the services. Taken at the end of every refresh, so the
    months can be set side by side."""
    __tablename__ = "quality_snapshot"

    id: Mapped[int] = _id()
    month: Mapped[str]
    taken_at: Mapped[datetime] = _now()
    refresh_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("refresh_run.id"))
    metrics: Mapped[dict[str, Any]] = _json()
    costs: Mapped[dict[str, Any]] = _json()
    usage: Mapped[dict[str, Any]] = _json()

    __table_args__ = (
        CheckConstraint("month ~ '^[0-9]{4}-[0-9]{2}$'", name="month_shape"),
        Index("ix_quality_snapshot_month", "month", "taken_at"),
    )


class CrawlJob(Base):
    """One visit of a firm's live website: for its Impressum (phase 4), or
    only for its home page (phase 5)."""
    __tablename__ = "crawl_job"

    id: Mapped[int] = _id()
    domain: Mapped[str]
    url: Mapped[str]
    kind: Mapped[str] = mapped_column(server_default="impressum")
    status: Mapped[str] = mapped_column(server_default="pending")
    retries: Mapped[int] = mapped_column(Integer, server_default="0")
    http_status: Mapped[Optional[int]] = mapped_column(Integer)
    last_error: Mapped[Optional[str]]
    not_before: Mapped[Optional[datetime]]
    crawled_at: Mapped[Optional[datetime]]
    content_digest: Mapped[Optional[str]]
    source_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_record.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _changed()

    __table_args__ = (
        UniqueConstraint("url", "kind"),
        _one_of("kind", "impressum", "home"),
        _one_of("status", "pending", "done", "failed", "skipped"),
        Index("ix_crawl_job_domain", "domain"),
        Index("ix_crawl_job_pending", "id",
              postgresql_where=text("status = 'pending'")),
        Index("ix_crawl_job_source_record_id", "source_record_id"),
    )


class Page(Base):
    """One page of a firm's website as it was read: from Common Crawl's
    archive or from the website itself. Kept whole, so that a new rule can
    read it again without visiting anybody (Dafina, 15.12.2026)."""
    __tablename__ = "page"

    id: Mapped[int] = _id()
    domain: Mapped[str]
    url: Mapped[str]
    # What the page was read as: the Impressum, the Kontakt page, or the
    # home page (phase 5: what a firm offers, for its profile).
    kind: Mapped[str]
    # archive: Common Crawl. live: the website itself.
    origin: Mapped[str]
    # Where the record lies in the archive (archive pages only).
    crawl: Mapped[Optional[str]]
    warc_filename: Mapped[Optional[str]]
    warc_offset: Mapped[Optional[int]]
    warc_length: Mapped[Optional[int]]
    http_status: Mapped[int] = mapped_column(Integer)
    # "sha256:" and the SHA-256 of the HTML as UTF-8: the same text read
    # twice, as the same kind of page, is one row.
    content_digest: Mapped[str]
    # The HTML as UTF-8 text, gzip-compressed, and its size before.
    html_gzip: Mapped[bytes] = mapped_column(LargeBinary)
    html_bytes: Mapped[int] = mapped_column(Integer)
    # When the page was fetched: by Common Crawl, or by us.
    fetched_at: Mapped[datetime]
    created_at: Mapped[datetime] = _now()
    # Common Crawl's digest of the record (archive pages, phase 9, V4): a
    # newer capture of the same address with the same digest is the same
    # text, and is not fetched again.
    archive_digest: Mapped[Optional[str]]

    __table_args__ = (
        # One row per address, text and kind: a website of one page has its
        # Impressum on the home page, and keeps it as both.
        UniqueConstraint("url", "content_digest", "kind"),
        _one_of("kind", "impressum", "kontakt", "home"),
        _one_of("origin", "archive", "live"),
        CheckConstraint(
            r"domain = lower(btrim(domain)) AND domain !~ '^www\.'",
            name="domain_is_clean"),
        CheckConstraint(
            "origin = 'live' OR (crawl IS NOT NULL AND warc_filename IS NOT "
            "NULL AND warc_offset IS NOT NULL AND warc_length IS NOT NULL)",
            name="archive_page_has_its_place"),
        CheckConstraint("content_digest ~ '^sha256:[0-9a-f]{64}$'",
                        name="digest_shape"),
        Index("ix_page_domain_kind", "domain", "kind"),
        Index("ix_page_warc", "warc_filename", "warc_offset",
              postgresql_where=text("origin = 'archive'")),
    )


class SuppressionList(Base):
    """Who is not written to, and which list says so."""
    __tablename__ = "suppression_list"

    id: Mapped[int] = _id()
    kind: Mapped[str]
    # The address, the domain, or the firma_uid.
    value: Mapped[str]
    reason: Mapped[str]
    # gesperrt-oliver.txt, sperrliste-global.yaml, instantly, manual ...
    source: Mapped[str]
    added_at: Mapped[datetime] = _now()
    # Who added it by hand, on the page of the exclusions (phase 7, V9).
    added_by: Mapped[Optional[str]]

    __table_args__ = (
        UniqueConstraint("kind", "value", "source"),
        _one_of("kind", "email", "domain", "company"),
        CheckConstraint("value = lower(btrim(value))", name="value_lower"),
    )


class JobItem(Base):
    """One step of one background job."""
    __tablename__ = "job_item"

    id: Mapped[int] = _id()
    job_kind: Mapped[str]
    job_key: Mapped[str]
    item_key: Mapped[str]
    payload: Mapped[dict[str, Any]] = _json()
    status: Mapped[str] = mapped_column(server_default="pending")
    # Finished tries: done, or failed with an error. A try that was cut off
    # (the worker died) leaves no trace and does not count.
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    not_before: Mapped[Optional[datetime]]
    result: Mapped[Optional[dict[str, Any]]]
    last_error: Mapped[Optional[str]]
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[Optional[datetime]]

    __table_args__ = (
        UniqueConstraint("job_kind", "job_key", "item_key"),
        _one_of("status", "pending", "done", "failed"),
        Index("ix_job_item_pending", "job_kind", "job_key", "id",
              postgresql_where=text("status = 'pending'")),
    )
