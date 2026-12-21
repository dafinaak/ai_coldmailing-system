"""The postcodes behind a region, and the lists written for the team
(phase 7).

Step: c7d2e8f41a90
After: 9b3f6d2a8c41 (the checks of the addresses)
Written: 2026-12-21

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026:

- postcode_area: a postcode and a place it covers, with where it lies and,
  from the GeoNames file, its Bundesland and Kreis. A city, a radius, a
  Bundesland or a Kreis becomes a list of postcodes through it (V3);
- export and export_row: every list written for the team, with its filters
  and the people on it, sheet by sheet (V8). Without them nobody knows who
  is on a list already (V7);
- search.archived_at: a search is put aside, never deleted - its exports
  point at it (V9);
- suppression_list.added_by: who added an entry by hand on the page of the
  exclusions (V9).

Written by hand from lead_engine/models.py, in the form "python -m
lead_engine.migrate new" writes; tests/test_lead_engine_schema.py checks
that the steps and the models describe the same schema. Nothing there is
changed: the new tables start without rows, the new columns start empty.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'c7d2e8f41a90'
down_revision = '9b3f6d2a8c41'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('search', sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('suppression_list', sa.Column('added_by', sa.Text(), nullable=True))
    op.create_table('postcode_area',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('country', sa.Text(), server_default='DE', nullable=False),
    sa.Column('postcode', sa.Text(), nullable=False),
    sa.Column('place', sa.Text(), nullable=False),
    sa.Column('state', sa.Text(), nullable=True),
    sa.Column('district', sa.Text(), nullable=True),
    sa.Column('lat', sa.Float(), nullable=True),
    sa.Column('lon', sa.Float(), nullable=True),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('loaded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("country ~ '^[A-Z]{2}$'", name=op.f('ck_postcode_area_country_two_letters')),
    sa.CheckConstraint("btrim(postcode) <> '' AND btrim(place) <> ''", name=op.f('ck_postcode_area_postcode_and_place')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_postcode_area')),
    sa.UniqueConstraint('source', 'country', 'postcode', 'place', name=op.f('uq_postcode_area_source_country_postcode_place'))
    )
    op.create_index('ix_postcode_area_postcode', 'postcode_area', ['postcode'], unique=False)
    op.create_index('ix_postcode_area_state', 'postcode_area', ['state'], unique=False)
    op.create_index('ix_postcode_area_district', 'postcode_area', ['district'], unique=False)
    op.create_table('export',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('search_id', sa.BigInteger(), nullable=True),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('profile', sa.Text(), nullable=False),
    sa.Column('filters', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_by', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('file_name', sa.Text(), nullable=False),
    sa.Column('format', sa.Text(), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('freshness', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.CheckConstraint("format IN ('xlsx', 'csv')", name=op.f('ck_export_format')),
    sa.CheckConstraint("profile IN ('it', 'prozess', 'unternehmensberater')", name=op.f('ck_export_profile')),
    sa.ForeignKeyConstraint(['search_id'], ['search.id'], name=op.f('fk_export_search_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_export'))
    )
    op.create_index('ix_export_search_id', 'export', ['search_id'], unique=False)
    op.create_table('export_row',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('export_id', sa.BigInteger(), nullable=False),
    sa.Column('sheet', sa.Text(), nullable=False),
    sa.Column('firma_uid', sa.Text(), nullable=True),
    sa.Column('person_id', sa.BigInteger(), nullable=True),
    sa.Column('email_id', sa.BigInteger(), nullable=True),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.CheckConstraint('address IS NULL OR address = lower(btrim(address))', name=op.f('ck_export_row_address_lower')),
    sa.CheckConstraint("sheet IN ('send', 'impressum_only', 'catch_all', 'contacted', 'listed', 'prozess')", name=op.f('ck_export_row_sheet')),
    sa.ForeignKeyConstraint(['email_id'], ['email.id'], name=op.f('fk_export_row_email_id')),
    sa.ForeignKeyConstraint(['export_id'], ['export.id'], name=op.f('fk_export_row_export_id')),
    sa.ForeignKeyConstraint(['firma_uid'], ['company.firma_uid'], name=op.f('fk_export_row_firma_uid')),
    sa.ForeignKeyConstraint(['person_id'], ['person.id'], name=op.f('fk_export_row_person_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_export_row'))
    )
    op.create_index('ix_export_row_export_id', 'export_row', ['export_id'], unique=False)
    op.create_index('ix_export_row_address', 'export_row', ['address'], unique=False)
    op.create_index('ix_export_row_person_id', 'export_row', ['person_id'], unique=False)


def downgrade():
    # Only ever run in a test database: lead_engine/migrate.py refuses every
    # other one.
    op.drop_index('ix_export_row_person_id', table_name='export_row')
    op.drop_index('ix_export_row_address', table_name='export_row')
    op.drop_index('ix_export_row_export_id', table_name='export_row')
    op.drop_table('export_row')
    op.drop_index('ix_export_search_id', table_name='export')
    op.drop_table('export')
    op.drop_index('ix_postcode_area_district', table_name='postcode_area')
    op.drop_index('ix_postcode_area_state', table_name='postcode_area')
    op.drop_index('ix_postcode_area_postcode', table_name='postcode_area')
    op.drop_table('postcode_area')
    op.drop_column('suppression_list', 'added_by')
    op.drop_column('search', 'archived_at')
