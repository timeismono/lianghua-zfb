"""quant2 s02.3-e news reliability & T+1 time engine (additive)

- quant2_news_fetch_runs: retry_count / failure_reason (E01 evidence)
- quant2_news_items: available_at_basis / ingestion_mode (E02)
- quant2_news_events: direction / intensity (E03)
- quant2_news_fund_impacts: research impact propagation (E04)

Legacy backfill is conservative and reversible in spirit (no rows
deleted, no fabricated times):
- news items: available_at_basis/ingestion_mode derived from the
  verifiable published_at/fetched_at pair; available_at itself is set
  to fetched_at only where it was NULL (first system observation -
  the same conservative rule new ingest uses). Published time is never
  claimed as availability; backfill is labelled BACKFILL_FIRST_OBSERVED.
- entity links with basis UNKNOWN (mentions): available_at =
  item.fetched_at with the item's basis. Links with
  UNKNOWN_DISCLOSED_ON keep available_at NULL (disclosed_on still
  unknown; never repaired by fetched_at/report-period end).

Revision ID: 0011_quant2_s023e
Revises: 0010_quant2_s023d
"""
from datetime import timedelta

from alembic import op
import sqlalchemy as sa

revision = '0011_quant2_s023e'
down_revision = '0010_quant2_s023d'
branch_labels = None
depends_on = None

REALTIME_MAX_LAG_HOURS = 72.0


def _classify(published_at, fetched_at):
    if published_at is None:
        return "FIRST_OBSERVED_PUBLISHED_UNKNOWN", "published_unknown"
    lag_h = (fetched_at - published_at).total_seconds() / 3600.0
    if lag_h <= REALTIME_MAX_LAG_HOURS:
        return "FIRST_OBSERVED", "realtime"
    return "BACKFILL_FIRST_OBSERVED", "backfill"


def upgrade() -> None:
    op.add_column('quant2_news_fetch_runs',
                  sa.Column('retry_count', sa.Integer(), nullable=False,
                            server_default='0'))
    op.add_column('quant2_news_fetch_runs',
                  sa.Column('failure_reason', sa.Text(), nullable=True))
    op.add_column('quant2_news_items',
                  sa.Column('available_at_basis', sa.String(40),
                            nullable=False, server_default='UNKNOWN'))
    op.add_column('quant2_news_items',
                  sa.Column('ingestion_mode', sa.String(24),
                            nullable=False, server_default='unknown'))
    op.add_column('quant2_news_events',
                  sa.Column('direction', sa.String(16), nullable=False,
                            server_default='neutral'))
    op.add_column('quant2_news_events',
                  sa.Column('intensity', sa.Numeric(6, 4), nullable=False,
                            server_default='0'))
    op.create_table(
        'quant2_news_fund_impacts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('news_id', sa.String(36),
                  sa.ForeignKey('quant2_news_items.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('fund_code', sa.String(12), nullable=False, index=True),
        sa.Column('security_id', sa.String(48), nullable=True, index=True),
        sa.Column('industry', sa.String(80), nullable=True),
        sa.Column('direction', sa.String(16), nullable=False,
                  server_default='neutral'),
        sa.Column('impact_score', sa.Numeric(12, 8), nullable=False,
                  server_default='0'),
        sa.Column('confidence', sa.Numeric(6, 4), nullable=False,
                  server_default='0'),
        sa.Column('signal_eligible', sa.Boolean(), nullable=False,
                  server_default=sa.false()),
        sa.Column('components', sa.JSON(), nullable=False),
        sa.Column('signal_created_at', sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('available_at_basis', sa.String(40), nullable=False,
                  server_default='UNKNOWN'),
        sa.Column('execution_date', sa.Date(), nullable=True),
        sa.Column('confirm_date', sa.Date(), nullable=True),
        sa.Column('calendar_basis', sa.String(60), nullable=False,
                  server_default='weekday_only_holidays_not_configured'),
        sa.Column('model_name', sa.String(60), nullable=False,
                  server_default='rule_baseline'),
        sa.Column('model_version', sa.String(40), nullable=False,
                  server_default='impact-v1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('news_id', 'fund_code', 'security_id',
                            'model_version', name='uq_q2_news_fund_impact'),
    )

    # Conservative legacy time backfill (see docstring).
    conn = op.get_bind()
    items = conn.execute(sa.text(
        "SELECT id, published_at, fetched_at, available_at "
        "FROM quant2_news_items")).fetchall()
    item_basis = {}
    for item_id, published_at, fetched_at, available_at in items:
        if fetched_at is None:
            continue
        # SQLite returns strings; PG returns datetimes.
        def _dt(v):
            if v is None or not isinstance(v, str):
                return v
            from datetime import datetime, timezone
            d = datetime.fromisoformat(v.replace('Z', '+00:00'))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        published_at, fetched_at = _dt(published_at), _dt(fetched_at)
        basis, mode = _classify(published_at, fetched_at)
        item_basis[item_id] = (basis, fetched_at)
        conn.execute(sa.text(
            "UPDATE quant2_news_items SET available_at_basis=:b, "
            "ingestion_mode=:m, "
            "available_at=COALESCE(available_at, :f) WHERE id=:i"),
            {"b": basis, "m": mode, "f": fetched_at, "i": item_id})
    links = conn.execute(sa.text(
        "SELECT id, news_id FROM quant2_news_entity_links "
        "WHERE available_at IS NULL AND available_at_basis='UNKNOWN'"
    )).fetchall()
    for link_id, news_id in links:
        if news_id in item_basis:
            basis, fetched_at = item_basis[news_id]
            conn.execute(sa.text(
                "UPDATE quant2_news_entity_links SET available_at=:f, "
                "available_at_basis=:b WHERE id=:i"),
                {"f": fetched_at, "b": basis, "i": link_id})
    # UNKNOWN_DISCLOSED_ON links intentionally untouched (NULL stays).


def downgrade() -> None:
    # Additive columns/table only; legacy available_at values written by
    # the backfill are conservative observation times and are left in
    # place (removing them would destroy evidence, not restore truth).
    op.drop_table('quant2_news_fund_impacts')
    op.drop_column('quant2_news_events', 'intensity')
    op.drop_column('quant2_news_events', 'direction')
    op.drop_column('quant2_news_items', 'ingestion_mode')
    op.drop_column('quant2_news_items', 'available_at_basis')
    op.drop_column('quant2_news_fetch_runs', 'failure_reason')
    op.drop_column('quant2_news_fetch_runs', 'retry_count')
