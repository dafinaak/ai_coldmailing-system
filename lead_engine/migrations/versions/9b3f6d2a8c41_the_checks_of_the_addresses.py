"""The checks of the addresses, and the date of the mail server's lookup
(phase 6).

Step: 9b3f6d2a8c41
After: 7e5a91c0d4f2 (the profiles and the home pages)
Written: 2026-12-21

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A):

- email_check: every check of every address, a row of its own - when, by
  whom (Reacher, Dropcontact, Instantly, or the domain known as
  catch-all), what it answered, and whether it has to be tried again (V5,
  V7). The limits per mail domain and per provider are counted here;
- domain_mail.mx_checked_at: when DNS was last asked for the domain's mail
  server (step 2).

Written by hand from lead_engine/models.py, in the form "python -m
lead_engine.migrate new" writes; tests/test_lead_engine_schema.py checks
that the steps and the models describe the same schema. Nothing there is
changed: the new column starts empty, the new table starts without rows.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '9b3f6d2a8c41'
down_revision = '7e5a91c0d4f2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('email_check',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('email_id', sa.BigInteger(), nullable=False),
    sa.Column('mail_domain', sa.Text(), nullable=False),
    sa.Column('provider', sa.Text(), nullable=True),
    sa.Column('checker', sa.Text(), nullable=False),
    sa.Column('outcome', sa.Text(), nullable=False),
    sa.Column('temporary', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('retry_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('checked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('run_key', sa.Text(), nullable=True),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("NOT temporary OR (outcome = 'unknown' AND retry_at IS NOT NULL)", name=op.f('ck_email_check_temporary_is_unknown_with_a_retry')),
    sa.CheckConstraint("checker IN ('reacher', 'dropcontact', 'instantly', 'domain')", name=op.f('ck_email_check_checker')),
    sa.CheckConstraint('mail_domain = lower(btrim(mail_domain))', name=op.f('ck_email_check_mail_domain_lower')),
    sa.CheckConstraint("outcome IN ('valid', 'catch_all', 'invalid', 'risky', 'unknown', 'bounced')", name=op.f('ck_email_check_outcome')),
    sa.ForeignKeyConstraint(['email_id'], ['email.id'], name=op.f('fk_email_check_email_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_email_check'))
    )
    op.create_index('ix_email_check_email_id', 'email_check', ['email_id'], unique=False)
    op.create_index('ix_email_check_mail_domain', 'email_check', ['mail_domain', 'checked_at'], unique=False)
    op.create_index('ix_email_check_provider', 'email_check', ['provider', 'checked_at'], unique=False)
    op.create_index('ix_email_check_run_key', 'email_check', ['run_key'], unique=False)
    op.add_column('domain_mail', sa.Column('mx_checked_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_column('domain_mail', 'mx_checked_at')
    op.drop_index('ix_email_check_run_key', table_name='email_check')
    op.drop_index('ix_email_check_provider', table_name='email_check')
    op.drop_index('ix_email_check_mail_domain', table_name='email_check')
    op.drop_index('ix_email_check_email_id', table_name='email_check')
    op.drop_table('email_check')
