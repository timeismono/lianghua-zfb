"""C09 coverage-expansion sample planning.

Append-only deterministic stratified sample plans over the archive
snapshot (A02 targets: each category >= 50 candidate subjects,
ETF >= 20) with batch / daily-quota scheduling arithmetic.
Planning only: collection_authorized and formal eligibility are
CHECK-locked false, member status CHECK-locked
PLANNED_NOT_AUTHORIZED, denominator CHECK-locked UNKNOWN and
survivorship unresolved (no historical liquidation universe
source). No data is seeded and nothing is collected; the first
real NAV sync scope still needs separate owner approval.
Downgrade refuses while rows exist.

Revision ID: 0032_quant2_c09_cov
Revises: 0031_quant2_c06_corp_ev
"""
from alembic import op
import sqlalchemy as sa

revision = '0032_quant2_c09_cov'
down_revision = '0031_quant2_c06_corp_ev'
branch_labels = None
depends_on = None

PLANS = 'quant2_coverage_expansion_plans'
MEMBERS = 'quant2_coverage_sample_members'


def upgrade() -> None:
    op.create_table(
        PLANS,
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_key', sa.String(64), nullable=False),
        sa.Column('version_seq', sa.Integer(), nullable=False),
        sa.Column('revision_of_id', sa.String(36),
                  sa.ForeignKey(f'{PLANS}.id', ondelete='RESTRICT'),
                  nullable=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('source', sa.String(40), nullable=False),
        sa.Column('selection_rule_version', sa.String(60),
                  nullable=False),
        sa.Column('seed', sa.String(120), nullable=False),
        sa.Column('targets', sa.JSON(), nullable=False),
        sa.Column('batch_size', sa.Integer(), nullable=False),
        sa.Column('daily_quota_subjects', sa.Integer(), nullable=False),
        sa.Column('min_interval_seconds', sa.Numeric(8, 3),
                  nullable=False),
        sa.Column('min_nav_points', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(40), nullable=False),
        sa.Column('denominator_status', sa.String(20), nullable=False),
        sa.Column('survivorship_status', sa.String(40), nullable=False),
        sa.Column('archive_snapshot_hash', sa.String(64),
                  nullable=False),
        sa.Column('member_count', sa.Integer(), nullable=False),
        sa.Column('collection_authorized', sa.Boolean(),
                  nullable=False),
        sa.Column('formal_research_eligible', sa.Boolean(),
                  nullable=False),
        sa.Column('created_by', sa.String(120), nullable=False),
        sa.Column('first_observed_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.UniqueConstraint('plan_key', 'version_seq',
                            name='uq_q2_cov_plan_seq'),
        sa.CheckConstraint("source = 'akshare'",
                           name='ck_q2_cov_plan_source'),
        sa.CheckConstraint(
            "status IN ('TARGET_SELECTED_CANDIDATE',"
            "'INSUFFICIENT_UNIVERSE')", name='ck_q2_cov_plan_status'),
        sa.CheckConstraint("denominator_status = 'UNKNOWN'",
                           name='ck_q2_cov_plan_denominator'),
        sa.CheckConstraint(
            "survivorship_status = 'SURVIVORSHIP_BIAS_UNRESOLVED'",
            name='ck_q2_cov_plan_survivorship'),
        sa.CheckConstraint('batch_size BETWEEN 1 AND 20',
                           name='ck_q2_cov_plan_batch'),
        sa.CheckConstraint('daily_quota_subjects BETWEEN 1 AND 200',
                           name='ck_q2_cov_plan_daily'),
        sa.CheckConstraint('batch_size <= daily_quota_subjects',
                           name='ck_q2_cov_plan_batch_le_daily'),
        sa.CheckConstraint('min_interval_seconds >= 1',
                           name='ck_q2_cov_plan_interval'),
        sa.CheckConstraint('min_nav_points >= 252',
                           name='ck_q2_cov_plan_min_points'),
        sa.CheckConstraint('member_count >= 0 AND version_seq >= 1',
                           name='ck_q2_cov_plan_counts'),
        sa.CheckConstraint(
            'length(plan_key) = 64 AND length(payload_hash) = 64 '
            'AND length(archive_snapshot_hash) = 64',
            name='ck_q2_cov_plan_hash_len'),
        sa.CheckConstraint(
            'NOT collection_authorized '
            'AND NOT formal_research_eligible',
            name='ck_q2_cov_plan_never_authorized'),
        sa.CheckConstraint(
            'length(trim(name)) > 0 AND length(trim(seed)) > 0 '
            'AND length(trim(created_by)) > 0',
            name='ck_q2_cov_plan_identity'),
    )
    op.create_index('ix_q2_cov_plan_status', PLANS,
                    ['status', 'first_observed_at'])
    op.create_index('ix_quant2_coverage_expansion_plans_plan_key',
                    PLANS, ['plan_key'])
    op.create_index('ix_quant2_coverage_expansion_plans_revision_of_id',
                    PLANS, ['revision_of_id'])
    op.create_index('ix_quant2_coverage_expansion_plans_status',
                    PLANS, ['status'])
    op.create_index('ix_quant2_coverage_expansion_plans_payload_hash',
                    PLANS, ['payload_hash'])
    op.create_table(
        MEMBERS,
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_id', sa.String(36),
                  sa.ForeignKey(f'{PLANS}.id', ondelete='RESTRICT'),
                  nullable=False),
        sa.Column('subject_key', sa.String(240), nullable=False),
        sa.Column('fund_code', sa.String(12), nullable=False),
        sa.Column('category', sa.String(24), nullable=False),
        sa.Column('lifecycle_status', sa.String(24), nullable=False),
        sa.Column('verified_independent', sa.Boolean(),
                  nullable=False),
        sa.Column('fee_status', sa.String(16), nullable=False),
        sa.Column('legacy_nav_points', sa.Integer(), nullable=False),
        sa.Column('selection_rank', sa.Integer(), nullable=False),
        sa.Column('category_rank', sa.Integer(), nullable=False),
        sa.Column('batch_no', sa.Integer(), nullable=False),
        sa.Column('day_offset', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('member_hash', sa.String(64), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.UniqueConstraint('plan_id', 'subject_key',
                            name='uq_q2_cov_member_subject'),
        sa.UniqueConstraint('plan_id', 'selection_rank',
                            name='uq_q2_cov_member_rank'),
        sa.CheckConstraint(
            "category IN ('EQUITY','MIXED','BOND','INDEX','ETF',"
            "'ETF_LINK','QDII','MONEY_MARKET','FOF','COMMODITY',"
            "'OTHER')", name='ck_q2_cov_member_category'),
        sa.CheckConstraint(
            "lifecycle_status IN ('ACTIVE','LIQUIDATED','MERGED',"
            "'UNKNOWN')", name='ck_q2_cov_member_lifecycle'),
        sa.CheckConstraint(
            "fee_status IN ('COMPLETE','INCOMPLETE','UNKNOWN')",
            name='ck_q2_cov_member_fee'),
        sa.CheckConstraint("status = 'PLANNED_NOT_AUTHORIZED'",
                           name='ck_q2_cov_member_status'),
        sa.CheckConstraint('length(fund_code) = 6',
                           name='ck_q2_cov_member_code'),
        sa.CheckConstraint(
            'legacy_nav_points >= 0 AND selection_rank >= 0 '
            'AND category_rank >= 0 AND batch_no >= 0 '
            'AND day_offset >= 0', name='ck_q2_cov_member_counts'),
        sa.CheckConstraint('length(member_hash) = 64',
                           name='ck_q2_cov_member_hash_len'),
        sa.CheckConstraint(
            "NOT verified_independent "
            "OR subject_key LIKE 'subject:%'",
            name='ck_q2_cov_member_verified_evidence'),
    )
    op.create_index('ix_q2_cov_member_plan_cat', MEMBERS,
                    ['plan_id', 'category', 'category_rank'])
    op.create_index('ix_quant2_coverage_sample_members_plan_id',
                    MEMBERS, ['plan_id'])
    op.create_index('ix_quant2_coverage_sample_members_fund_code',
                    MEMBERS, ['fund_code'])
    op.create_index('ix_quant2_coverage_sample_members_category',
                    MEMBERS, ['category'])


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in (MEMBERS, PLANS):
        if table not in tables:
            raise RuntimeError(
                f'refusing downgrade: table missing {table}; '
                'half-upgraded state needs manual diagnosis, '
                'not a drop')
        count = bind.execute(
            sa.text(f'SELECT COUNT(*) FROM {table}')).scalar()
        if count:
            raise RuntimeError(
                f'refusing downgrade: {table} has {count} rows; '
                'governance evidence must not be silently dropped')
    for index in ('ix_q2_cov_member_plan_cat',
                  'ix_quant2_coverage_sample_members_plan_id',
                  'ix_quant2_coverage_sample_members_fund_code',
                  'ix_quant2_coverage_sample_members_category'):
        op.drop_index(index, table_name=MEMBERS)
    op.drop_table(MEMBERS)
    for index in ('ix_q2_cov_plan_status',
                  'ix_quant2_coverage_expansion_plans_plan_key',
                  'ix_quant2_coverage_expansion_plans_revision_of_id',
                  'ix_quant2_coverage_expansion_plans_status',
                  'ix_quant2_coverage_expansion_plans_payload_hash'):
        op.drop_index(index, table_name=PLANS)
    op.drop_table(PLANS)
