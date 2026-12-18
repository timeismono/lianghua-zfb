"""D01.2-R4.1.1 authority version identity (additive constraint change).

Necessity: a same-payload authority upgrade (ordinary -> OFFICIAL_
VERIFIED, same version label/available_at/row hash) collided with
uq_q2_trading_calendar_version, which did not include authority or
verification. Authority/verification are part of a calendar row
version's identity, so the unique constraint is widened to include
them. No data is deleted or rewritten; existing rows already satisfy
the wider constraint. Downgrade restores the narrower constraint and
fails closed if authority-variant rows exist (history is never
deleted to make a downgrade pass).

Revision ID: 0015_quant2_d012_r411
Revises: 0014_quant2_d012_r41
"""
from alembic import op

revision = '0015_quant2_d012_r411'
down_revision = '0014_quant2_d012_r41'
branch_labels = None
depends_on = None

_OLD = ['source', 'market', 'source_record_id', 'version',
        'available_at', 'raw_payload_hash']
_NEW = _OLD + ['authority_level', 'verification_status']


def upgrade() -> None:
    with op.batch_alter_table('quant2_trading_calendar') as batch:
        batch.drop_constraint('uq_q2_trading_calendar_version',
                              type_='unique')
        batch.create_unique_constraint('uq_q2_trading_calendar_version',
                                       _NEW)


def downgrade() -> None:
    with op.batch_alter_table('quant2_trading_calendar') as batch:
        batch.drop_constraint('uq_q2_trading_calendar_version',
                              type_='unique')
        batch.create_unique_constraint('uq_q2_trading_calendar_version',
                                       _OLD)
