"""D02-A-R1 identity/evidence hardening (additive).

- Fee tiers gain stable logical identity (source_record_id + version) and
  detail JSON (quarantine raw text / parse-failure reason retention).
- Dividend hash-unique dropped: A->B->A revisions are distinct versions of
  one logical identity and must never be blocked by an earlier payload.
- Fee type check widened for UNKNOWN quarantined parse failures only.
No business data rewritten; existing rows keep empty identity fields and
are never silently upgraded.

Revision ID: 0017_quant2_d02a_r1
Revises: 0016_quant2_d02a_foundation
"""
from alembic import op
import sqlalchemy as sa

revision = "0017_quant2_d02a_r1"
down_revision = "0016_quant2_d02a_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quant2_fund_fee_tiers",
                  sa.Column("source_record_id", sa.String(160),
                            nullable=False, server_default=""))
    op.add_column("quant2_fund_fee_tiers",
                  sa.Column("version", sa.String(80),
                            nullable=False, server_default=""))
    op.add_column("quant2_fund_fee_tiers",
                  sa.Column("detail", sa.JSON(), nullable=False,
                            server_default="{}"))
    op.create_index("ix_quant2_fund_fee_tiers_source_record_id",
                    "quant2_fund_fee_tiers", ["source_record_id"])
    with op.batch_alter_table("quant2_fund_fee_tiers") as batch:
        batch.drop_constraint("ck_q2_fee_type", type_="check")
        batch.create_check_constraint(
            "ck_q2_fee_type",
            "fee_type IN ('SUBSCRIPTION','REDEMPTION','UNKNOWN')")
    with op.batch_alter_table("quant2_fund_dividends") as batch:
        batch.drop_constraint("uq_q2_dividend", type_="unique")
    op.create_index("ix_q2_dividend_identity", "quant2_fund_dividends",
                    ["source", "source_record_id", "version"])


def downgrade() -> None:
    op.drop_index("ix_q2_dividend_identity", table_name="quant2_fund_dividends")
    with op.batch_alter_table("quant2_fund_dividends") as batch:
        batch.create_unique_constraint(
            "uq_q2_dividend",
            ["fund_code", "ex_date", "source", "raw_payload_hash"])
    with op.batch_alter_table("quant2_fund_fee_tiers") as batch:
        batch.drop_constraint("ck_q2_fee_type", type_="check")
        batch.create_check_constraint(
            "ck_q2_fee_type", "fee_type IN ('SUBSCRIPTION','REDEMPTION')")
    op.drop_index("ix_quant2_fund_fee_tiers_source_record_id",
                  table_name="quant2_fund_fee_tiers")
    op.drop_column("quant2_fund_fee_tiers", "detail")
    op.drop_column("quant2_fund_fee_tiers", "version")
    op.drop_column("quant2_fund_fee_tiers", "source_record_id")
