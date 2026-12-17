"""quant2 s02.3-d security identity on fund holdings (additive)

Adds raw_security_code / market / exchange / security_id to
quant2_fund_holdings and widens the unique constraint with the market
dimension so same-code securities in different markets never collide.

Historical backfill is deliberately conservative (no data deleted, no
bulk reinterpretation):
- 5-digit stored code            -> HK (post-S02.3-C storage form)
- 6-digit not starting with '0'  -> mainland market by exchange prefix
  (cannot be a zfill(6)-polluted HK code, which always starts with 0)
- 6-digit starting with '0'      -> UNKNOWN (Shenzhen vs polluted HK
  '000175' is indistinguishable; repaired in place on re-sync when the
  fresh upstream raw code + name prove the identity)
- alphabetic ticker              -> US
raw_security_code stays NULL for legacy rows (original upstream value
was not recorded; not fabricated).

Revision ID: 0010_quant2_s023d
Revises: 0009_quant2_s023
"""
import re

from alembic import op
import sqlalchemy as sa

revision = '0010_quant2_s023d'
down_revision = '0009_quant2_s023'
branch_labels = None
depends_on = None

_EXCHANGES = {"CN_SH": "SSE", "CN_SZ": "SZSE", "CN_BJ": "BSE",
              "HK": "HKEX", "US": "UNKNOWN", "UNKNOWN": "UNKNOWN"}


def _classify_legacy(code):
    """Mirror of security_identity.classify_legacy_stored_code, kept
    self-contained so the migration never depends on app code."""
    if not code:
        return "UNKNOWN", None
    s = str(code).strip().upper()
    if re.fullmatch(r"\d{5}", s):
        return "HK", s
    if re.fullmatch(r"\d{6}", s):
        if s[0] == "0":
            return "UNKNOWN", s
        if s.startswith("920") or s[:2] in ("43", "83", "87", "88") or s[0] in "48":
            return "CN_BJ", s
        if s[0] in "695":
            return "CN_SH", s
        if s[0] in "231":
            return "CN_SZ", s
        return "UNKNOWN", s
    if re.fullmatch(r"[A-Z]{1,6}(?:[./-][A-Z]{1,2})?", s):
        return "US", s.replace("/", ".").replace("-", ".")
    return "UNKNOWN", s


def upgrade() -> None:
    op.add_column('quant2_fund_holdings',
                  sa.Column('raw_security_code', sa.String(length=32), nullable=True))
    op.add_column('quant2_fund_holdings',
                  sa.Column('market', sa.String(length=16), nullable=False,
                            server_default='UNKNOWN'))
    op.add_column('quant2_fund_holdings',
                  sa.Column('exchange', sa.String(length=16), nullable=False,
                            server_default='UNKNOWN'))
    op.add_column('quant2_fund_holdings',
                  sa.Column('security_id', sa.String(length=48), nullable=True))
    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT id, security_code FROM quant2_fund_holdings")).fetchall()
    for row_id, code in rows:
        market, canon = _classify_legacy(code)
        conn.execute(sa.text(
            "UPDATE quant2_fund_holdings SET market=:m, exchange=:e, "
            "security_id=:sid WHERE id=:id"),
            {"m": market, "e": _EXCHANGES[market],
             "sid": f"{market}:{canon}" if canon else None, "id": row_id})
    op.create_index('ix_quant2_fund_holdings_market',
                    'quant2_fund_holdings', ['market'])
    op.create_index('ix_quant2_fund_holdings_security_id',
                    'quant2_fund_holdings', ['security_id'])
    with op.batch_alter_table('quant2_fund_holdings') as batch:
        batch.drop_constraint('uq_q2_holding', type_='unique')
        batch.create_unique_constraint(
            'uq_q2_holding',
            ['fund_code', 'report_period', 'asset_type', 'market',
             'security_code', 'source'])


def downgrade() -> None:
    # NOTE: if cross-market rows with the same security_code now exist
    # (the collision this migration exists to allow), recreating the old
    # constraint will fail; resolve those rows first. No data is deleted
    # by this downgrade itself.
    with op.batch_alter_table('quant2_fund_holdings') as batch:
        batch.drop_constraint('uq_q2_holding', type_='unique')
        batch.create_unique_constraint(
            'uq_q2_holding',
            ['fund_code', 'report_period', 'asset_type', 'security_code',
             'source'])
    op.drop_index('ix_quant2_fund_holdings_security_id',
                  table_name='quant2_fund_holdings')
    op.drop_index('ix_quant2_fund_holdings_market',
                  table_name='quant2_fund_holdings')
    op.drop_column('quant2_fund_holdings', 'security_id')
    op.drop_column('quant2_fund_holdings', 'exchange')
    op.drop_column('quant2_fund_holdings', 'market')
    op.drop_column('quant2_fund_holdings', 'raw_security_code')
