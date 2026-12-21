"""The pages of the firms' websites: the Impressum and Kontakt pages as
they were read, from the archive or live (phase 4).

Step: 4c1d9e7a2b53
After: b26cd3e9939f (the first schema)
Written: 2026-12-21

Written by hand from lead_engine/models.py (class Page), in the form
"python -m lead_engine.migrate new" writes; tests/test_lead_engine_schema.py
checks that the steps and the models describe the same schema.
"""
from alembic import op
import sqlalchemy as sa

revision = '4c1d9e7a2b53'
down_revision = 'b26cd3e9939f'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('page',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('domain', sa.Text(), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('origin', sa.Text(), nullable=False),
    sa.Column('crawl', sa.Text(), nullable=True),
    sa.Column('warc_filename', sa.Text(), nullable=True),
    sa.Column('warc_offset', sa.BigInteger(), nullable=True),
    sa.Column('warc_length', sa.BigInteger(), nullable=True),
    sa.Column('http_status', sa.Integer(), nullable=False),
    sa.Column('content_digest', sa.Text(), nullable=False),
    sa.Column('html_gzip', sa.LargeBinary(), nullable=False),
    sa.Column('html_bytes', sa.Integer(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("content_digest ~ '^sha256:[0-9a-f]{64}$'", name=op.f('ck_page_digest_shape')),
    sa.CheckConstraint("domain = lower(btrim(domain)) AND domain !~ '^www\\.'", name=op.f('ck_page_domain_is_clean')),
    sa.CheckConstraint("kind IN ('impressum', 'kontakt')", name=op.f('ck_page_kind')),
    sa.CheckConstraint("origin = 'live' OR (crawl IS NOT NULL AND warc_filename IS NOT NULL AND warc_offset IS NOT NULL AND warc_length IS NOT NULL)", name=op.f('ck_page_archive_page_has_its_place')),
    sa.CheckConstraint("origin IN ('archive', 'live')", name=op.f('ck_page_origin')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_page')),
    sa.UniqueConstraint('url', 'content_digest', name=op.f('uq_page_url_content_digest'))
    )
    op.create_index('ix_page_domain_kind', 'page', ['domain', 'kind'], unique=False)
    op.create_index('ix_page_warc', 'page', ['warc_filename', 'warc_offset'], unique=False, postgresql_where=sa.text("origin = 'archive'"))


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_index('ix_page_warc', table_name='page', postgresql_where=sa.text("origin = 'archive'"))
    op.drop_index('ix_page_domain_kind', table_name='page')
    op.drop_table('page')
