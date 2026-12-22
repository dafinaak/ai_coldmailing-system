"""A list as a person approved it, its uploads into Instantly, the status of
the campaigns, and the word that a campaign may start (phase 8).

Step: d4f81b6c2a37
After: c7d2e8f41a90 (searches and exports)
Written: 2026-12-22

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026:

- export_review and export_review_row: the file of an export after a person
  has looked at it - its fingerprint, who approved it and when - and its
  rows with the Anrede left in it. Only these rows go to Instantly (V2);
- instantly_push and instantly_push_row: every upload into a campaign, and
  what became of each person - uploaded, left out by Instantly, taken out
  or held back by our checks, or failed - so every error can be traced
  (V3, V5, V7);
- campaign_status: the status of a campaign each time it was seen to change
  (V10);
- send_approval: Dafina's word that a campaign may start. Written down, it
  starts nothing (V4).

Written by hand from lead_engine/models.py, in the form "python -m
lead_engine.migrate new" writes; tests/test_lead_engine_schema.py checks
that the steps and the models describe the same schema. Nothing there is
changed: the new tables start without rows.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'd4f81b6c2a37'
down_revision = 'c7d2e8f41a90'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('export_review',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('export_id', sa.BigInteger(), nullable=False),
    sa.Column('file_name', sa.Text(), nullable=False),
    sa.Column('file_digest', sa.Text(), nullable=False),
    sa.Column('reviewed_by', sa.Text(), nullable=False),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.CheckConstraint("file_digest ~ '^sha256:[0-9a-f]{64}$'", name=op.f('ck_export_review_file_digest_sha256')),
    sa.CheckConstraint("btrim(reviewed_by) <> ''", name=op.f('ck_export_review_reviewed_by_named')),
    sa.ForeignKeyConstraint(['export_id'], ['export.id'], name=op.f('fk_export_review_export_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_export_review'))
    )
    op.create_index('ix_export_review_export_id', 'export_review', ['export_id'], unique=False)
    op.create_table('export_review_row',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('review_id', sa.BigInteger(), nullable=False),
    sa.Column('export_row_id', sa.BigInteger(), nullable=False),
    sa.Column('line', sa.Integer(), nullable=False),
    sa.Column('address', sa.Text(), nullable=False),
    sa.Column('anrede', sa.Text(), nullable=False),
    sa.CheckConstraint('address = lower(btrim(address))', name=op.f('ck_export_review_row_address_lower')),
    sa.CheckConstraint("btrim(anrede) <> ''", name=op.f('ck_export_review_row_anrede_filled')),
    sa.ForeignKeyConstraint(['export_row_id'], ['export_row.id'], name=op.f('fk_export_review_row_export_row_id')),
    sa.ForeignKeyConstraint(['review_id'], ['export_review.id'], name=op.f('fk_export_review_row_review_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_export_review_row')),
    sa.UniqueConstraint('review_id', 'export_row_id', name=op.f('uq_export_review_row_review_id_export_row_id'))
    )
    op.create_index('ix_export_review_row_review_id', 'export_review_row', ['review_id'], unique=False)
    op.create_table('instantly_push',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('review_id', sa.BigInteger(), nullable=False),
    sa.Column('campaign_id', sa.Text(), nullable=False),
    sa.Column('campaign_name', sa.Text(), nullable=True),
    sa.Column('campaign_status', sa.Integer(), nullable=True),
    sa.Column('pushed_by', sa.Text(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.Text(), server_default='running', nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.CheckConstraint("btrim(pushed_by) <> ''", name=op.f('ck_instantly_push_pushed_by_named')),
    sa.CheckConstraint("status IN ('running', 'done', 'stopped', 'failed')", name=op.f('ck_instantly_push_status')),
    sa.ForeignKeyConstraint(['review_id'], ['export_review.id'], name=op.f('fk_instantly_push_review_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_instantly_push'))
    )
    op.create_index('ix_instantly_push_review_id', 'instantly_push', ['review_id'], unique=False)
    op.create_index('ix_instantly_push_campaign_id', 'instantly_push', ['campaign_id'], unique=False)
    op.create_table('instantly_push_row',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('push_id', sa.BigInteger(), nullable=False),
    sa.Column('review_row_id', sa.BigInteger(), nullable=False),
    sa.Column('firma_uid', sa.Text(), nullable=True),
    sa.Column('person_id', sa.BigInteger(), nullable=True),
    sa.Column('email_id', sa.BigInteger(), nullable=True),
    sa.Column('address', sa.Text(), nullable=False),
    sa.Column('engine', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('outcome', sa.Text(), server_default='pending', nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('batch', sa.Integer(), nullable=True),
    sa.Column('lead_id', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('address = lower(btrim(address))', name=op.f('ck_instantly_push_row_address_lower')),
    sa.CheckConstraint("outcome IN ('pending', 'uploaded', 'not_added', 'dropped', 'held', 'failed')", name=op.f('ck_instantly_push_row_outcome')),
    sa.ForeignKeyConstraint(['email_id'], ['email.id'], name=op.f('fk_instantly_push_row_email_id')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_instantly_push_row_firma_uid')),
    sa.ForeignKeyConstraint(['person_id'], ['person.id'], name=op.f('fk_instantly_push_row_person_id')),
    sa.ForeignKeyConstraint(['push_id'], ['instantly_push.id'], name=op.f('fk_instantly_push_row_push_id')),
    sa.ForeignKeyConstraint(['review_row_id'], ['export_review_row.id'], name=op.f('fk_instantly_push_row_review_row_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_instantly_push_row')),
    sa.UniqueConstraint('push_id', 'review_row_id', name=op.f('uq_instantly_push_row_push_id_review_row_id'))
    )
    op.create_index('ix_instantly_push_row_push_id', 'instantly_push_row', ['push_id'], unique=False)
    op.create_index('ix_instantly_push_row_address', 'instantly_push_row', ['address'], unique=False)
    op.create_index('ix_instantly_push_row_person_id', 'instantly_push_row', ['person_id'], unique=False)
    op.create_table('campaign_status',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('campaign_id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=True),
    sa.Column('status', sa.Integer(), nullable=False),
    sa.Column('seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.CheckConstraint("source IN ('history', 'push')", name=op.f('ck_campaign_status_source')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_campaign_status'))
    )
    op.create_index('ix_campaign_status_campaign_id', 'campaign_status', ['campaign_id', 'seen_at'], unique=False)
    op.create_table('send_approval',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('campaign_id', sa.Text(), nullable=False),
    sa.Column('approved_by', sa.Text(), nullable=False),
    sa.Column('approved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('withdrawn_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('withdrawn_by', sa.Text(), nullable=True),
    sa.CheckConstraint("btrim(approved_by) <> ''", name=op.f('ck_send_approval_approved_by_named')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_send_approval'))
    )
    op.create_index('ix_send_approval_campaign_id', 'send_approval', ['campaign_id'], unique=False)


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_index('ix_send_approval_campaign_id', table_name='send_approval')
    op.drop_table('send_approval')
    op.drop_index('ix_campaign_status_campaign_id', table_name='campaign_status')
    op.drop_table('campaign_status')
    op.drop_index('ix_instantly_push_row_person_id', table_name='instantly_push_row')
    op.drop_index('ix_instantly_push_row_address', table_name='instantly_push_row')
    op.drop_index('ix_instantly_push_row_push_id', table_name='instantly_push_row')
    op.drop_table('instantly_push_row')
    op.drop_index('ix_instantly_push_campaign_id', table_name='instantly_push')
    op.drop_index('ix_instantly_push_review_id', table_name='instantly_push')
    op.drop_table('instantly_push')
    op.drop_index('ix_export_review_row_review_id', table_name='export_review_row')
    op.drop_table('export_review_row')
    op.drop_index('ix_export_review_export_id', table_name='export_review')
    op.drop_table('export_review')
