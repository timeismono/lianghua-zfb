"""D02-B02-R1 ETF NAV identity links (additive).

Versioned, evidenced ETF security_id -> fund NAV identity links so a bare
ETF code never determines NAV identity and NAV currency is independently
evidenced. Downgrade is blocked while link evidence rows exist (restore
the pre-migration backup for formal rollback; never delete history).

Revision ID: 0021_quant2_d02b02_r1
Revises: 0020_quant2_d02b02_etf
"""
from alembic import op
import sqlalchemy as sa


revision = '0021_quant2_d02b02_r1'
down_revision = '0020_quant2_d02b02_etf'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'quant2_etf_nav_identity_links',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('etf_security_id', sa.String(length=48), nullable=False),
        sa.Column('market', sa.String(length=16), nullable=False),
        sa.Column('etf_code', sa.String(length=12), nullable=False),
        sa.Column('fund_code', sa.String(length=12), nullable=True),
        sa.Column('relation_type', sa.String(length=24), nullable=False),
        sa.Column('nav_currency', sa.String(length=3), nullable=True),
        sa.Column('nav_currency_source', sa.String(length=80), nullable=True),
        sa.Column('evidence_source', sa.String(length=60), nullable=False),
        sa.Column('evidence_detail', sa.String(length=300), nullable=True),
        sa.Column('evidence_on', sa.Date(), nullable=True),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('source', sa.String(length=60), nullable=False),
        sa.Column('source_record_id', sa.String(length=200), nullable=False),
        sa.Column('version', sa.String(length=80), nullable=False),
        sa.Column('raw_payload_hash', sa.String(length=64), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(length=40), nullable=False),
        sa.Column('basis_level', sa.String(length=1), nullable=False),
        sa.Column('quality_status', sa.String(length=24), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "relation_type IN ('SAME_LISTED_FUND','UNKNOWN')",
            name='ck_q2_etf_navlink_relation'),
        sa.CheckConstraint(
            "(fund_code IS NULL) = (relation_type = 'UNKNOWN')",
            name='ck_q2_etf_navlink_unknown_fund'),
        sa.CheckConstraint('valid_to IS NULL OR valid_to > valid_from',
                           name='ck_q2_etf_navlink_interval'),
        sa.CheckConstraint(
            'evidence_on IS NULL OR valid_from >= evidence_on',
            name='ck_q2_etf_navlink_valid_from_evidence'),
        sa.CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                           name='ck_q2_etf_navlink_avail_d'),
        sa.CheckConstraint(
            "etf_security_id = market || ':' || etf_code",
            name='ck_q2_etf_navlink_identity'),
        sa.CheckConstraint(
            "market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
            name='ck_q2_etf_navlink_market'),
        sa.CheckConstraint(
            'nav_currency IS NULL OR length(nav_currency) = 3',
            name='ck_q2_etf_navlink_currency'),
        sa.CheckConstraint(
            'nav_currency IS NULL OR nav_currency_source IS NOT NULL',
            name='ck_q2_etf_navlink_currency_source'),
        sa.ForeignKeyConstraint(['fund_code'], ['quant2_funds.code'],
                                ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_quant2_etf_nav_identity_links_etf_security_id'),
                    'quant2_etf_nav_identity_links', ['etf_security_id'])
    op.create_index(op.f('ix_quant2_etf_nav_identity_links_market'),
                    'quant2_etf_nav_identity_links', ['market'])
    op.create_index(op.f('ix_quant2_etf_nav_identity_links_etf_code'),
                    'quant2_etf_nav_identity_links', ['etf_code'])
    op.create_index(op.f('ix_quant2_etf_nav_identity_links_fund_code'),
                    'quant2_etf_nav_identity_links', ['fund_code'])
    op.create_index(op.f('ix_quant2_etf_nav_identity_links_source'),
                    'quant2_etf_nav_identity_links', ['source'])
    op.create_index(
        op.f('ix_quant2_etf_nav_identity_links_source_record_id'),
        'quant2_etf_nav_identity_links', ['source_record_id'])
    op.create_index(
        op.f('ix_quant2_etf_nav_identity_links_raw_payload_hash'),
        'quant2_etf_nav_identity_links', ['raw_payload_hash'])
    op.create_index('ix_q2_etf_navlink_pit',
                    'quant2_etf_nav_identity_links',
                    ['etf_security_id', 'valid_from', 'available_at'])
    op.create_index('ix_q2_etf_navlink_identity',
                    'quant2_etf_nav_identity_links',
                    ['source', 'source_record_id', 'version'])


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(sa.text(
        "SELECT count(*) FROM quant2_etf_nav_identity_links")).scalar()
    if count:
        raise RuntimeError(
            "0021 downgrade blocked: ETF NAV identity evidence rows exist "
            f"({count}); deleting them would destroy identity/PIT "
            "history. Restore the pre-migration backup for formal rollback.")
    op.drop_index('ix_q2_etf_navlink_identity',
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index('ix_q2_etf_navlink_pit',
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index(
        op.f('ix_quant2_etf_nav_identity_links_raw_payload_hash'),
        table_name='quant2_etf_nav_identity_links')
    op.drop_index(
        op.f('ix_quant2_etf_nav_identity_links_source_record_id'),
        table_name='quant2_etf_nav_identity_links')
    op.drop_index(op.f('ix_quant2_etf_nav_identity_links_source'),
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index(op.f('ix_quant2_etf_nav_identity_links_fund_code'),
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index(op.f('ix_quant2_etf_nav_identity_links_etf_code'),
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index(op.f('ix_quant2_etf_nav_identity_links_market'),
                  table_name='quant2_etf_nav_identity_links')
    op.drop_index(op.f('ix_quant2_etf_nav_identity_links_etf_security_id'),
                  table_name='quant2_etf_nav_identity_links')
    op.drop_table('quant2_etf_nav_identity_links')
