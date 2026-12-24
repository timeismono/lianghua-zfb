"""C07 industry classification/constituents + C08 commodity contracts.

Engineering layer only: registration tables with PIT available_at,
evidence requirements and explicit UNKNOWN/MISSING/BLOCKED states
in the service layer. No data is seeded, nothing is backfilled;
current snapshots can never masquerade as historical constituents
(service-layer refusal + HISTORICAL_EVIDENCE evidence CHECK).
Downgrade refuses while any table has rows.

Revision ID: 0030_quant2_c07_c08_industry_commodity
Revises: 0029_quant2_s09_sim_owner
"""
from alembic import op
import sqlalchemy as sa

revision = '0030_quant2_c07_c08_industry_commodity'
down_revision = '0029_quant2_s09_sim_owner'
branch_labels = None
depends_on = None

TABLES = ('quant2_industry_classifications',
          'quant2_industry_constituents',
          'quant2_commodity_contracts',
          'quant2_commodity_rollovers')


def upgrade() -> None:
    op.create_table(
        'quant2_industry_classifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('scheme', sa.String(80), nullable=False),
        sa.Column('version', sa.String(40), nullable=False),
        sa.Column('source', sa.String(120), nullable=False),
        sa.Column('basis', sa.String(24), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('evidence_ref', sa.String(500), nullable=True),
        sa.Column('raw_payload_hash', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('scheme', 'version',
                            name='uq_q2_ind_class_scheme_version'),
        sa.CheckConstraint(
            "basis IN ('HISTORICAL_EVIDENCE','CURRENT_SNAPSHOT')",
            name='ck_q2_ind_class_basis'),
        sa.CheckConstraint(
            'effective_to IS NULL OR effective_to >= effective_from',
            name='ck_q2_ind_class_effective'),
        sa.CheckConstraint(
            'length(trim(scheme)) > 0 AND length(trim(version)) > 0 '
            'AND length(trim(source)) > 0',
            name='ck_q2_ind_class_identity'),
        sa.CheckConstraint(
            'raw_payload_hash IS NULL OR length(raw_payload_hash) = 64',
            name='ck_q2_ind_class_hash'),
        sa.CheckConstraint(
            "basis <> 'HISTORICAL_EVIDENCE' OR (evidence_ref IS NOT NULL "
            'AND length(trim(evidence_ref)) > 0)',
            name='ck_q2_ind_class_hist_evidence'),
    )
    op.create_index('ix_q2_ind_class_pit',
                    'quant2_industry_classifications',
                    ['scheme', 'available_at'])
    op.create_table(
        'quant2_industry_constituents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('classification_id', sa.String(36),
                  sa.ForeignKey('quant2_industry_classifications.id',
                                ondelete='RESTRICT'), nullable=False),
        sa.Column('industry_code', sa.String(40), nullable=False),
        sa.Column('security_id', sa.String(40), nullable=False),
        sa.Column('weight', sa.Numeric(12, 8), nullable=True),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('classification_id', 'industry_code',
                            'security_id', 'effective_from',
                            name='uq_q2_ind_constituent'),
        sa.CheckConstraint(
            'effective_to IS NULL OR effective_to >= effective_from',
            name='ck_q2_ind_const_effective'),
        sa.CheckConstraint(
            'weight IS NULL OR (weight >= 0 AND weight <= 1)',
            name='ck_q2_ind_const_weight'),
        sa.CheckConstraint(
            'length(trim(industry_code)) > 0 '
            'AND length(trim(security_id)) > 0',
            name='ck_q2_ind_const_identity'),
    )
    op.create_index('ix_q2_ind_constituent_pit',
                    'quant2_industry_constituents',
                    ['classification_id', 'industry_code', 'available_at'])
    op.create_table(
        'quant2_commodity_contracts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('exchange', sa.String(20), nullable=False),
        sa.Column('product_code', sa.String(20), nullable=False),
        sa.Column('contract_code', sa.String(30), nullable=False),
        sa.Column('delivery_month', sa.String(7), nullable=False),
        sa.Column('listed_date', sa.Date(), nullable=True),
        sa.Column('last_trade_date', sa.Date(), nullable=True),
        sa.Column('night_session', sa.Boolean(), nullable=False),
        sa.Column('source', sa.String(120), nullable=False),
        sa.Column('evidence_ref', sa.String(500), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('exchange', 'contract_code',
                            name='uq_q2_cmdty_contract'),
        sa.CheckConstraint('length(delivery_month) = 7',
                           name='ck_q2_cmdty_delivery_month'),
        sa.CheckConstraint(
            'last_trade_date IS NULL OR listed_date IS NULL '
            'OR last_trade_date >= listed_date',
            name='ck_q2_cmdty_dates'),
        sa.CheckConstraint(
            'length(trim(exchange)) > 0 AND length(trim(product_code)) > 0 '
            'AND length(trim(contract_code)) > 0 '
            'AND length(trim(source)) > 0',
            name='ck_q2_cmdty_identity'),
    )
    op.create_index('ix_q2_cmdty_contract_product',
                    'quant2_commodity_contracts',
                    ['exchange', 'product_code', 'available_at'])
    op.create_table(
        'quant2_commodity_rollovers',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('exchange', sa.String(20), nullable=False),
        sa.Column('product_code', sa.String(20), nullable=False),
        sa.Column('from_contract', sa.String(30), nullable=False),
        sa.Column('to_contract', sa.String(30), nullable=False),
        sa.Column('effective_date', sa.Date(), nullable=False),
        sa.Column('rule', sa.String(200), nullable=False),
        sa.Column('evidence_ref', sa.String(500), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('exchange', 'product_code', 'effective_date',
                            name='uq_q2_cmdty_rollover'),
        sa.CheckConstraint('from_contract <> to_contract',
                           name='ck_q2_cmdty_rollover_change'),
        sa.CheckConstraint(
            'length(trim(evidence_ref)) > 0 AND length(trim(rule)) > 0',
            name='ck_q2_cmdty_rollover_evidence'),
    )
    op.create_index('ix_q2_cmdty_rollover_pit',
                    'quant2_commodity_rollovers',
                    ['exchange', 'product_code', 'available_at'])


def downgrade() -> None:
    bind = op.get_bind()
    for table in TABLES:
        count = bind.execute(
            sa.text(f'SELECT COUNT(*) FROM {table}')).scalar()
        if count:
            raise RuntimeError(
                f'refusing downgrade: {table} has {count} rows; '
                'governance evidence must not be silently dropped')
    op.drop_index('ix_q2_cmdty_rollover_pit',
                  table_name='quant2_commodity_rollovers')
    op.drop_table('quant2_commodity_rollovers')
    op.drop_index('ix_q2_cmdty_contract_product',
                  table_name='quant2_commodity_contracts')
    op.drop_table('quant2_commodity_contracts')
    op.drop_index('ix_q2_ind_constituent_pit',
                  table_name='quant2_industry_constituents')
    op.drop_table('quant2_industry_constituents')
    op.drop_index('ix_q2_ind_class_pit',
                  table_name='quant2_industry_classifications')
    op.drop_table('quant2_industry_classifications')
