"""D02-B03 stock daily versions + adjustment factors (additive).

Append-only unadjusted stock bars and raw cumulative adjustment-factor
versions with PIT evidence. Legacy quant2_stock_daily untouched.
Downgrade blocked while version/factor rows exist (restore the
pre-migration backup for formal rollback; never delete history).

Revision ID: 0022_quant2_d02b03_stock
Revises: 0021_quant2_d02b02_r1
"""
from alembic import op
import sqlalchemy as sa


revision = '0022_quant2_d02b03_stock'
down_revision = '0021_quant2_d02b02_r1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('quant2_stock_daily_versions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('security_id', sa.String(length=48), nullable=False),
        sa.Column('market', sa.String(length=16), nullable=False),
        sa.Column('code', sa.String(length=12), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('open', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('high', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('low', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('close', sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column('volume', sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column('volume_unit', sa.String(length=24), nullable=False),
        sa.Column('amount', sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column('amount_unit', sa.String(length=24), nullable=False),
        sa.Column('change_pct', sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column('currency', sa.String(length=8), nullable=False),
        sa.Column('adjustment', sa.String(length=16), nullable=False),
        sa.Column('source', sa.String(length=60), nullable=False),
        sa.Column('source_record_id', sa.String(length=200), nullable=False),
        sa.Column('version', sa.String(length=80), nullable=False),
        sa.Column('raw_payload_hash', sa.String(length=64), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(length=40), nullable=False),
        sa.Column('basis_level', sa.String(length=1), nullable=False),
        sa.Column('evidence_class', sa.String(length=32), nullable=False),
        sa.Column('is_revision', sa.Boolean(), nullable=False),
        sa.Column('quality_status', sa.String(length=24), nullable=False),
        sa.Column('quality_detail', sa.String(length=300), nullable=True),
        sa.Column('collection_run_id', sa.String(length=36), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("security_id = market || ':' || code", name='ck_q2_stock_daily_v_identity'),
        sa.CheckConstraint("(available_at IS NULL) = (basis_level = 'D')", name='ck_q2_stock_daily_v_avail_d'),
        sa.CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')", name='ck_q2_stock_daily_v_market'),
        sa.CheckConstraint("evidence_class IN ('ORIGINAL_RULE','BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')", name='ck_q2_stock_daily_v_evidence'),
        sa.CheckConstraint('length(currency) = 3', name='ck_q2_stock_daily_v_currency'),
        sa.CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD','UNKNOWN')", name='ck_q2_stock_daily_v_adjustment'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_q2_stock_daily_v_identity', 'quant2_stock_daily_versions', ['source', 'source_record_id', 'version'])
    op.create_index('ix_q2_stock_daily_v_pit', 'quant2_stock_daily_versions', ['security_id', 'trade_date', 'available_at'])
    op.create_index('ix_quant2_stock_daily_versions_code', 'quant2_stock_daily_versions', ['code'])
    op.create_index('ix_quant2_stock_daily_versions_collection_run_id', 'quant2_stock_daily_versions', ['collection_run_id'])
    op.create_index('ix_quant2_stock_daily_versions_market', 'quant2_stock_daily_versions', ['market'])
    op.create_index('ix_quant2_stock_daily_versions_raw_payload_hash', 'quant2_stock_daily_versions', ['raw_payload_hash'])
    op.create_index('ix_quant2_stock_daily_versions_security_id', 'quant2_stock_daily_versions', ['security_id'])
    op.create_index('ix_quant2_stock_daily_versions_source', 'quant2_stock_daily_versions', ['source'])
    op.create_index('ix_quant2_stock_daily_versions_source_record_id', 'quant2_stock_daily_versions', ['source_record_id'])
    op.create_index('ix_quant2_stock_daily_versions_trade_date', 'quant2_stock_daily_versions', ['trade_date'])
    op.create_table('quant2_stock_adjust_factors',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('security_id', sa.String(length=48), nullable=False),
        sa.Column('market', sa.String(length=16), nullable=False),
        sa.Column('code', sa.String(length=12), nullable=False),
        sa.Column('effective_date', sa.Date(), nullable=False),
        sa.Column('factor', sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column('raw_factor_text', sa.String(length=80), nullable=True),
        sa.Column('factor_convention', sa.String(length=24), nullable=False),
        sa.Column('base_date', sa.Date(), nullable=True),
        sa.Column('event_type', sa.String(length=24), nullable=False),
        sa.Column('verification_status', sa.String(length=24), nullable=False),
        sa.Column('source', sa.String(length=60), nullable=False),
        sa.Column('source_record_id', sa.String(length=200), nullable=False),
        sa.Column('version', sa.String(length=80), nullable=False),
        sa.Column('raw_payload_hash', sa.String(length=64), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('disclosed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(length=40), nullable=False),
        sa.Column('basis_level', sa.String(length=1), nullable=False),
        sa.Column('evidence_class', sa.String(length=32), nullable=False),
        sa.Column('is_revision', sa.Boolean(), nullable=False),
        sa.Column('quality_status', sa.String(length=24), nullable=False),
        sa.Column('quality_detail', sa.String(length=300), nullable=True),
        sa.Column('collection_run_id', sa.String(length=36), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')", name='ck_q2_stock_factor_market'),
        sa.CheckConstraint("event_type IN ('BASELINE','DIVIDEND','BONUS','SPLIT','RIGHTS','COMBINED','UNKNOWN')", name='ck_q2_stock_factor_event'),
        sa.CheckConstraint("(available_at IS NULL) = (basis_level = 'D')", name='ck_q2_stock_factor_avail_d'),
        sa.CheckConstraint('factor IS NULL OR factor > 0', name='ck_q2_stock_factor_positive'),
        sa.CheckConstraint("evidence_class IN ('ORIGINAL_RULE','BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')", name='ck_q2_stock_factor_evidence'),
        sa.CheckConstraint("factor_convention IN ('CUMULATIVE','UNKNOWN')", name='ck_q2_stock_factor_convention'),
        sa.CheckConstraint("security_id = market || ':' || code", name='ck_q2_stock_factor_identity'),
        sa.CheckConstraint("verification_status IN ('VERIFIED','UNVERIFIED','QUARANTINED')", name='ck_q2_stock_factor_verification'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_q2_stock_factor_identity', 'quant2_stock_adjust_factors', ['source', 'source_record_id', 'version'])
    op.create_index('ix_q2_stock_factor_pit', 'quant2_stock_adjust_factors', ['security_id', 'effective_date', 'available_at'])
    op.create_index('ix_quant2_stock_adjust_factors_code', 'quant2_stock_adjust_factors', ['code'])
    op.create_index('ix_quant2_stock_adjust_factors_collection_run_id', 'quant2_stock_adjust_factors', ['collection_run_id'])
    op.create_index('ix_quant2_stock_adjust_factors_effective_date', 'quant2_stock_adjust_factors', ['effective_date'])
    op.create_index('ix_quant2_stock_adjust_factors_market', 'quant2_stock_adjust_factors', ['market'])
    op.create_index('ix_quant2_stock_adjust_factors_raw_payload_hash', 'quant2_stock_adjust_factors', ['raw_payload_hash'])
    op.create_index('ix_quant2_stock_adjust_factors_security_id', 'quant2_stock_adjust_factors', ['security_id'])
    op.create_index('ix_quant2_stock_adjust_factors_source', 'quant2_stock_adjust_factors', ['source'])
    op.create_index('ix_quant2_stock_adjust_factors_source_record_id', 'quant2_stock_adjust_factors', ['source_record_id'])
    op.create_table('quant2_stock_collection_runs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('security_id', sa.String(length=48), nullable=False),
        sa.Column('source', sa.String(length=60), nullable=False),
        sa.Column('interface', sa.String(length=80), nullable=False),
        sa.Column('provider_code', sa.String(length=48), nullable=False),
        sa.Column('adjustment', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('raw_result_count', sa.Integer(), nullable=False),
        sa.Column('raw_result_hash', sa.String(length=64), nullable=True),
        sa.Column('range_from', sa.Date(), nullable=True),
        sa.Column('range_to', sa.Date(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD','UNKNOWN','FACTOR')", name='ck_q2_stock_run_adjustment'),
        sa.CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED','BLOCKED')", name='ck_q2_stock_run_status'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_quant2_stock_collection_runs_security_id', 'quant2_stock_collection_runs', ['security_id'])


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(sa.text("SELECT count(*) FROM quant2_stock_daily_versions")).scalar()
    if count:
        raise RuntimeError("0022 downgrade blocked: quant2_stock_daily_versions rows exist " f"({count}); restore pre-migration backup.")
    count = bind.execute(sa.text("SELECT count(*) FROM quant2_stock_adjust_factors")).scalar()
    if count:
        raise RuntimeError("0022 downgrade blocked: quant2_stock_adjust_factors rows exist " f"({count}); restore pre-migration backup.")
    count = bind.execute(sa.text("SELECT count(*) FROM quant2_stock_collection_runs")).scalar()
    if count:
        raise RuntimeError("0022 downgrade blocked: quant2_stock_collection_runs rows exist " f"({count}); restore pre-migration backup.")
    op.drop_index('ix_quant2_stock_collection_runs_security_id', table_name='quant2_stock_collection_runs')
    op.drop_table('quant2_stock_collection_runs')
    op.drop_index('ix_quant2_stock_adjust_factors_source_record_id', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_source', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_security_id', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_raw_payload_hash', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_market', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_effective_date', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_collection_run_id', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_adjust_factors_code', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_q2_stock_factor_pit', table_name='quant2_stock_adjust_factors')
    op.drop_index('ix_q2_stock_factor_identity', table_name='quant2_stock_adjust_factors')
    op.drop_table('quant2_stock_adjust_factors')
    op.drop_index('ix_quant2_stock_daily_versions_trade_date', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_source_record_id', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_source', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_security_id', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_raw_payload_hash', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_market', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_collection_run_id', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_quant2_stock_daily_versions_code', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_q2_stock_daily_v_pit', table_name='quant2_stock_daily_versions')
    op.drop_index('ix_q2_stock_daily_v_identity', table_name='quant2_stock_daily_versions')
    op.drop_table('quant2_stock_daily_versions')
