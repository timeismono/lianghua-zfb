"""Manual holding lots; never cascade from an account or fund."""
from alembic import op
import sqlalchemy as sa

revision = "0003_holdings"
down_revision = "0002_daily_quotes"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "holding_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fund_id", sa.String(36), sa.ForeignKey("funds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(3), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("shares", sa.Numeric(18, 6), nullable=False),
        sa.Column("cost", sa.Numeric(18, 2), nullable=False),
        sa.Column("recurring", sa.Boolean(), nullable=False),
        sa.CheckConstraint("shares > 0 AND cost > 0", name="ck_entry_positive"),
        sa.CheckConstraint("kind IN ('nav','etf')", name="ck_entry_kind"),
    )
    for column in ("account_id", "fund_id"):
        op.create_index("ix_holding_entries_" + column, "holding_entries", [column])


def downgrade():
    op.drop_table("holding_entries")
