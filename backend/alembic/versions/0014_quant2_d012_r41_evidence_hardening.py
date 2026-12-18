"""D01.2-R4.1 calendar evidence integrity hardening (additive).

- quant2_calendar_snapshots.predecessor_key: linear version chain per
  (market, source), unique. Backfilled deterministically in
  observed/available/created/id order; first snapshot of each chain
  gets 'GENESIS|<market>|<source>'. Snapshot de-duplication is then
  only against the current chain head (A->B->A creates a new version).
- quant2_calendar_announcements evidence typing: evidence_type
  (STRUCTURED_TRANSCRIPTION / ORIGINAL_DOCUMENT),
  structured_payload_sha256 (backfilled from document_hash: that hash
  always was the structured-content hash, never an original-file
  hash), source_document_sha256 (NULL unless real original bytes were
  supplied; never inferred), announcement_number, reviewed_by/at,
  verification_method. Existing VERIFIED rows are labelled
  MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW (fail-closed semantics: no
  byte-level original-document claim is created retroactively).
- quant2_calendar_announcement_reviews: unique(announcement_pk) --
  exactly one terminal decision per announcement, database-enforced
  under concurrency. If duplicate historical decisions somehow exist
  the migration fails closed rather than deleting review history.

No history is deleted or overwritten. Downgrade drops only the R4.1
additions.

Revision ID: 0014_quant2_d012_r41
Revises: 0013_quant2_d012_r4
"""
from alembic import op
import sqlalchemy as sa

revision = '0014_quant2_d012_r41'
down_revision = '0013_quant2_d012_r4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('quant2_calendar_snapshots',
                  sa.Column('predecessor_key', sa.String(160), nullable=True))
    # Deterministic chain backfill (window functions: PG + SQLite >=3.25).
    op.execute("""
        UPDATE quant2_calendar_snapshots SET predecessor_key = (
            SELECT CASE WHEN prev_id IS NULL
                        THEN 'GENESIS|' || market || '|' || source
                        ELSE prev_id END
            FROM (
                SELECT id,
                       LAG(id) OVER (
                           PARTITION BY market, source
                           ORDER BY COALESCE(observed_at, available_at,
                                             fetched_at),
                                    created_at, id) AS prev_id
                FROM quant2_calendar_snapshots
            ) AS chain
            WHERE chain.id = quant2_calendar_snapshots.id
        )
    """)
    with op.batch_alter_table('quant2_calendar_snapshots') as batch:
        batch.create_unique_constraint('uq_q2_cal_snap_predecessor',
                                       ['predecessor_key'])

    op.add_column('quant2_calendar_announcements', sa.Column(
        'evidence_type', sa.String(32), nullable=False,
        server_default='STRUCTURED_TRANSCRIPTION'))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'structured_payload_sha256', sa.String(64), nullable=True))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'source_document_sha256', sa.String(64), nullable=True))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'announcement_number', sa.String(120), nullable=True))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'reviewed_by', sa.String(80), nullable=True))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('quant2_calendar_announcements', sa.Column(
        'verification_method', sa.String(64), nullable=True))
    op.execute(
        "UPDATE quant2_calendar_announcements SET "
        "structured_payload_sha256 = document_hash, "
        "announcement_number = announcement_id, "
        "reviewed_by = verified_by, reviewed_at = verified_at, "
        "verification_method = CASE WHEN verification_status = 'PENDING' "
        "THEN NULL ELSE 'MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW' END")
    with op.batch_alter_table('quant2_calendar_announcements') as batch:
        batch.create_check_constraint(
            'ck_q2_cal_ann_evidence_type',
            "evidence_type IN ('STRUCTURED_TRANSCRIPTION',"
            "'ORIGINAL_DOCUMENT')")
        batch.create_check_constraint(
            'ck_q2_cal_ann_original_hash',
            "(evidence_type = 'ORIGINAL_DOCUMENT') = "
            "(source_document_sha256 IS NOT NULL)")

    with op.batch_alter_table(
            'quant2_calendar_announcement_reviews') as batch:
        batch.create_unique_constraint('uq_q2_cal_review_one_decision',
                                       ['announcement_pk'])


def downgrade() -> None:
    with op.batch_alter_table(
            'quant2_calendar_announcement_reviews') as batch:
        batch.drop_constraint('uq_q2_cal_review_one_decision',
                              type_='unique')
    with op.batch_alter_table('quant2_calendar_announcements') as batch:
        batch.drop_constraint('ck_q2_cal_ann_original_hash', type_='check')
        batch.drop_constraint('ck_q2_cal_ann_evidence_type', type_='check')
    for col in ('verification_method', 'reviewed_at', 'reviewed_by',
                'announcement_number', 'source_document_sha256',
                'structured_payload_sha256', 'evidence_type'):
        op.drop_column('quant2_calendar_announcements', col)
    with op.batch_alter_table('quant2_calendar_snapshots') as batch:
        batch.drop_constraint('uq_q2_cal_snap_predecessor', type_='unique')
    op.drop_column('quant2_calendar_snapshots', 'predecessor_key')
