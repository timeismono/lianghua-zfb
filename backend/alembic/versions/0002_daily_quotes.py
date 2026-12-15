"""Store daily prices independently of editable fund profiles."""
from alembic import op
import sqlalchemy as sa

revision = "0002_daily_quotes"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "daily_quotes",
        sa.Column("market", sa.String(24), primary_key=True),
        sa.Column("code", sa.String(32), primary_key=True),
        sa.Column("share_class", sa.String(24), primary_key=True),
        sa.Column("kind", sa.String(8), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("payload", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("daily_quotes")
