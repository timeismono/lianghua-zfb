"""quant2 s02.3 financial data & news center (additive only)

Revision ID: 0009_quant2_s023
Revises: 0008_quant2_s022
"""
from alembic import op
import sqlalchemy as sa

revision = '0009_quant2_s023'
down_revision = '0008_quant2_s022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('quant2_market_data_providers',
        sa.PrimaryKeyConstraint('provider_id'),
        sa.Column('provider_id', sa.String(length=40), nullable=False),
        sa.Column('provider_name', sa.String(length=120), nullable=False),
        sa.Column('provider_type', sa.String(length=32), nullable=False),
        sa.Column('supported_assets', sa.JSON(), nullable=False),
        sa.Column('supported_fields', sa.JSON(), nullable=False),
        sa.Column('authentication_type', sa.String(length=32), nullable=False),
        sa.Column('api_key_status', sa.String(length=24), nullable=False),
        sa.Column('rate_limit', sa.String(length=120), nullable=True),
        sa.Column('timeout_seconds', sa.Integer(), nullable=False),
        sa.Column('retry_policy', sa.String(length=120), nullable=False),
        sa.Column('availability_status', sa.String(length=24), nullable=False),
        sa.Column('data_quality', sa.String(length=24), nullable=False),
        sa.Column('request_count', sa.Integer(), nullable=False),
        sa.Column('error_count', sa.Integer(), nullable=False),
        sa.Column('rate_limited_count', sa.Integer(), nullable=False),
        sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_failure_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_data_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_quant2_market_data_providers_availability_status', 'quant2_market_data_providers', ['availability_status'])
    op.create_table('quant2_stock_daily',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('symbol', sa.String(length=16), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('open', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('high', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('low', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('close', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('volume', sa.Numeric(precision=24, scale=2), nullable=True),
        sa.Column('amount_cny', sa.Numeric(precision=24, scale=2), nullable=True),
        sa.Column('adjust', sa.String(length=16), nullable=False),
        sa.Column('source', sa.String(length=40), nullable=False),
        sa.Column('event_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('quality_status', sa.String(length=24), nullable=False),
        sa.UniqueConstraint('symbol', 'trade_date', 'source', 'adjust', name='uq_q2_stock_daily'),
    )
    op.create_index('ix_quant2_stock_daily_symbol', 'quant2_stock_daily', ['symbol'])
    op.create_index('ix_quant2_stock_daily_trade_date', 'quant2_stock_daily', ['trade_date'])
    op.create_table('quant2_news_sources',
        sa.PrimaryKeyConstraint('source_id'),
        sa.Column('source_id', sa.String(length=60), nullable=False),
        sa.Column('name', sa.String(length=160), nullable=False),
        sa.Column('provider_id', sa.String(length=40), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('url', sa.String(length=500), nullable=True),
        sa.Column('language', sa.String(length=16), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('license_note', sa.Text(), nullable=True),
        sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_failure_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False),
    )
    op.create_index('ix_quant2_news_sources_provider_id', 'quant2_news_sources', ['provider_id'])
    op.create_table('quant2_news_fetch_runs',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('source_id', sa.String(length=60), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('params', sa.JSON(), nullable=False),
        sa.Column('fetched', sa.Integer(), nullable=False),
        sa.Column('inserted', sa.Integer(), nullable=False),
        sa.Column('duplicates', sa.Integer(), nullable=False),
        sa.Column('invalid', sa.Integer(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_quant2_news_fetch_runs_source_id', 'quant2_news_fetch_runs', ['source_id'])
    op.create_index('ix_quant2_news_fetch_runs_status', 'quant2_news_fetch_runs', ['status'])
    op.create_table('quant2_news_items',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('source_id', sa.String(length=60), sa.ForeignKey('quant2_news_sources.source_id'), nullable=False),
        sa.Column('external_id', sa.String(length=300), nullable=True),
        sa.Column('title', sa.String(length=600), nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('canonical_url', sa.String(length=1000), nullable=False),
        sa.Column('language', sa.String(length=16), nullable=False),
        sa.Column('author', sa.String(length=200), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('published_at_basis', sa.String(length=24), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('source_priority', sa.Integer(), nullable=False),
        sa.Column('ingestion_status', sa.String(length=24), nullable=False),
        sa.Column('data_quality', sa.String(length=24), nullable=False),
        sa.Column('duplicate_of', sa.String(length=36), nullable=True),
        sa.Column('event_cluster_id', sa.String(length=36), nullable=True),
        sa.Column('similarity_score', sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column('dedup_method', sa.String(length=32), nullable=True),
        sa.Column('gdelt_tone', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('raw', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('source_id', 'canonical_url', name='uq_q2_news_src_url'),
    )
    op.create_index('ix_quant2_news_items_published_at', 'quant2_news_items', ['published_at'])
    op.create_index('ix_quant2_news_items_source_id', 'quant2_news_items', ['source_id'])
    op.create_index('ix_quant2_news_items_duplicate_of', 'quant2_news_items', ['duplicate_of'])
    op.create_index('ix_quant2_news_items_canonical_url', 'quant2_news_items', ['canonical_url'])
    op.create_index('ix_quant2_news_items_content_hash', 'quant2_news_items', ['content_hash'])
    op.create_index('ix_quant2_news_items_event_cluster_id', 'quant2_news_items', ['event_cluster_id'])
    op.create_table('quant2_news_events',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('news_id', sa.String(length=36), sa.ForeignKey('quant2_news_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_type', sa.String(length=48), nullable=False),
        sa.Column('event_confidence', sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column('classification_method', sa.String(length=40), nullable=False),
        sa.Column('model_version', sa.String(length=40), nullable=False),
        sa.Column('evidence', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('news_id', 'event_type', 'model_version', name='uq_q2_news_event'),
    )
    op.create_index('ix_quant2_news_events_news_id', 'quant2_news_events', ['news_id'])
    op.create_index('ix_quant2_news_events_event_type', 'quant2_news_events', ['event_type'])
    op.create_table('quant2_news_sentiment_snapshots',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('news_id', sa.String(length=36), sa.ForeignKey('quant2_news_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('scope', sa.String(length=24), nullable=False),
        sa.Column('entity_id', sa.String(length=80), nullable=True),
        sa.Column('sentiment_score', sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column('sentiment_label', sa.String(length=24), nullable=False),
        sa.Column('confidence', sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column('impact_direction', sa.String(length=24), nullable=False),
        sa.Column('affected_entities', sa.JSON(), nullable=False),
        sa.Column('affected_industries', sa.JSON(), nullable=False),
        sa.Column('event_type', sa.String(length=48), nullable=True),
        sa.Column('reasoning', sa.Text(), nullable=True),
        sa.Column('model_name', sa.String(length=60), nullable=False),
        sa.Column('model_version', sa.String(length=40), nullable=False),
        sa.Column('analyzed_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('news_id', 'scope', 'entity_id', 'model_version', name='uq_q2_news_sent'),
        sa.CheckConstraint('sentiment_score >= -1 AND sentiment_score <= 1', name='ck_q2_sent_range'),
    )
    op.create_index('ix_quant2_news_sentiment_snapshots_entity_id', 'quant2_news_sentiment_snapshots', ['entity_id'])
    op.create_index('ix_quant2_news_sentiment_snapshots_news_id', 'quant2_news_sentiment_snapshots', ['news_id'])
    op.create_index('ix_quant2_news_sentiment_snapshots_scope', 'quant2_news_sentiment_snapshots', ['scope'])
    op.create_table('quant2_news_entity_links',
        sa.PrimaryKeyConstraint('id'),
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('news_id', sa.String(length=36), sa.ForeignKey('quant2_news_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('entity_type', sa.String(length=24), nullable=False),
        sa.Column('entity_id', sa.String(length=80), nullable=False),
        sa.Column('entity_name', sa.String(length=200), nullable=True),
        sa.Column('relation_type', sa.String(length=48), nullable=False),
        sa.Column('confidence', sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column('evidence_source', sa.String(length=120), nullable=False),
        sa.Column('evidence', sa.Text(), nullable=True),
        sa.Column('exposure_type', sa.String(length=48), nullable=True),
        sa.Column('exposure_weight', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('data_as_of', sa.Date(), nullable=True),
        sa.Column('valid_from', sa.DateTime(timezone=True), nullable=True),
        sa.Column('valid_to', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('news_id', 'entity_type', 'entity_id', 'relation_type', name='uq_q2_news_link'),
    )
    op.create_index('ix_quant2_news_entity_links_entity_type', 'quant2_news_entity_links', ['entity_type'])
    op.create_index('ix_quant2_news_entity_links_entity_id', 'quant2_news_entity_links', ['entity_id'])
    op.create_index('ix_quant2_news_entity_links_news_id', 'quant2_news_entity_links', ['news_id'])


def downgrade() -> None:
    op.drop_table('quant2_news_entity_links')
    op.drop_table('quant2_news_sentiment_snapshots')
    op.drop_table('quant2_news_events')
    op.drop_table('quant2_news_items')
    op.drop_table('quant2_news_fetch_runs')
    op.drop_table('quant2_news_sources')
    op.drop_table('quant2_stock_daily')
    op.drop_table('quant2_market_data_providers')
