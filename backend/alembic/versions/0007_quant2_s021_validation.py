"""quant2 s02.1 confidence/stability/validation tables (additive only)

Revision ID: 0007_quant2_s021
Revises: 0006_quant2_screener
"""
from alembic import op
import sqlalchemy as sa

revision = '0007_quant2_s021'
down_revision = '0006_quant2_screener'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'quant2_fund_confidence_snapshots',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('fund_code', sa.String(length=12), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('level', sa.String(length=16), nullable=False),
        sa.Column('entity_key', sa.String(length=240), nullable=True),
        sa.Column('peer_entity_count', sa.Integer(), nullable=True),
        sa.Column('factor_count', sa.Integer(), nullable=True),
        sa.Column('validation_status', sa.String(length=24), nullable=True),
        sa.Column('screening_run_id', sa.String(length=36), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['screening_run_id'], ['quant2_screening_runs.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_quant2_fund_confidence_snapshots_fund_code'),
                    'quant2_fund_confidence_snapshots', ['fund_code'])
    op.create_index(op.f('ix_quant2_fund_confidence_snapshots_as_of_date'),
                    'quant2_fund_confidence_snapshots', ['as_of_date'])
    op.create_index(op.f('ix_quant2_fund_confidence_snapshots_level'),
                    'quant2_fund_confidence_snapshots', ['level'])
    op.create_index(op.f('ix_quant2_fund_confidence_snapshots_entity_key'),
                    'quant2_fund_confidence_snapshots', ['entity_key'])
    for table in ('quant2_factor_stability_runs', 'quant2_validation_runs'):
        cols = [
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('status', sa.String(length=16), nullable=False),
        ]
        if table == 'quant2_factor_stability_runs':
            cols.append(sa.Column('as_of_date', sa.Date(), nullable=True))
        cols += [
            sa.Column('params', sa.JSON(), nullable=False),
            sa.Column('result', sa.JSON(), nullable=False),
            sa.Column('error', sa.Text(), nullable=True),
            sa.Column('created_by', sa.String(length=36), nullable=True),
            sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        ]
        op.create_table(table, *cols)
        op.create_index(op.f(f'ix_{table}_status'), table, ['status'])


def downgrade() -> None:
    for table in ('quant2_validation_runs', 'quant2_factor_stability_runs'):
        op.drop_index(op.f(f'ix_{table}_status'), table_name=table)
        op.drop_table(table)
    for col in ('entity_key', 'level', 'as_of_date', 'fund_code'):
        op.drop_index(op.f(f'ix_quant2_fund_confidence_snapshots_{col}'),
                      table_name='quant2_fund_confidence_snapshots')
    op.drop_table('quant2_fund_confidence_snapshots')
