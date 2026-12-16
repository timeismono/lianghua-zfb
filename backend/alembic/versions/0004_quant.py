"""Quant persistence: model versions, jobs, forecasts, benchmark index series.

Read-only forecasting support. No holdings, ledger or trading tables touched.
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_quant"
down_revision = "0003_holdings"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "quant_model_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("model_key", sa.String(32), nullable=False),
        sa.Column("version_label", sa.String(120), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("artifact_sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("model_key", "version_label", name="uq_quant_model_version"),
        sa.CheckConstraint("model_key IN ('qlib_lgbm','chronos3_mini')", name="ck_quant_model_key"),
    )
    op.create_index("ix_quant_model_versions_model_key", "quant_model_versions", ["model_key"])

    op.create_table(
        "quant_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fund_id", sa.String(36), sa.ForeignKey("funds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("share_class", sa.String(24), nullable=False),
        sa.Column("model_version_id", sa.String(36),
                  sa.ForeignKey("quant_model_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("job_type", sa.String(16), nullable=False),
        sa.Column("model_key", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("cadence", sa.String(16), nullable=False),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column("snapshot_hash", sa.String(64), nullable=True),
        sa.Column("evaluation", sa.JSON(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "idempotency_key", name="uq_quant_job_idempotency"),
        sa.CheckConstraint("job_type IN ('forecast','backtest')", name="ck_quant_job_type"),
        sa.CheckConstraint("model_key IN ('qlib_lgbm','chronos3_mini')", name="ck_quant_job_model"),
        sa.CheckConstraint("status IN ('pending','running','succeeded','failed')", name="ck_quant_job_status"),
        sa.CheckConstraint("horizon BETWEEN 1 AND 60", name="ck_quant_job_horizon"),
        sa.CheckConstraint("cadence IN ('daily','weekly','monthly')", name="ck_quant_job_cadence"),
        sa.CheckConstraint("attempts >= 0", name="ck_quant_job_attempts"),
    )
    for column in ("owner_id", "fund_id", "status"):
        op.create_index("ix_quant_jobs_" + column, "quant_jobs", [column])
    op.create_index("ix_quant_jobs_claim", "quant_jobs", ["status", "created_at"])

    op.create_table(
        "quant_forecasts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("quant_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fund_id", sa.String(36), sa.ForeignKey("funds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("share_class", sa.String(24), nullable=False),
        sa.Column("model_version_id", sa.String(36),
                  sa.ForeignKey("quant_model_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("point_value", sa.Numeric(18, 8), nullable=True),
        sa.Column("q10", sa.Numeric(18, 8), nullable=True),
        sa.Column("q50", sa.Numeric(18, 8), nullable=True),
        sa.Column("q90", sa.Numeric(18, 8), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("job_id", "step", name="uq_quant_forecast_step"),
        sa.CheckConstraint("step BETWEEN 1 AND 60", name="ck_quant_forecast_step"),
        sa.CheckConstraint(
            "(q10 IS NULL OR q50 IS NULL OR q10 <= q50) AND (q50 IS NULL OR q90 IS NULL OR q50 <= q90)",
            name="ck_quant_forecast_quantile_order"),
        sa.CheckConstraint(
            "(point_value IS NULL OR point_value > 0) AND (q10 IS NULL OR q10 > 0)",
            name="ck_quant_forecast_positive"),
    )
    for column in ("job_id", "owner_id", "fund_id"):
        op.create_index("ix_quant_forecasts_" + column, "quant_forecasts", [column])

    op.create_table(
        "benchmark_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("index_code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("observation_date", sa.Date(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(18, 8), nullable=False),
        sa.Column("quality_status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "index_code", "observation_date", "source",
                            name="uq_benchmark_observation"),
        sa.CheckConstraint("value > 0", name="ck_benchmark_positive"),
    )
    for column in ("owner_id", "index_code"):
        op.create_index("ix_benchmark_observations_" + column, "benchmark_observations", [column])


def downgrade():
    op.drop_table("benchmark_observations")
    op.drop_table("quant_forecasts")
    op.drop_table("quant_jobs")
    op.drop_table("quant_model_versions")
