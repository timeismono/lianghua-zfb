"""D02-B-C02 R5 per-fund calendar policy persistence (additive).

Append-only versioned FundCalendarPolicy records. Upgrade only
creates the table: no backfill, no trust upgrade, legacy semantics
unchanged. available_at NULL = D-level, never PIT-visible.
Downgrade blocked while rows exist.

Revision ID: 0026_quant2_c02_r5_fund_policy
Revises: 0025_quant2_d02b06_quality
"""
from alembic import op
import sqlalchemy as sa

revision = '0026_quant2_c02_r5_fund_policy'
down_revision = '0025_quant2_d02b06_quality'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('quant2_fund_calendar_policies',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('fund_code', sa.String(length=6), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('exchanges_required', sa.JSON(), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('effective_to', sa.Date(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('contract_clause_ref', sa.String(length=300), nullable=False),
    sa.Column('disclosure_cycle', sa.String(length=60), nullable=True),
    sa.Column('source', sa.String(length=40), nullable=False),
    sa.Column('pause_events', sa.JSON(), nullable=False),
    sa.Column('evidence_announcement_id', sa.String(length=36), nullable=True),
    sa.Column('raw_payload_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['evidence_announcement_id'],
                            ['quant2_calendar_announcements.id'],
                            ondelete='RESTRICT'),
    sa.UniqueConstraint('fund_code', 'version',
                        name='uq_q2_fund_policy_version'),
    sa.CheckConstraint('length(fund_code) = 6',
                       name='ck_q2_fund_policy_code_len'),
    sa.CheckConstraint('version > 0', name='ck_q2_fund_policy_version_pos'),
    sa.CheckConstraint(
        "category IN ('OTC','ETF','QDII','MULTI_MARKET','SPECIAL')",
        name='ck_q2_fund_policy_category'),
    sa.CheckConstraint(
        'length(CAST(exchanges_required AS VARCHAR)) > 2',
        name='ck_q2_fund_policy_exchanges_nonempty'),
    sa.CheckConstraint(
        'effective_to IS NULL OR effective_to >= effective_from',
        name='ck_q2_fund_policy_effective_range'),
    sa.CheckConstraint('length(trim(contract_clause_ref)) > 0',
                       name='ck_q2_fund_policy_contract_ref'),
    sa.CheckConstraint(
        "source IN ('fund_contract','manager_announcement',"
        "'custodian_notice')",
        name='ck_q2_fund_policy_source'),
    sa.CheckConstraint('length(raw_payload_hash) = 64',
                       name='ck_q2_fund_policy_hash'),
    )
    op.create_index('ix_q2_fund_policy_pit',
                    'quant2_fund_calendar_policies',
                    ['fund_code', 'available_at'], unique=False)
    op.create_index('ix_quant2_fund_calendar_policies_fund_code',
                    'quant2_fund_calendar_policies', ['fund_code'],
                    unique=False)
    op.create_index('ix_quant2_fund_calendar_policies_evidence',
                    'quant2_fund_calendar_policies',
                    ['evidence_announcement_id'], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(sa.text(
        "SELECT count(*) FROM quant2_fund_calendar_policies")).scalar()
    if count:
        raise RuntimeError(
            f"0026 downgrade blocked: quant2_fund_calendar_policies "
            f"rows exist ({count}); restore pre-migration backup.")
    op.drop_table('quant2_fund_calendar_policies')
