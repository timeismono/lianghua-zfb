"""D02-A-R1.1 dividend collection evidence (additive).

Reason: TOTAL_RETURN completeness must rest on an actual external
collection record (source/coverage/raw-result hash/success state), not on
caller dates plus stored event counts. Adds collection-run table and a
nullable link from dividend versions to the run that observed them.
Existing rows keep NULL link and are never silently upgraded to verified.

Revision ID: 0018_quant2_d02a_r11
Revises: 0017_quant2_d02a_r1
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_quant2_d02a_r11"
down_revision = "0017_quant2_d02a_r1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quant2_fund_dividend_collection_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("fund_code", sa.String(12),
                  sa.ForeignKey("quant2_funds.code", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("source", sa.String(60), nullable=False),
        sa.Column("coverage_from", sa.Date(), nullable=True),
        sa.Column("coverage_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("raw_result_count", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("raw_result_hash", sa.String(64), nullable=False),
        sa.Column("quarantined_count", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED')",
                           name="ck_q2_divrun_status"),
        sa.CheckConstraint(
            "coverage_from IS NULL OR coverage_to IS NULL "
            "OR coverage_to >= coverage_from", name="ck_q2_divrun_coverage"),
    )
    op.create_index("ix_quant2_fund_dividend_collection_runs_fund_code",
                    "quant2_fund_dividend_collection_runs", ["fund_code"])
    op.create_index("ix_q2_divrun_fund_source_done",
                    "quant2_fund_dividend_collection_runs",
                    ["fund_code", "source", "completed_at"])
    op.add_column("quant2_fund_dividends",
                  sa.Column("collection_run_id", sa.String(36), nullable=True))
    op.create_index("ix_quant2_fund_dividends_collection_run_id",
                    "quant2_fund_dividends", ["collection_run_id"])


def downgrade() -> None:
    # Additive-only schema; dropping it loses collection evidence, so a
    # non-empty evidence table blocks direct downgrade (restore the
    # pre-migration backup instead of deleting evidence).
    bind = op.get_bind()
    n = bind.execute(sa.text(
        "SELECT count(*) FROM quant2_fund_dividend_collection_runs")).scalar()
    linked = bind.execute(sa.text(
        "SELECT count(*) FROM quant2_fund_dividends "
        "WHERE collection_run_id IS NOT NULL")).scalar()
    if n or linked:
        raise RuntimeError(
            "0018 downgrade blocked: dividend collection evidence exists "
            f"(runs={n}, linked_events={linked}); deleting it would destroy "
            "completeness evidence. Restore the pre-migration backup for "
            "formal rollback.")
    op.drop_index("ix_quant2_fund_dividends_collection_run_id",
                  table_name="quant2_fund_dividends")
    op.drop_column("quant2_fund_dividends", "collection_run_id")
    op.drop_index("ix_q2_divrun_fund_source_done",
                  table_name="quant2_fund_dividend_collection_runs")
    op.drop_index("ix_quant2_fund_dividend_collection_runs_fund_code",
                  table_name="quant2_fund_dividend_collection_runs")
    op.drop_table("quant2_fund_dividend_collection_runs")
