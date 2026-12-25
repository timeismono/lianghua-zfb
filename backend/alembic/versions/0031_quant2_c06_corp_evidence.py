"""C06 corporate-action official-original evidence bindings.

Append-only binding of B04 event versions to announcement evidence
(announcement number / institution / exact-domain URL / server
SHA256 / publication + trusted first-observation times / four-way
evidence type / PENDING-VERIFIED-REJECTED review with submitter
separation). available_at NULL until VERIFIED; admissible and
formal eligibility CHECK-locked false (no D01-style admission at
this layer, transcription/third-party never official). No data is
seeded; the three B04 samples stay PENDING until real originals
are obtained. Downgrade refuses while rows exist.

Revision ID: 0031_quant2_c06_corp_ev
Revises: 0030_quant2_c07_c08
"""
from alembic import op
import sqlalchemy as sa

revision = '0031_quant2_c06_corp_ev'
down_revision = '0030_quant2_c07_c08'
branch_labels = None
depends_on = None

TABLE = 'quant2_corp_action_evidence_bindings'


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('binding_key', sa.String(64), nullable=False),
        sa.Column('version_seq', sa.Integer(), nullable=False),
        sa.Column('revision_of_id', sa.String(36),
                  sa.ForeignKey(f'{TABLE}.id', ondelete='RESTRICT'),
                  nullable=True),
        sa.Column('corp_action_version_id', sa.String(36),
                  sa.ForeignKey('quant2_corporate_action_versions.id',
                                ondelete='RESTRICT'), nullable=False),
        sa.Column('security_id', sa.String(48), nullable=False),
        sa.Column('market', sa.String(16), nullable=False),
        sa.Column('code', sa.String(12), nullable=False),
        sa.Column('event_source_record_id', sa.String(240),
                  nullable=False),
        sa.Column('event_raw_payload_hash', sa.String(64),
                  nullable=False),
        sa.Column('evidence_type', sa.String(32), nullable=False),
        sa.Column('institution_code', sa.String(20), nullable=False),
        sa.Column('institution_name', sa.String(120), nullable=False),
        sa.Column('announcement_no', sa.String(120), nullable=True),
        sa.Column('source_url', sa.String(1000), nullable=False),
        sa.Column('source_host', sa.String(255), nullable=False),
        sa.Column('original_sha256', sa.String(64), nullable=False),
        sa.Column('original_byte_length', sa.Integer(), nullable=True),
        sa.Column('bytes_present', sa.Boolean(), nullable=False),
        sa.Column('official_source_bound', sa.Boolean(), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column('published_evidence', sa.String(500), nullable=True),
        sa.Column('claimed_first_observed_at',
                  sa.DateTime(timezone=True), nullable=True),
        sa.Column('first_observed_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column('submitted_by', sa.String(120), nullable=False),
        sa.Column('review_status', sa.String(16), nullable=False),
        sa.Column('reviewed_by', sa.String(120), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column('review_note', sa.String(500), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column('admissible', sa.Boolean(), nullable=False),
        sa.Column('formal_research_eligible', sa.Boolean(),
                  nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.UniqueConstraint('binding_key', 'version_seq',
                            name='uq_q2_ca_ev_binding_seq'),
        sa.CheckConstraint("security_id = market || ':' || code",
                           name='ck_q2_ca_ev_identity'),
        sa.CheckConstraint(
            "market IN ('CN_SH','CN_SZ','CN_BJ')",
            name='ck_q2_ca_ev_market'),
        sa.CheckConstraint(
            "evidence_type IN ('ORIGINAL_DOCUMENT',"
            "'STRUCTURED_TRANSCRIPTION','DYNAMIC_PAGE_SNAPSHOT',"
            "'THIRD_PARTY_REFERENCE')", name='ck_q2_ca_ev_type'),
        sa.CheckConstraint(
            "review_status IN ('PENDING','VERIFIED','REJECTED')",
            name='ck_q2_ca_ev_review_status'),
        sa.CheckConstraint(
            'length(original_sha256) = 64 AND '
            'length(payload_hash) = 64 AND length(binding_key) = 64',
            name='ck_q2_ca_ev_hash_len'),
        sa.CheckConstraint(
            'NOT admissible AND NOT formal_research_eligible',
            name='ck_q2_ca_ev_never_admissible'),
        sa.CheckConstraint(
            "NOT official_source_bound OR evidence_type IN "
            "('ORIGINAL_DOCUMENT','DYNAMIC_PAGE_SNAPSHOT')",
            name='ck_q2_ca_ev_official_type'),
        sa.CheckConstraint(
            "evidence_type <> 'ORIGINAL_DOCUMENT' OR "
            '(announcement_no IS NOT NULL AND '
            'length(trim(announcement_no)) > 0)',
            name='ck_q2_ca_ev_original_notice'),
        sa.CheckConstraint(
            "evidence_type <> 'DYNAMIC_PAGE_SNAPSHOT' OR "
            'published_at IS NULL',
            name='ck_q2_ca_ev_dynamic_no_published'),
        sa.CheckConstraint(
            'published_at IS NULL OR (published_evidence IS NOT NULL '
            'AND length(trim(published_evidence)) > 0)',
            name='ck_q2_ca_ev_published_evidence'),
        sa.CheckConstraint(
            "(review_status = 'PENDING' AND reviewed_by IS NULL AND "
            'reviewed_at IS NULL AND available_at IS NULL) OR '
            "(review_status = 'REJECTED' AND reviewed_by IS NOT NULL "
            'AND reviewed_at IS NOT NULL AND available_at IS NULL) OR '
            "(review_status = 'VERIFIED' AND reviewed_by IS NOT NULL "
            'AND reviewed_at IS NOT NULL AND available_at IS NOT NULL '
            'AND available_at >= first_observed_at AND '
            'available_at >= reviewed_at)',
            name='ck_q2_ca_ev_review_available'),
        sa.CheckConstraint(
            'reviewed_by IS NULL OR reviewed_by <> submitted_by',
            name='ck_q2_ca_ev_reviewer_separation'),
        sa.CheckConstraint(
            'published_at IS NULL OR '
            'published_at <= first_observed_at',
            name='ck_q2_ca_ev_published_le_observed'),
        sa.CheckConstraint(
            'claimed_first_observed_at IS NULL OR '
            'claimed_first_observed_at <= first_observed_at',
            name='ck_q2_ca_ev_claimed_le_observed'),
        sa.CheckConstraint(
            'original_byte_length IS NULL OR original_byte_length > 0',
            name='ck_q2_ca_ev_byte_length'),
        sa.CheckConstraint('version_seq >= 1',
                           name='ck_q2_ca_ev_version_seq'),
    )
    op.create_index('ix_q2_ca_ev_pit', TABLE,
                    ['security_id', 'review_status', 'available_at'])
    op.create_index('ix_quant2_corp_action_evidence_bindings_binding_key',
                    TABLE, ['binding_key'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_revision_of_id',
        TABLE, ['revision_of_id'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_corp_action_version_id',
        TABLE, ['corp_action_version_id'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_security_id',
        TABLE, ['security_id'])
    op.create_index('ix_quant2_corp_action_evidence_bindings_market',
                    TABLE, ['market'])
    op.create_index('ix_quant2_corp_action_evidence_bindings_code',
                    TABLE, ['code'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_original_sha256',
        TABLE, ['original_sha256'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_review_status',
        TABLE, ['review_status'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_available_at',
        TABLE, ['available_at'])
    op.create_index(
        'ix_quant2_corp_action_evidence_bindings_payload_hash',
        TABLE, ['payload_hash'])


def downgrade() -> None:
    bind = op.get_bind()
    if TABLE not in set(sa.inspect(bind).get_table_names()):
        raise RuntimeError(
            f'refusing downgrade: table missing {TABLE}; '
            'half-upgraded state needs manual diagnosis, not a drop')
    count = bind.execute(
        sa.text(f'SELECT COUNT(*) FROM {TABLE}')).scalar()
    if count:
        raise RuntimeError(
            f'refusing downgrade: {TABLE} has {count} rows; '
            'governance evidence must not be silently dropped')
    for index in (
            'ix_q2_ca_ev_pit',
            'ix_quant2_corp_action_evidence_bindings_binding_key',
            'ix_quant2_corp_action_evidence_bindings_revision_of_id',
            'ix_quant2_corp_action_evidence_bindings_'
            'corp_action_version_id',
            'ix_quant2_corp_action_evidence_bindings_security_id',
            'ix_quant2_corp_action_evidence_bindings_market',
            'ix_quant2_corp_action_evidence_bindings_code',
            'ix_quant2_corp_action_evidence_bindings_original_sha256',
            'ix_quant2_corp_action_evidence_bindings_review_status',
            'ix_quant2_corp_action_evidence_bindings_available_at',
            'ix_quant2_corp_action_evidence_bindings_payload_hash'):
        op.drop_index(index, table_name=TABLE)
    op.drop_table(TABLE)
