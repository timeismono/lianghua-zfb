"""quant2 d01 trading calendar infrastructure (additive)

- quant2_calendar_snapshots: append-only fetch batches, raw payload kept
- quant2_trading_calendar: append-only version rows per market/date/source,
  PIT selection by available_at (strictly before as_of cutoff)

No existing table is altered; downgrade drops only the two new tables.

Revision ID: 0012_quant2_d01_calendar
Revises: 0011_quant2_s023e
"""
from alembic import op
import sqlalchemy as sa

revision = '0012_quant2_d01_calendar'
down_revision = '0011_quant2_s023e'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'quant2_calendar_snapshots',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('market', sa.String(16), nullable=False),
        sa.Column('source', sa.String(60), nullable=False),
        sa.Column('source_tier', sa.String(16), nullable=False),
        sa.Column('source_url', sa.String(500), nullable=True),
        sa.Column('calendar_basis', sa.String(60), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(40), nullable=False),
        sa.Column('basis_level', sa.String(1), nullable=False),
        sa.Column('coverage_start', sa.Date(), nullable=True),
        sa.Column('coverage_end', sa.Date(), nullable=True),
        sa.Column('record_count', sa.Integer(), nullable=False),
        sa.Column('raw_payload', sa.Text(), nullable=True),
        sa.Column('raw_payload_hash', sa.String(64), nullable=False),
        sa.Column('quality_status', sa.String(24), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("market IN ('SSE','SZSE','BSE','HKEX')",
                           name='ck_q2_cal_snap_market'),
        sa.CheckConstraint("source_tier IN ('OFFICIAL','THIRD_PARTY')",
                           name='ck_q2_cal_snap_tier'),
        sa.CheckConstraint("basis_level IN ('A','B','C','D')",
                           name='ck_q2_cal_snap_basis_level'),
    )
    op.create_index('ix_quant2_calendar_snapshots_market',
                    'quant2_calendar_snapshots', ['market'])
    op.create_index('ix_quant2_calendar_snapshots_source',
                    'quant2_calendar_snapshots', ['source'])
    op.create_index('ix_quant2_calendar_snapshots_raw_payload_hash',
                    'quant2_calendar_snapshots', ['raw_payload_hash'])

    op.create_table(
        'quant2_trading_calendar',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('market', sa.String(16), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('is_open', sa.Boolean(), nullable=True),
        sa.Column('session_type', sa.String(24), nullable=False),
        sa.Column('day_type', sa.String(32), nullable=False),
        sa.Column('holiday_name', sa.String(80), nullable=True),
        sa.Column('source', sa.String(60), nullable=False),
        sa.Column('source_tier', sa.String(16), nullable=False),
        sa.Column('source_record_id', sa.String(120), nullable=False),
        sa.Column('version', sa.String(80), nullable=False),
        sa.Column('snapshot_id', sa.String(36),
                  sa.ForeignKey('quant2_calendar_snapshots.id',
                                ondelete='RESTRICT'), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(40), nullable=False),
        sa.Column('basis_level', sa.String(1), nullable=False),
        sa.Column('calendar_basis', sa.String(60), nullable=False),
        sa.Column('quality_status', sa.String(24), nullable=False),
        sa.Column('quality_detail', sa.String(120), nullable=True),
        sa.Column('raw_payload_hash', sa.String(64), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('source', 'market', 'source_record_id', 'version',
                            'available_at', 'raw_payload_hash',
                            name='uq_q2_trading_calendar_version'),
        sa.CheckConstraint("market IN ('SSE','SZSE','BSE','HKEX')",
                           name='ck_q2_cal_market'),
        sa.CheckConstraint("source_tier IN ('OFFICIAL','THIRD_PARTY')",
                           name='ck_q2_cal_tier'),
        sa.CheckConstraint("basis_level IN ('A','B','C','D')",
                           name='ck_q2_cal_basis_level'),
        sa.CheckConstraint("(basis_level = 'D') = (available_at IS NULL)",
                           name='ck_q2_cal_d_level_null_available'),
    )
    op.create_index('ix_quant2_trading_calendar_market',
                    'quant2_trading_calendar', ['market'])
    op.create_index('ix_quant2_trading_calendar_trade_date',
                    'quant2_trading_calendar', ['trade_date'])
    op.create_index('ix_quant2_trading_calendar_source',
                    'quant2_trading_calendar', ['source'])
    op.create_index('ix_quant2_trading_calendar_source_record_id',
                    'quant2_trading_calendar', ['source_record_id'])
    op.create_index('ix_quant2_trading_calendar_snapshot_id',
                    'quant2_trading_calendar', ['snapshot_id'])
    op.create_index('ix_quant2_trading_calendar_available_at',
                    'quant2_trading_calendar', ['available_at'])
    op.create_index('ix_quant2_trading_calendar_quality_status',
                    'quant2_trading_calendar', ['quality_status'])
    op.create_index('ix_q2_trading_calendar_pit',
                    'quant2_trading_calendar',
                    ['market', 'trade_date', 'available_at'])


def downgrade() -> None:
    op.drop_table('quant2_trading_calendar')
    op.drop_table('quant2_calendar_snapshots')
