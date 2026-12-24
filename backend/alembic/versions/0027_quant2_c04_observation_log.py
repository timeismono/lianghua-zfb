"""C04 historical PIT first-observation registry (additive).

Append-only observation log: every collection of a key domain
(fund NAV, calendar, fund policy, ...) registers the server-clock
first_observed_at, source, content hash and diff vs previous
version. Claimed published/available times are stored separately
and never backfill first_observed_at; current collection never
masquerades as historically known. Upgrade only creates the
table; downgrade blocked while rows exist.

Revision ID: 0027_quant2_c04_observation_log
Revises: 0026_quant2_c02_r5_fund_policy
"""
from alembic import op
import sqlalchemy as sa

revision = '0027_quant2_c04_observation_log'
down_revision = '0026_quant2_c02_r5_fund_policy'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('quant2_observation_log',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('domain', sa.String(length=40), nullable=False),
    sa.Column('entity_key', sa.String(length=120), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('source', sa.String(length=80), nullable=False),
    sa.Column('first_observed_at', sa.DateTime(timezone=True),
              nullable=False),
    sa.Column('claimed_published_at', sa.DateTime(timezone=True),
              nullable=True),
    sa.Column('claimed_available_at', sa.DateTime(timezone=True),
              nullable=True),
    sa.Column('prev_observation_id', sa.String(length=36),
              nullable=True),
    sa.Column('change_kind', sa.String(length=16), nullable=False),
    sa.Column('diff_summary', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['prev_observation_id'],
                            ['quant2_observation_log.id'],
                            ondelete='RESTRICT'),
    sa.UniqueConstraint('domain', 'entity_key', 'content_hash',
                        name='uq_q2_obs_domain_entity_hash'),
    sa.CheckConstraint(
        "domain IN ('fund_nav','calendar','fund_policy',"
        "'fund_profile','holdings','news','index','etf','stock',"
        "'corporate_action','other')",
        name='ck_q2_obs_domain'),
    sa.CheckConstraint('length(content_hash) = 64',
                       name='ck_q2_obs_hash'),
    sa.CheckConstraint('length(trim(entity_key)) > 0',
                       name='ck_q2_obs_entity'),
    sa.CheckConstraint('length(trim(source)) > 0',
                       name='ck_q2_obs_source'),
    sa.CheckConstraint(
        "change_kind IN ('NEW','CHANGED')",
        name='ck_q2_obs_change_kind'),
    sa.CheckConstraint(
        'claimed_available_at IS NULL OR '
        'claimed_available_at <= first_observed_at',
        name='ck_q2_obs_claimed_not_future'),
    )
    op.create_index('ix_q2_obs_pit', 'quant2_observation_log',
                    ['domain', 'entity_key', 'first_observed_at'],
                    unique=False)
    op.create_index('ix_quant2_observation_log_prev',
                    'quant2_observation_log', ['prev_observation_id'],
                    unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(sa.text(
        "SELECT count(*) FROM quant2_observation_log")).scalar()
    if count:
        raise RuntimeError(
            'refusing downgrade: quant2_observation_log not empty')
    op.drop_index('ix_quant2_observation_log_prev',
                  table_name='quant2_observation_log')
    op.drop_index('ix_q2_obs_pit',
                  table_name='quant2_observation_log')
    op.drop_table('quant2_observation_log')
