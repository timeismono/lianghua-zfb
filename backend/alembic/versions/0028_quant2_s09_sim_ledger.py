"""S09 simulated holdings ledger (additive, physically isolated).

sim_* tables only: simulated accounts/orders never touch real
holdings/ledger tables. T+1 timing fields mirror OrderTiming
(trading_rules is the single rule implementation). Upgrade only
creates tables; downgrade blocked while rows exist.

Revision ID: 0028_quant2_s09_sim_ledger
Revises: 0027_quant2_c04_observation_log
"""
from alembic import op
import sqlalchemy as sa

revision = '0028_quant2_s09_sim_ledger'
down_revision = '0027_quant2_c04_observation_log'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('sim_accounts',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('initial_cash_cny', sa.Numeric(18, 2), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.CheckConstraint('initial_cash_cny > 0', name='ck_sim_account_cash'),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_sim_account_name'),
    )
    op.create_table('sim_orders',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('account_id', sa.String(length=36), nullable=False),
    sa.Column('fund_code', sa.String(length=6), nullable=False),
    sa.Column('order_type', sa.String(length=12), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('amount_cny', sa.Numeric(18, 2), nullable=True),
    sa.Column('shares', sa.Numeric(18, 2), nullable=True),
    sa.Column('nav', sa.Numeric(18, 6), nullable=True),
    sa.Column('fee_cny', sa.Numeric(18, 2), nullable=False),
    sa.Column('fee_rate', sa.Numeric(10, 6), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('trade_date', sa.Date(), nullable=False),
    sa.Column('nav_date', sa.Date(), nullable=False),
    sa.Column('confirm_date', sa.Date(), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cash_arrival_date', sa.Date(), nullable=True),
    sa.Column('calendar_basis', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['account_id'], ['sim_accounts.id'],
                            ondelete='RESTRICT'),
    sa.CheckConstraint("order_type IN ('subscribe','redeem')",
                       name='ck_sim_order_type'),
    sa.CheckConstraint(
        "status IN ('pending','confirmed','cash_arrived')",
        name='ck_sim_order_status'),
    sa.CheckConstraint('length(fund_code) = 6', name='ck_sim_order_code'),
    sa.CheckConstraint('fee_cny >= 0 AND fee_rate >= 0',
                       name='ck_sim_order_fee'),
    sa.CheckConstraint(
        "(order_type = 'subscribe' AND amount_cny > 0) OR "
        "(order_type = 'redeem' AND shares > 0)",
        name='ck_sim_order_amount'),
    sa.CheckConstraint('nav IS NULL OR nav > 0', name='ck_sim_order_nav'),
    sa.CheckConstraint('confirm_date > trade_date',
                       name='ck_sim_order_t1'),
    )
    op.create_index('ix_sim_orders_account', 'sim_orders', ['account_id'])
    op.create_index('ix_sim_orders_account_status', 'sim_orders',
                    ['account_id', 'status'])


def downgrade() -> None:
    bind = op.get_bind()
    for table in ('sim_orders', 'sim_accounts'):
        count = bind.execute(
            sa.text(f'SELECT COUNT(*) FROM {table}')).scalar()
        if count:
            raise RuntimeError(
                f'refusing downgrade: {table} has {count} rows')
    op.drop_index('ix_sim_orders_account_status', table_name='sim_orders')
    op.drop_index('ix_sim_orders_account', table_name='sim_orders')
    op.drop_table('sim_orders')
    op.drop_table('sim_accounts')
