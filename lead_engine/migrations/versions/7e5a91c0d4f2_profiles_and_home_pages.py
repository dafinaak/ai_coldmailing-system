"""The profiles as data, the home pages, and what a judgment rests on
(phase 5).

Step: 7e5a91c0d4f2
After: 4c1d9e7a2b53 (the pages of the websites)
Written: 2026-12-21

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026:

- industry_profile: every version of every profile, a row of its own (V5);
- page.kind may be "home": the page that shows what a firm offers (V6).
  A page is one row per address, text and kind: a website of one page has
  its Impressum on its home page and keeps it as both;
- crawl_job.kind: a website may wait for its Impressum (phase 4) and,
  apart from that, for its home page alone (V6) - one row for each;
- profile_result.evidence: what a judgment rests on, the AI's whole answer
  with its tokens and cost (V8).

Written by hand from lead_engine/models.py, in the form "python -m
lead_engine.migrate new" writes; tests/test_lead_engine_schema.py checks
that the steps and the models describe the same schema. Nothing is
deleted: every row there is keeps its values, a visit of phase 4 is of
kind "impressum".
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '7e5a91c0d4f2'
down_revision = '4c1d9e7a2b53'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('industry_profile',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('osm_tags', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('overture_categories', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('overture_exclude', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('rules', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('ai_question', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('automation_check', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('embedding_model', sa.Text(), nullable=True),
    sa.Column('embedding_threshold', sa.Float(), nullable=True),
    sa.Column('threshold_set_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('threshold_note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('industry', 'automation')", name=op.f('ck_industry_profile_kind')),
    sa.CheckConstraint('(embedding_threshold IS NULL) = (embedding_model IS NULL) AND (embedding_threshold IS NULL) = (threshold_set_at IS NULL)', name=op.f('ck_industry_profile_threshold_with_model_and_date')),
    sa.CheckConstraint('version >= 1', name=op.f('ck_industry_profile_version_from_1')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_industry_profile')),
    sa.UniqueConstraint('key', 'version', name=op.f('uq_industry_profile_key_version'))
    )
    op.add_column('profile_result', sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('crawl_job', sa.Column('kind', sa.Text(), server_default='impressum', nullable=False))
    op.create_check_constraint(op.f('ck_crawl_job_kind'), 'crawl_job', "kind IN ('impressum', 'home')")
    op.drop_constraint(op.f('uq_crawl_job_url'), 'crawl_job', type_='unique')
    op.create_unique_constraint(op.f('uq_crawl_job_url_kind'), 'crawl_job', ['url', 'kind'])
    op.drop_constraint(op.f('ck_page_kind'), 'page', type_='check')
    op.create_check_constraint(op.f('ck_page_kind'), 'page', "kind IN ('impressum', 'kontakt', 'home')")
    op.drop_constraint(op.f('uq_page_url_content_digest'), 'page', type_='unique')
    op.create_unique_constraint(op.f('uq_page_url_content_digest_kind'), 'page', ['url', 'content_digest', 'kind'])


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_constraint(op.f('uq_page_url_content_digest_kind'), 'page', type_='unique')
    op.create_unique_constraint(op.f('uq_page_url_content_digest'), 'page', ['url', 'content_digest'])
    op.drop_constraint(op.f('ck_page_kind'), 'page', type_='check')
    op.create_check_constraint(op.f('ck_page_kind'), 'page', "kind IN ('impressum', 'kontakt')")
    op.drop_constraint(op.f('uq_crawl_job_url_kind'), 'crawl_job', type_='unique')
    op.create_unique_constraint(op.f('uq_crawl_job_url'), 'crawl_job', ['url'])
    op.drop_constraint(op.f('ck_crawl_job_kind'), 'crawl_job', type_='check')
    op.drop_column('crawl_job', 'kind')
    op.drop_column('profile_result', 'evidence')
    op.drop_table('industry_profile')
