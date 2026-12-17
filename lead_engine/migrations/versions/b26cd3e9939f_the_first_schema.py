"""The first schema: the thirteen tables of the Lead Engine.

Step: b26cd3e9939f
After: (nothing - this is the first step)
Written: 2026-12-15

Written by "python -m lead_engine.migrate new" from lead_engine/models.py,
then read and adjusted by hand: PostGIS is switched on first, because the
column company.location needs its type "geography".
"""
from alembic import op
import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'b26cd3e9939f'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # company.location is a PostGIS type, so the extension has to be there
    # before the first table. The database image brings it along
    # (deploy/Dockerfile.lead-engine-db).
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table('company',
    sa.Column('firma_uid', sa.Text(), nullable=False),
    sa.Column('kennung', sa.Text(), nullable=False),
    sa.Column('domain', sa.Text(), nullable=True),
    sa.Column('legal_name', sa.Text(), nullable=True),
    sa.Column('trading_name', sa.Text(), nullable=True),
    sa.Column('legal_form', sa.Text(), nullable=True),
    sa.Column('register_court', sa.Text(), nullable=True),
    sa.Column('register_number', sa.Text(), nullable=True),
    sa.Column('street', sa.Text(), nullable=True),
    sa.Column('postcode', sa.Text(), nullable=True),
    sa.Column('city', sa.Text(), nullable=True),
    sa.Column('country', sa.Text(), server_default='DE', nullable=False),
    sa.Column('phone', sa.Text(), nullable=True),
    sa.Column('website', sa.Text(), nullable=True),
    sa.Column('size_band', sa.Text(), nullable=True),
    sa.Column('location', geoalchemy2.types.Geography(geometry_type='POINT', srid=4326, dimension=2, spatial_index=False, from_text='ST_GeogFromText', name='geography'), nullable=True),
    sa.Column('merged_into', sa.Text(), nullable=True),
    sa.Column('first_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("country ~ '^[A-Z]{2}$'", name=op.f('ck_company_country_two_letters')),
    sa.CheckConstraint("domain IS NULL OR (domain = lower(btrim(domain)) AND domain !~ '^www\\.')", name=op.f('ck_company_domain_is_clean')),
    sa.CheckConstraint("firma_uid ~ '^f-[0-9a-f]{12}$'", name=op.f('ck_company_firma_uid_shape')),
    sa.CheckConstraint('merged_into IS NULL OR merged_into <> firma_uid', name=op.f('ck_company_not_merged_into_itself')),
    sa.ForeignKeyConstraint(['merged_into'], ['company.firma_uid'], name=op.f('fk_company_merged_into')),
    sa.PrimaryKeyConstraint('firma_uid', name=op.f('pk_company')),
    sa.UniqueConstraint('kennung', name=op.f('uq_company_kennung'))
    )
    op.create_index('ix_company_legal_name', 'company', ['legal_name'], unique=False)
    op.create_index('ix_company_location', 'company', ['location'], unique=False, postgresql_using='gist')
    op.create_index('ix_company_merged_into', 'company', ['merged_into'], unique=False, postgresql_where=sa.text('merged_into IS NOT NULL'))
    op.create_index('ix_company_postcode', 'company', ['postcode'], unique=False)
    op.create_index('ix_company_register', 'company', ['register_court', 'register_number'], unique=False, postgresql_where=sa.text('register_number IS NOT NULL'))
    op.create_index('uq_company_active_domain', 'company', ['domain'], unique=True, postgresql_where=sa.text('merged_into IS NULL AND domain IS NOT NULL'))
    op.create_table('discovery_run',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='running', nullable=False),
    sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('errors', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'running') = (completed_at IS NULL)", name=op.f('ck_discovery_run_completed_has_date')),
    sa.CheckConstraint("status IN ('running', 'done', 'failed', 'stopped')", name=op.f('ck_discovery_run_status')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_discovery_run'))
    )
    op.create_index('ix_discovery_run_source_started_at', 'discovery_run', ['source', 'started_at'], unique=False)
    op.create_table('domain_mail',
    sa.Column('domain', sa.Text(), nullable=False),
    sa.Column('mx_host', sa.Text(), nullable=True),
    sa.Column('provider', sa.Text(), nullable=True),
    sa.Column('catch_all', sa.Boolean(), nullable=True),
    sa.Column('learned_format', sa.Text(), nullable=True),
    sa.Column('format_confidence', sa.Float(), nullable=True),
    sa.Column('format_evidence', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('last_probe', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('domain = lower(btrim(domain))', name=op.f('ck_domain_mail_domain_lower')),
    sa.CheckConstraint('format_confidence IS NULL OR (format_confidence >= 0 AND format_confidence <= 1)', name=op.f('ck_domain_mail_confidence_between_0_and_1')),
    sa.PrimaryKeyConstraint('domain', name=op.f('pk_domain_mail'))
    )
    op.create_table('job_item',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('job_kind', sa.Text(), nullable=False),
    sa.Column('job_key', sa.Text(), nullable=False),
    sa.Column('item_key', sa.Text(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('not_before', sa.DateTime(timezone=True), nullable=True),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('pending', 'done', 'failed')", name=op.f('ck_job_item_status')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_item')),
    sa.UniqueConstraint('job_kind', 'job_key', 'item_key', name=op.f('uq_job_item_job_kind_job_key_item_key'))
    )
    op.create_index('ix_job_item_pending', 'job_item', ['job_kind', 'job_key', 'id'], unique=False, postgresql_where=sa.text("status = 'pending'"))
    op.create_table('search',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('filters', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_by', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_search')),
    sa.UniqueConstraint('name', name=op.f('uq_search_name'))
    )
    op.create_table('suppression_list',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('added_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('email', 'domain', 'company')", name=op.f('ck_suppression_list_kind')),
    sa.CheckConstraint('value = lower(btrim(value))', name=op.f('ck_suppression_list_value_lower')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_suppression_list')),
    sa.UniqueConstraint('kind', 'value', 'source', name=op.f('uq_suppression_list_kind_value_source'))
    )
    op.create_table('company_merge',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('primary_uid', sa.Text(), nullable=False),
    sa.Column('merged_uid', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('evidence_kind', sa.Text(), nullable=False),
    sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('decided_by', sa.Text(), server_default='auto', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('undone_reason', sa.Text(), nullable=True),
    sa.CheckConstraint("(status = 'undone') = (undone_at IS NOT NULL)", name=op.f('ck_company_merge_undone_has_date')),
    sa.CheckConstraint("evidence_kind IN ('register', 'domain', 'name_postcode', 'splink', 'manual')", name=op.f('ck_company_merge_evidence_kind')),
    sa.CheckConstraint("status <> 'merged' OR evidence_kind IN ('register', 'domain') OR decided_by <> 'auto'", name=op.f('ck_company_merge_automatic_needs_strong_evidence')),
    sa.CheckConstraint("status IN ('proposed', 'merged', 'rejected', 'undone')", name=op.f('ck_company_merge_status')),
    sa.CheckConstraint('primary_uid <> merged_uid', name=op.f('ck_company_merge_two_companies')),
    sa.ForeignKeyConstraint(['merged_uid'], ['company.firma_uid'], name=op.f('fk_company_merge_merged_uid')),
    sa.ForeignKeyConstraint(['primary_uid'], ['company.firma_uid'], name=op.f('fk_company_merge_primary_uid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_company_merge'))
    )
    op.create_index('ix_company_merge_primary_uid', 'company_merge', ['primary_uid'], unique=False)
    op.create_index('uq_company_merge_one_active', 'company_merge', ['merged_uid'], unique=True, postgresql_where=sa.text("status = 'merged'"))
    op.create_table('profile_result',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('firma_uid', sa.Text(), nullable=False),
    sa.Column('profile', sa.Text(), nullable=False),
    sa.Column('profile_version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('result', sa.Text(), nullable=False),
    sa.Column('method', sa.Text(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('checked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("result IN ('yes', 'no', 'unsure')", name=op.f('ck_profile_result_result')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_profile_result_firma_uid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_profile_result')),
    sa.UniqueConstraint('firma_uid', 'profile', 'profile_version', name=op.f('uq_profile_result_firma_uid_profile_profile_version'))
    )
    op.create_index('ix_profile_result_profile_result', 'profile_result', ['profile', 'result'], unique=False)
    op.create_table('source_record',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('source_id', sa.Text(), nullable=False),
    sa.Column('firma_uid', sa.Text(), nullable=True),
    sa.Column('domain', sa.Text(), nullable=True),
    sa.Column('url', sa.Text(), nullable=True),
    sa.Column('postcode', sa.Text(), nullable=True),
    sa.Column('crawl', sa.Text(), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('content_digest', sa.Text(), nullable=True),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('discovery_run_id', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['discovery_run_id'], ['discovery_run.id'], name=op.f('fk_source_record_discovery_run_id')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_source_record_firma_uid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_record')),
    sa.UniqueConstraint('source', 'source_id', name=op.f('uq_source_record_source_source_id'))
    )
    op.create_index('ix_source_record_discovery_run_id', 'source_record', ['discovery_run_id'], unique=False)
    op.create_index('ix_source_record_domain', 'source_record', ['domain'], unique=False)
    op.create_index('ix_source_record_firma_uid', 'source_record', ['firma_uid'], unique=False)
    op.create_index('ix_source_record_postcode', 'source_record', ['postcode'], unique=False)
    op.create_table('crawl_job',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('domain', sa.Text(), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('retries', sa.Integer(), server_default='0', nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('not_before', sa.DateTime(timezone=True), nullable=True),
    sa.Column('crawled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('content_digest', sa.Text(), nullable=True),
    sa.Column('source_record_id', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'done', 'failed', 'skipped')", name=op.f('ck_crawl_job_status')),
    sa.ForeignKeyConstraint(['source_record_id'], ['source_record.id'], name=op.f('fk_crawl_job_source_record_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_crawl_job')),
    sa.UniqueConstraint('url', name=op.f('uq_crawl_job_url'))
    )
    op.create_index('ix_crawl_job_domain', 'crawl_job', ['domain'], unique=False)
    op.create_index('ix_crawl_job_pending', 'crawl_job', ['id'], unique=False, postgresql_where=sa.text("status = 'pending'"))
    op.create_index('ix_crawl_job_source_record_id', 'crawl_job', ['source_record_id'], unique=False)
    op.create_table('person',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('firma_uid', sa.Text(), nullable=False),
    sa.Column('full_name', sa.Text(), nullable=False),
    sa.Column('name_key', sa.Text(), nullable=False),
    sa.Column('first_name', sa.Text(), nullable=True),
    sa.Column('last_name', sa.Text(), nullable=True),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('salutation', sa.Text(), nullable=True),
    sa.Column('role', sa.Text(), nullable=False),
    sa.Column('role_group', sa.Text(), nullable=False),
    sa.Column('found_on', sa.Text(), server_default='impressum', nullable=False),
    sa.Column('source_record_id', sa.BigInteger(), nullable=True),
    sa.Column('first_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('left_flag', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("role_group <> 'prokurist'", name=op.f('ck_person_no_prokurist')),
    sa.CheckConstraint('name_key = lower(name_key)', name=op.f('ck_person_name_key_lower')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_person_firma_uid')),
    sa.ForeignKeyConstraint(['source_record_id'], ['source_record.id'], name=op.f('fk_person_source_record_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_person')),
    sa.UniqueConstraint('firma_uid', 'name_key', name=op.f('uq_person_firma_uid_name_key'))
    )
    op.create_index('ix_person_role_group', 'person', ['role_group'], unique=False)
    op.create_index('ix_person_source_record_id', 'person', ['source_record_id'], unique=False)
    op.create_table('email',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('address', sa.Text(), nullable=False),
    sa.Column('person_id', sa.BigInteger(), nullable=True),
    sa.Column('firma_uid', sa.Text(), nullable=True),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('origin', sa.Text(), nullable=False),
    sa.Column('method', sa.Text(), nullable=True),
    sa.Column('confidence', sa.Float(), nullable=True),
    sa.Column('status', sa.Text(), server_default='unchecked', nullable=False),
    sa.Column('checked_by', sa.Text(), nullable=True),
    sa.Column('last_check', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source_record_id', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(kind = 'personal') = (person_id IS NOT NULL)", name=op.f('ck_email_personal_has_person')),
    sa.CheckConstraint("kind IN ('personal', 'generic')", name=op.f('ck_email_kind')),
    sa.CheckConstraint("origin IN ('published', 'generated', 'dropcontact', 'history')", name=op.f('ck_email_origin')),
    sa.CheckConstraint("position('@' in address) > 1", name=op.f('ck_email_address_has_at')),
    sa.CheckConstraint("status = 'unchecked' OR last_check IS NOT NULL", name=op.f('ck_email_checked_has_date')),
    sa.CheckConstraint("status IN ('unchecked', 'valid', 'catch_all', 'invalid', 'risky', 'unknown', 'bounced')", name=op.f('ck_email_status')),
    sa.CheckConstraint('address = lower(btrim(address))', name=op.f('ck_email_address_lower')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_email_firma_uid')),
    sa.ForeignKeyConstraint(['person_id'], ['person.id'], name=op.f('fk_email_person_id')),
    sa.ForeignKeyConstraint(['source_record_id'], ['source_record.id'], name=op.f('fk_email_source_record_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_email')),
    sa.UniqueConstraint('address', name=op.f('uq_email_address'))
    )
    op.create_index('ix_email_firma_uid', 'email', ['firma_uid'], unique=False)
    op.create_index('ix_email_person_id', 'email', ['person_id'], unique=False)
    op.create_index('ix_email_source_record_id', 'email', ['source_record_id'], unique=False)
    op.create_index('ix_email_status', 'email', ['status'], unique=False)
    op.create_table('send_event',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('address', sa.Text(), nullable=False),
    sa.Column('email_id', sa.BigInteger(), nullable=True),
    sa.Column('firma_uid', sa.Text(), nullable=True),
    sa.Column('campaign_id', sa.Text(), nullable=False),
    sa.Column('campaign_name', sa.Text(), nullable=True),
    sa.Column('event', sa.Text(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('source', sa.Text(), server_default='instantly', nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("event IN ('sent', 'delivered', 'bounced', 'replied', 'unsubscribed')", name=op.f('ck_send_event_event')),
    sa.CheckConstraint('address = lower(btrim(address))', name=op.f('ck_send_event_address_lower')),
    sa.ForeignKeyConstraint(['email_id'], ['email.id'], name=op.f('fk_send_event_email_id')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_send_event_firma_uid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_send_event')),
    sa.UniqueConstraint('source', 'campaign_id', 'address', 'event', 'occurred_at', name='uq_send_event_once')
    )
    op.create_index('ix_send_event_address', 'send_event', ['address'], unique=False)
    op.create_index('ix_send_event_email_id', 'send_event', ['email_id'], unique=False)
    op.create_index('ix_send_event_firma_uid', 'send_event', ['firma_uid'], unique=False)


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one. PostGIS stays switched on - it is not a table of ours, and
    # upgrade() does not mind finding it there.
    op.drop_index('ix_send_event_firma_uid', table_name='send_event')
    op.drop_index('ix_send_event_email_id', table_name='send_event')
    op.drop_index('ix_send_event_address', table_name='send_event')
    op.drop_table('send_event')
    op.drop_index('ix_email_status', table_name='email')
    op.drop_index('ix_email_source_record_id', table_name='email')
    op.drop_index('ix_email_person_id', table_name='email')
    op.drop_index('ix_email_firma_uid', table_name='email')
    op.drop_table('email')
    op.drop_index('ix_person_source_record_id', table_name='person')
    op.drop_index('ix_person_role_group', table_name='person')
    op.drop_table('person')
    op.drop_index('ix_crawl_job_source_record_id', table_name='crawl_job')
    op.drop_index('ix_crawl_job_pending', table_name='crawl_job', postgresql_where=sa.text("status = 'pending'"))
    op.drop_index('ix_crawl_job_domain', table_name='crawl_job')
    op.drop_table('crawl_job')
    op.drop_index('ix_source_record_postcode', table_name='source_record')
    op.drop_index('ix_source_record_firma_uid', table_name='source_record')
    op.drop_index('ix_source_record_domain', table_name='source_record')
    op.drop_index('ix_source_record_discovery_run_id', table_name='source_record')
    op.drop_table('source_record')
    op.drop_index('ix_profile_result_profile_result', table_name='profile_result')
    op.drop_table('profile_result')
    op.drop_index('uq_company_merge_one_active', table_name='company_merge', postgresql_where=sa.text("status = 'merged'"))
    op.drop_index('ix_company_merge_primary_uid', table_name='company_merge')
    op.drop_table('company_merge')
    op.drop_table('suppression_list')
    op.drop_table('search')
    op.drop_index('ix_job_item_pending', table_name='job_item', postgresql_where=sa.text("status = 'pending'"))
    op.drop_table('job_item')
    op.drop_table('domain_mail')
    op.drop_index('ix_discovery_run_source_started_at', table_name='discovery_run')
    op.drop_table('discovery_run')
    op.drop_index('uq_company_active_domain', table_name='company', postgresql_where=sa.text('merged_into IS NULL AND domain IS NOT NULL'))
    op.drop_index('ix_company_register', table_name='company', postgresql_where=sa.text('register_number IS NOT NULL'))
    op.drop_index('ix_company_postcode', table_name='company')
    op.drop_index('ix_company_merged_into', table_name='company', postgresql_where=sa.text('merged_into IS NOT NULL'))
    op.drop_index('ix_company_location', table_name='company', postgresql_using='gist')
    op.drop_index('ix_company_legal_name', table_name='company')
    op.drop_table('company')
