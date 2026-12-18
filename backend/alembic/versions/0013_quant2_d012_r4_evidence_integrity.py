"""D01.2-R4 evidence integrity & PIT safety (additive, fail-closed).

- authority_level / verification_status on calendar snapshots + rows.
  Existing rows backfill fail-closed: third-party ->
  THIRD_PARTY_UNVERIFIED, official-named -> UNKNOWN/PENDING (a name or
  URL alone is not reviewed evidence; re-verification goes through the
  announcement review flow). No history is deleted or overwritten.
- observation timing chain columns on snapshots, observed_at on rows.
- quant2_calendar_announcements + append-only reviews table.

Revision ID: 0013_quant2_d012_r4
Revises: 0012_quant2_d01_calendar
"""
from alembic import op
import sqlalchemy as sa

revision = '0013_quant2_d012_r4'
down_revision = '0012_quant2_d01_calendar'
branch_labels = None
depends_on = None

AUTH = ("authority_level IN ('OFFICIAL_VERIFIED','THIRD_PARTY_VERIFIED',"
        "'THIRD_PARTY_UNVERIFIED','UNKNOWN')")
VER = "verification_status IN ('PENDING','VERIFIED','REJECTED')"


def upgrade() -> None:
    for table, prefix in (('quant2_calendar_snapshots', 'snap'),
                          ('quant2_trading_calendar', 'cal')):
        op.add_column(table, sa.Column(
            'authority_level', sa.String(32), nullable=False,
            server_default='UNKNOWN'))
        op.add_column(table, sa.Column(
            'verification_status', sa.String(16), nullable=False,
            server_default='PENDING'))
        op.add_column(table, sa.Column(
            'observed_at', sa.DateTime(timezone=True), nullable=True))
        # Fail-closed backfill from the pre-R4 tier label only.
        op.execute(
            f"UPDATE {table} SET authority_level = "
            "'THIRD_PARTY_UNVERIFIED' WHERE source_tier = 'THIRD_PARTY'")
        with op.batch_alter_table(table) as batch:
            batch.create_check_constraint(f'ck_q2_{prefix}_authority', AUTH)
            batch.create_check_constraint(f'ck_q2_{prefix}_verification', VER)
    op.create_index('ix_quant2_trading_calendar_authority_level',
                    'quant2_trading_calendar', ['authority_level'])
    for col in ('announcement_id',):
        op.add_column('quant2_calendar_snapshots',
                      sa.Column(col, sa.String(36), nullable=True))
    op.create_index('ix_quant2_calendar_snapshots_announcement_id',
                    'quant2_calendar_snapshots', ['announcement_id'])
    for col in ('request_started_at', 'response_received_at',
                'validated_at', 'persisted_at'):
        op.add_column('quant2_calendar_snapshots',
                      sa.Column(col, sa.DateTime(timezone=True),
                                nullable=True))
    op.create_table(
        'quant2_calendar_announcements',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('market', sa.String(16), nullable=False),
        sa.Column('exchange', sa.String(16), nullable=False),
        sa.Column('announcement_id', sa.String(120), nullable=False),
        sa.Column('source_url', sa.String(500), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('document_content', sa.Text(), nullable=False),
        sa.Column('document_hash', sa.String(64), nullable=False),
        sa.Column('verification_status', sa.String(16), nullable=False,
                  server_default='PENDING'),
        sa.Column('verified_by', sa.String(80), nullable=True),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('submitted_by', sa.String(80), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('market', 'announcement_id',
                            name='uq_q2_cal_announcement'),
        sa.CheckConstraint(
            "market IN ('SSE','SZSE','BSE','HKEX')",
            name='ck_q2_cal_ann_market'),
        sa.CheckConstraint(VER, name='ck_q2_cal_ann_verification'),
    )
    op.create_index('ix_quant2_calendar_announcements_market',
                    'quant2_calendar_announcements', ['market'])
    op.create_index('ix_quant2_calendar_announcements_announcement_id',
                    'quant2_calendar_announcements', ['announcement_id'])
    op.create_index('ix_quant2_calendar_announcements_document_hash',
                    'quant2_calendar_announcements', ['document_hash'])
    op.create_index('ix_quant2_calendar_announcements_verification_status',
                    'quant2_calendar_announcements', ['verification_status'])
    op.create_table(
        'quant2_calendar_announcement_reviews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('announcement_pk', sa.String(36),
                  sa.ForeignKey('quant2_calendar_announcements.id',
                                ondelete='RESTRICT'), nullable=False),
        sa.Column('decision', sa.String(16), nullable=False),
        sa.Column('reviewer', sa.String(80), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('note', sa.String(500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('VERIFIED','REJECTED')",
                           name='ck_q2_cal_review_decision'),
    )
    op.create_index('ix_quant2_calendar_announcement_reviews_announcement_pk',
                    'quant2_calendar_announcement_reviews',
                    ['announcement_pk'])


def downgrade() -> None:
    op.drop_table('quant2_calendar_announcement_reviews')
    op.drop_table('quant2_calendar_announcements')
    for col in ('persisted_at', 'validated_at', 'response_received_at',
                'request_started_at'):
        op.drop_column('quant2_calendar_snapshots', col)
    op.drop_index('ix_quant2_calendar_snapshots_announcement_id',
                  table_name='quant2_calendar_snapshots')
    op.drop_column('quant2_calendar_snapshots', 'announcement_id')
    op.drop_index('ix_quant2_trading_calendar_authority_level',
                  table_name='quant2_trading_calendar')
    for table, prefix in (('quant2_trading_calendar', 'cal'),
                          ('quant2_calendar_snapshots', 'snap')):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f'ck_q2_{prefix}_verification',
                                  type_='check')
            batch.drop_constraint(f'ck_q2_{prefix}_authority',
                                  type_='check')
        op.drop_column(table, 'observed_at')
        op.drop_column(table, 'verification_status')
        op.drop_column(table, 'authority_level')
