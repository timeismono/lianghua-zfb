"""D02-B06 quality governance (additive).

Versioned quality rules + idempotent quality runs + append-only
adjudications. Issues reuse quant2_data_quality (A02 F.1). Raw data
untouched, no trust level raised. Downgrade blocked while rows exist.

Revision ID: 0025_quant2_d02b06_quality
Revises: 0024_quant2_d02b05_xsrc
"""
from alembic import op
import sqlalchemy as sa

revision = '0025_quant2_d02b06_quality'
down_revision = '0024_quant2_d02b05_xsrc'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('quant2_quality_rule_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('rule_version', sa.String(length=60), nullable=False),
    sa.Column('data_domain', sa.String(length=40), nullable=False),
    sa.Column('config', sa.JSON(), nullable=False),
    sa.Column('config_hash', sa.String(length=64), nullable=False),
    sa.Column('actor', sa.String(length=80), nullable=False),
    sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.CheckConstraint('length(config_hash) = 64', name='ck_q2_quality_rule_hash'),
    sa.UniqueConstraint('rule_version', 'data_domain', name='uq_q2_quality_rule_domain'),
    )
    op.create_index('ix_q2_quality_rule_pit', 'quant2_quality_rule_versions', ['data_domain', 'available_at'], unique=False)
    op.create_index('ix_quant2_quality_rule_versions_config_hash', 'quant2_quality_rule_versions', ['config_hash'], unique=False)
    op.create_index('ix_quant2_quality_rule_versions_data_domain', 'quant2_quality_rule_versions', ['data_domain'], unique=False)
    op.create_index('ix_quant2_quality_rule_versions_rule_version', 'quant2_quality_rule_versions', ['rule_version'], unique=False)
    op.create_table('quant2_quality_runs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('data_domain', sa.String(length=40), nullable=False),
    sa.Column('rule_version', sa.String(length=60), nullable=False),
    sa.Column('cutoff', sa.DateTime(timezone=True), nullable=False),
    sa.Column('input_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('summary', sa.JSON(), nullable=False),
    sa.Column('actor', sa.String(length=80), nullable=False),
    sa.Column('executed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.CheckConstraint('available_at = executed_at', name='ck_q2_quality_run_avail'),
    sa.CheckConstraint("status IN ('PASS','WARNING','FAIL','BLOCKED')", name='ck_q2_quality_run_status'),
    sa.UniqueConstraint('data_domain', 'rule_version', 'cutoff', 'input_hash', name='uq_q2_quality_run_idempotent'),
    )
    op.create_index('ix_q2_quality_run_pit', 'quant2_quality_runs', ['data_domain', 'cutoff', 'available_at'], unique=False)
    op.create_index('ix_quant2_quality_runs_data_domain', 'quant2_quality_runs', ['data_domain'], unique=False)
    op.create_index('ix_quant2_quality_runs_input_hash', 'quant2_quality_runs', ['input_hash'], unique=False)
    op.create_index('ix_quant2_quality_runs_status', 'quant2_quality_runs', ['status'], unique=False)
    op.create_table('quant2_quality_adjudications',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('issue_id', sa.String(length=36), nullable=False),
    sa.Column('run_id', sa.String(length=36), nullable=True),
    sa.Column('decision', sa.String(length=32), nullable=False),
    sa.Column('basis', sa.Text(), nullable=False),
    sa.Column('actor', sa.String(length=80), nullable=False),
    sa.Column('formal_research_eligible', sa.Boolean(), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('prev_adjudication_id', sa.String(length=36), nullable=True),
    sa.Column('adjudication_hash', sa.String(length=64), nullable=False),
    sa.Column('detail', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.CheckConstraint("decision IN ('ACKNOWLEDGED','CONFIRMED_ISSUE','EXPLAINED_MISSING','QUARANTINE_CONFIRMED','UNRESOLVED_CONFIRMED','SUPERSEDED')", name='ck_q2_quality_adj_decision'),
    sa.CheckConstraint('formal_research_eligible = false', name='ck_q2_quality_adj_never_formal'),
    )
    op.create_index('ix_q2_quality_adj_pit', 'quant2_quality_adjudications', ['issue_id', 'available_at'], unique=False)
    op.create_index('ix_quant2_quality_adjudications_adjudication_hash', 'quant2_quality_adjudications', ['adjudication_hash'], unique=False)
    op.create_index('ix_quant2_quality_adjudications_issue_id', 'quant2_quality_adjudications', ['issue_id'], unique=False)
    op.create_index('ix_quant2_quality_adjudications_run_id', 'quant2_quality_adjudications', ['run_id'], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    for table in ('quant2_quality_rule_versions', 'quant2_quality_runs',
                  'quant2_quality_adjudications'):
        count = bind.execute(
            sa.text(f"SELECT count(*) FROM {table}")).scalar()
        if count:
            raise RuntimeError(
                f"0025 downgrade blocked: {table} rows exist "
                f"({count}); restore pre-migration backup.")
    op.drop_table('quant2_quality_adjudications')
    op.drop_table('quant2_quality_runs')
    op.drop_table('quant2_quality_rule_versions')
