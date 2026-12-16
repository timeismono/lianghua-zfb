"""quant2 s02.2 factor research tables (additive only)

Revision ID: 0008_quant2_s022
Revises: 0007_quant2_s021
"""
from alembic import op
import sqlalchemy as sa

revision = '0008_quant2_s022'
down_revision = '0007_quant2_s021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'quant2_factor_experiments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('result_status', sa.String(length=24), nullable=True),
        sa.Column('params', sa.JSON(), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('factor_version', sa.String(length=40), nullable=False),
        sa.Column('config_version', sa.String(length=40), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=True),
        sa.Column('train_period', sa.JSON(), nullable=False),
        sa.Column('validation_period', sa.JSON(), nullable=False),
        sa.Column('test_period', sa.JSON(), nullable=False),
        sa.Column('sample_size', sa.Integer(), nullable=False),
        sa.Column('independent_subjects', sa.Integer(), nullable=False),
        sa.Column('data_quality', sa.JSON(), nullable=False),
        sa.Column('execution_seconds', sa.Float(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(length=36), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_quant2_factor_experiments_kind'),
                    'quant2_factor_experiments', ['kind'])
    op.create_index(op.f('ix_quant2_factor_experiments_status'),
                    'quant2_factor_experiments', ['status'])
    op.create_table(
        'quant2_factor_registry',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('factor_id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('category', sa.String(length=32), nullable=False),
        sa.Column('implementation_status', sa.String(length=24), nullable=False),
        sa.Column('direction', sa.Integer(), nullable=False),
        sa.Column('research_status', sa.String(length=32), nullable=True),
        sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('last_experiment_id', sa.String(length=36), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['last_experiment_id'],
                                ['quant2_factor_experiments.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('factor_id', 'version', name='uq_q2_factor_registry'),
    )
    for col in ('factor_id', 'category', 'implementation_status', 'research_status'):
        op.create_index(op.f(f'ix_quant2_factor_registry_{col}'),
                        'quant2_factor_registry', [col])
    op.create_table(
        'quant2_factor_ic_results',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('run_id', sa.String(length=36), nullable=False),
        sa.Column('factor_id', sa.String(length=64), nullable=False),
        sa.Column('horizon_days', sa.Integer(), nullable=False),
        sa.Column('scope', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('mean_rank_ic', sa.Float(), nullable=True),
        sa.Column('p_value', sa.Float(), nullable=True),
        sa.Column('q_value', sa.Float(), nullable=True),
        sa.Column('windows', sa.Integer(), nullable=False),
        sa.Column('subjects', sa.Integer(), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['run_id'], ['quant2_factor_experiments.id'],
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'factor_id', 'horizon_days', 'scope',
                            name='uq_q2_factor_ic'),
    )
    for col in ('run_id', 'factor_id', 'horizon_days', 'scope'):
        op.create_index(op.f(f'ix_quant2_factor_ic_results_{col}'),
                        'quant2_factor_ic_results', [col])
    for table in ('quant2_factor_correlation_runs', 'quant2_factor_ablation_runs'):
        op.create_table(
            table,
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('run_id', sa.String(length=36), nullable=False),
            sa.Column('status', sa.String(length=16), nullable=False),
            sa.Column('result', sa.JSON(), nullable=False),
            sa.Column('error', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['run_id'], ['quant2_factor_experiments.id'],
                                    ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f(f'ix_{table}_run_id'), table, ['run_id'])


def downgrade() -> None:
    for table in ('quant2_factor_ablation_runs', 'quant2_factor_correlation_runs'):
        op.drop_index(op.f(f'ix_{table}_run_id'), table_name=table)
        op.drop_table(table)
    for col in ('scope', 'horizon_days', 'factor_id', 'run_id'):
        op.drop_index(op.f(f'ix_quant2_factor_ic_results_{col}'),
                      table_name='quant2_factor_ic_results')
    op.drop_table('quant2_factor_ic_results')
    for col in ('research_status', 'implementation_status', 'category', 'factor_id'):
        op.drop_index(op.f(f'ix_quant2_factor_registry_{col}'),
                      table_name='quant2_factor_registry')
    op.drop_table('quant2_factor_registry')
    op.drop_index(op.f('ix_quant2_factor_experiments_status'),
                  table_name='quant2_factor_experiments')
    op.drop_index(op.f('ix_quant2_factor_experiments_kind'),
                  table_name='quant2_factor_experiments')
    op.drop_table('quant2_factor_experiments')
