"""The monthly refresh, the routines of the schedule, the buttons of the
pages, the alerts and the numbers of every month (phase 9).

Step: e6a9c3d17b52
After: d4f81b6c2a37 (reviews and uploads)
Written: 2026-12-22

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026:

- refresh_run and refresh_step: one refresh of the whole index and its
  steps, with what was new at the sources (V1-V3);
- run_request: a button pressed on a page; it only asks (V9);
- routine_run: every run of a routine of the schedule - the day's backup,
  the look at Instantly, the recheck, the monitor (V5, V7, V10);
- alert: what the monitor found wrong, kept once while it lasts (V6);
- quality_snapshot: the numbers of a month (V8);
- page.archive_digest: Common Crawl's digest of an archive page, so the
  same text is not fetched again (V4);
- source_record.last_seen_at: when a reading of the source last saw a row
  (V4);
- campaign_status.source may also be 'status': the hourly look at the
  campaigns of Instantly (V10).

Written by hand from lead_engine/models.py, in the form "python -m
lead_engine.migrate new" writes; tests/test_lead_engine_schema.py checks
that the steps and the models describe the same schema. Nothing there is
changed: the new tables start without rows, the two new columns empty.
Going down refuses while a status of the hourly look is written down: the
history of the campaigns is not deleted.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'e6a9c3d17b52'
down_revision = 'd4f81b6c2a37'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(op.f('ck_campaign_status_source'), 'campaign_status', type_='check')
    op.create_check_constraint(op.f('ck_campaign_status_source'), 'campaign_status', "source IN ('history', 'push', 'status')")
    op.add_column('source_record', sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('page', sa.Column('archive_digest', sa.Text(), nullable=True))
    op.create_table('refresh_run',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='running', nullable=False),
    sa.Column('releases', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('requested_by', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind IN ('monthly', 'requested')", name=op.f('ck_refresh_run_kind')),
    sa.CheckConstraint("status IN ('running', 'done', 'stopped')", name=op.f('ck_refresh_run_status')),
    sa.CheckConstraint("(status = 'running') = (completed_at IS NULL)", name=op.f('ck_refresh_run_completed_has_date')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_refresh_run')),
    sa.UniqueConstraint('key', name=op.f('uq_refresh_run_key'))
    )
    op.create_table('refresh_step',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('refresh_run_id', sa.BigInteger(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('tries', sa.Integer(), server_default='0', nullable=False),
    sa.Column('not_before', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('exit_code', sa.Integer(), nullable=True),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('log_file', sa.Text(), nullable=True),
    sa.CheckConstraint("status IN ('pending', 'done', 'skipped', 'failed')", name=op.f('ck_refresh_step_status')),
    sa.ForeignKeyConstraint(['refresh_run_id'], ['refresh_run.id'], name=op.f('fk_refresh_step_refresh_run_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_refresh_step')),
    sa.UniqueConstraint('refresh_run_id', 'name', name=op.f('uq_refresh_step_refresh_run_id_name')),
    sa.UniqueConstraint('refresh_run_id', 'position', name=op.f('uq_refresh_step_refresh_run_id_position'))
    )
    op.create_index('ix_refresh_step_refresh_run_id', 'refresh_step', ['refresh_run_id'], unique=False)
    op.create_table('run_request',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('action', sa.Text(), nullable=False),
    sa.Column('requested_by', sa.Text(), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('taken_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome', sa.Text(), nullable=True),
    sa.CheckConstraint("action IN ('refresh', 'instantly', 'backup', 'monitor')", name=op.f('ck_run_request_action')),
    sa.CheckConstraint("btrim(requested_by) <> ''", name=op.f('ck_run_request_requested_by_named')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_run_request'))
    )
    op.create_index('ix_run_request_open', 'run_request', ['id'], unique=False, postgresql_where=sa.text('finished_at IS NULL'))
    op.create_table('routine_run',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='running', nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('request_id', sa.BigInteger(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("name IN ('backup', 'instantly_status', 'instantly_read', 'recheck', 'monitor')", name=op.f('ck_routine_run_name')),
    sa.CheckConstraint("status IN ('running', 'done', 'failed', 'skipped')", name=op.f('ck_routine_run_status')),
    sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)", name=op.f('ck_routine_run_finished_has_date')),
    sa.ForeignKeyConstraint(['request_id'], ['run_request.id'], name=op.f('fk_routine_run_request_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_routine_run'))
    )
    op.create_index('ix_routine_run_name_started_at', 'routine_run', ['name', 'started_at'], unique=False)
    op.create_table('alert',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('key', sa.Text(), server_default='', nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('numbers', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('first_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('times', sa.Integer(), server_default='1', nullable=False),
    sa.Column('notified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alert'))
    )
    op.create_index('uq_alert_open', 'alert', ['kind', 'key'], unique=True, postgresql_where=sa.text('resolved_at IS NULL'))
    op.create_index('ix_alert_last_seen', 'alert', ['last_seen'], unique=False)
    op.create_table('quality_snapshot',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('month', sa.Text(), nullable=False),
    sa.Column('taken_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('refresh_run_id', sa.BigInteger(), nullable=True),
    sa.Column('metrics', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('costs', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('usage', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.CheckConstraint("month ~ '^[0-9]{4}-[0-9]{2}$'", name=op.f('ck_quality_snapshot_month_shape')),
    sa.ForeignKeyConstraint(['refresh_run_id'], ['refresh_run.id'], name=op.f('fk_quality_snapshot_refresh_run_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_quality_snapshot'))
    )
    op.create_index('ix_quality_snapshot_month', 'quality_snapshot', ['month', 'taken_at'], unique=False)


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_index('ix_quality_snapshot_month', table_name='quality_snapshot')
    op.drop_table('quality_snapshot')
    op.drop_index('ix_alert_last_seen', table_name='alert')
    op.drop_index('uq_alert_open', table_name='alert', postgresql_where=sa.text('resolved_at IS NULL'))
    op.drop_table('alert')
    op.drop_index('ix_routine_run_name_started_at', table_name='routine_run')
    op.drop_table('routine_run')
    op.drop_index('ix_run_request_open', table_name='run_request', postgresql_where=sa.text('finished_at IS NULL'))
    op.drop_table('run_request')
    op.drop_index('ix_refresh_step_refresh_run_id', table_name='refresh_step')
    op.drop_table('refresh_step')
    op.drop_table('refresh_run')
    op.drop_column('page', 'archive_digest')
    op.drop_column('source_record', 'last_seen_at')
    op.drop_constraint(op.f('ck_campaign_status_source'), 'campaign_status', type_='check')
    op.create_check_constraint(op.f('ck_campaign_status_source'), 'campaign_status', "source IN ('history', 'push')")
