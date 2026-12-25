from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    user: Mapped[User] = relationship(back_populates="sessions")


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("length(currency) = 3", name="ck_accounts_currency_len"),
        CheckConstraint("status in ('active', 'inactive')", name="ck_accounts_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    account_label: Mapped[str] = mapped_column(String(80), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    user: Mapped[User] = relationship(back_populates="accounts")


class Fund(Base):
    __tablename__ = "funds"
    __table_args__ = (
        UniqueConstraint("market", "code", "share_class", name="uq_funds_market_code_share_class"),
        CheckConstraint("length(currency) = 3", name="ck_funds_currency_len"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    market: Mapped[str] = mapped_column(String(24), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    share_class: Mapped[str] = mapped_column(String(24), nullable=False, default="DEFAULT")
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    fund_type: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class DailyQuote(Base):
    __tablename__ = "daily_quotes"

    market: Mapped[str] = mapped_column(String(24), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    share_class: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class HoldingEntry(Base):
    __tablename__ = "holding_entries"
    __table_args__ = (
        CheckConstraint("shares > 0 AND cost > 0", name="ck_entry_positive"),
        CheckConstraint("kind IN ('nav','etf')", name="ck_entry_kind"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), index=True)
    fund_id: Mapped[str] = mapped_column(ForeignKey("funds.id", ondelete="RESTRICT"), index=True)
    kind: Mapped[str] = mapped_column(String(3))
    day: Mapped[date] = mapped_column(Date)
    shares: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    recurring: Mapped[bool] = mapped_column(Boolean)


# --- Quant engine (Q02/Q03). Read-only forecasting; never touches holdings. ---

class QuantModelVersion(Base):
    __tablename__ = "quant_model_versions"
    __table_args__ = (
        UniqueConstraint("model_key", "version_label", name="uq_quant_model_version"),
        CheckConstraint("model_key IN ('qlib_lgbm','chronos3_mini')", name="ck_quant_model_key"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    model_key: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(120), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class QuantJob(Base):
    __tablename__ = "quant_jobs"
    __table_args__ = (
        UniqueConstraint("owner_id", "idempotency_key", name="uq_quant_job_idempotency"),
        CheckConstraint("job_type IN ('forecast','backtest')", name="ck_quant_job_type"),
        CheckConstraint("model_key IN ('qlib_lgbm','chronos3_mini')", name="ck_quant_job_model"),
        CheckConstraint("status IN ('pending','running','succeeded','failed')", name="ck_quant_job_status"),
        CheckConstraint("horizon BETWEEN 1 AND 60", name="ck_quant_job_horizon"),
        CheckConstraint("cadence IN ('daily','weekly','monthly')", name="ck_quant_job_cadence"),
        CheckConstraint("attempts >= 0", name="ck_quant_job_attempts"),
        Index("ix_quant_jobs_claim", "status", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    fund_id: Mapped[str] = mapped_column(ForeignKey("funds.id", ondelete="RESTRICT"), nullable=False, index=True)
    share_class: Mapped[str] = mapped_column(String(24), nullable=False)
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant_model_versions.id", ondelete="SET NULL"), nullable=True)
    job_type: Mapped[str] = mapped_column(String(16), nullable=False, default="forecast")
    model_key: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    horizon: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    cadence: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Authorised, cutoff-filtered input snapshot captured at creation time so a
    # job is reproducible even if more NAV rows arrive before it runs.
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class QuantForecast(Base):
    __tablename__ = "quant_forecasts"
    __table_args__ = (
        UniqueConstraint("job_id", "step", name="uq_quant_forecast_step"),
        CheckConstraint("step BETWEEN 1 AND 60", name="ck_quant_forecast_step"),
        CheckConstraint(
            "(q10 IS NULL OR q50 IS NULL OR q10 <= q50) AND (q50 IS NULL OR q90 IS NULL OR q50 <= q90)",
            name="ck_quant_forecast_quantile_order"),
        CheckConstraint(
            "(point_value IS NULL OR point_value > 0) AND (q10 IS NULL OR q10 > 0)",
            name="ck_quant_forecast_positive"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_id: Mapped[str] = mapped_column(ForeignKey("quant_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    fund_id: Mapped[str] = mapped_column(ForeignKey("funds.id", ondelete="RESTRICT"), nullable=False, index=True)
    share_class: Mapped[str] = mapped_column(String(24), nullable=False)
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant_model_versions.id", ondelete="SET NULL"), nullable=True)
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    # Calendar date is only known with a trading calendar; step counts
    # disclosures, so target_date stays NULL until one is integrated.
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    point_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    q10: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    q50: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    q90: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BenchmarkObservation(Base):
    """Authorised local benchmark *index* series (never an ETF price proxy)."""
    __tablename__ = "benchmark_observations"
    __table_args__ = (
        UniqueConstraint("owner_id", "index_code", "observation_date", "source",
                         name="uq_benchmark_observation"),
        CheckConstraint("value > 0", name="ck_benchmark_positive"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    index_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# --- Quant Lab 2.0 S01 data center (additive; no holdings/ledger tables) ---
class Quant2Fund(Base):
    __tablename__ = "quant2_funds"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    fund_type: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    company: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    manager: Mapped[str | None] = mapped_column(String(200), nullable=True)
    established_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    scale_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    share_class: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    management_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    custody_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    subscription_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    redemption_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    __table_args__ = (CheckConstraint("length(code) >= 6", name="ck_q2_fund_code"),)


class Quant2FundNav(Base):
    __tablename__ = "quant2_fund_nav"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="CASCADE"), nullable=False, index=True)
    nav_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    unit_nav: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    accumulated_nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    daily_growth_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    dividend: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Real disclosure time is unknown from AKShare: stays NULL (never fabricated).
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    __table_args__ = (
        UniqueConstraint("fund_code", "nav_date", "source", name="uq_q2_nav"),
        CheckConstraint("unit_nav > 0", name="ck_q2_nav_positive"),
        Index("ix_q2_nav_fund_date", "fund_code", "nav_date"),
    )


class Quant2Etf(Base):
    __tablename__ = "quant2_etfs"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    latest_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    tracking_index: Mapped[str | None] = mapped_column(String(120), nullable=True)
    trading_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")


class Quant2EtfDaily(Base):
    __tablename__ = "quant2_etf_daily"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    etf_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_etfs.code", ondelete="CASCADE"), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    __table_args__ = (UniqueConstraint("etf_code", "trade_date", "source", name="uq_q2_etf_daily"),)


class Quant2Index(Base):
    __tablename__ = "quant2_indices"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")


class Quant2IndexDaily(Base):
    __tablename__ = "quant2_index_daily"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    index_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_indices.code", ondelete="CASCADE"), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    __table_args__ = (UniqueConstraint("index_code", "trade_date", "source", name="uq_q2_index_daily"),)


class Quant2FundHolding(Base):
    __tablename__ = "quant2_fund_holdings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="CASCADE"), nullable=False, index=True)
    report_period: Mapped[str] = mapped_column(String(40), nullable=False)
    disclosed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    asset_type: Mapped[str] = mapped_column(String(24), nullable=False, default="stock")
    # S02.3-D security identity: raw upstream code preserved verbatim;
    # security_code canonical per market (mainland 6 / HK 5 / US ticker);
    # market CN_SH/CN_SZ/CN_BJ/HK/US/UNKNOWN; security_id "MARKET:CODE".
    raw_security_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    security_code: Mapped[str | None] = mapped_column(String(12), nullable=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN", index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    security_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    security_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    weight_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    shares: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), nullable=True)
    market_value_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    __table_args__ = (UniqueConstraint("fund_code", "report_period", "asset_type", "market",
                                       "security_code", "source", name="uq_q2_holding"),)


class Quant2DataSource(Base):
    __tablename__ = "quant2_data_sources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    configured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Quant2SyncRun(Base):
    __tablename__ = "quant2_sync_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running", index=True)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cursor: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Quant2DataQuality(Base):
    __tablename__ = "quant2_data_quality"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    check_name: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# --- Quant Lab 2.0 S02 fund screener (additive; research only) ---
class Quant2ScreeningConfig(Base):
    __tablename__ = "quant2_screening_configs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    gates: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    category_weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("name", "version", name="uq_q2_screen_config"),)


class Quant2ScreeningRun(Base):
    __tablename__ = "quant2_screening_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING", index=True)
    criteria: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    config_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("quant2_screening_configs.id"), nullable=True)
    config_version: Mapped[str] = mapped_column(String(40), nullable=False, default="default-v1")
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    model_version: Mapped[str] = mapped_column(String(60), nullable=False, default="screener-v1;qlib_weight=0;chronos_weight=0")
    total_funds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scored: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    excluded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Quant2FundScreeningResult(Base):
    __tablename__ = "quant2_fund_screening_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_screening_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN", index=True)
    share_class: Mapped[str | None] = mapped_column(String(8), nullable=True)
    coverage_grade: Mapped[str] = mapped_column(String(12), nullable=False, default="UNKNOWN")
    coverage: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    composite_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    return_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    stability_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    cost_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    persistence_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    category_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW")
    rationale: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    __table_args__ = (UniqueConstraint("run_id", "fund_code", name="uq_q2_screen_result"),
                      Index("ix_q2_screen_run_score", "run_id", "composite_score"))


class Quant2FundFactorSnapshot(Base):
    __tablename__ = "quant2_fund_factor_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_screening_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    nav_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="accumulated_nav_total_return")
    factors: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="akshare")
    __table_args__ = (UniqueConstraint("run_id", "fund_code", name="uq_q2_factor_snapshot"),)


# --- Quant Lab 2.0 S02.1 confidence / stability / validation (additive) ---
class Quant2FundConfidenceSnapshot(Base):
    __tablename__ = "quant2_fund_confidence_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW", index=True)
    entity_key: Mapped[str | None] = mapped_column(String(240), nullable=True, index=True)
    peer_entity_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    factor_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    screening_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("quant2_screening_runs.id", ondelete="SET NULL"), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Quant2FactorStabilityRun(Base):
    __tablename__ = "quant2_factor_stability_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING", index=True)
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Quant2ValidationRun(Base):
    __tablename__ = "quant2_validation_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING", index=True)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --- Quant Lab 2.0 S02.2 factor research engine (additive; research only) ---
class Quant2FactorExperiment(Base):
    """One factor-research / ablation experiment run. Full result JSON is
    persisted so GET endpoints never recompute. Qlib/Chronos weight stays 0."""
    __tablename__ = "quant2_factor_experiments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="research", index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING", index=True)
    result_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    factor_version: Mapped[str] = mapped_column(String(40), nullable=False, default="factor-registry-v1")
    config_version: Mapped[str] = mapped_column(String(40), nullable=False, default="s022-v1")
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    train_period: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    validation_period: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    test_period: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    independent_subjects: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_quality: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    execution_seconds: Mapped[float | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Quant2FactorRegistry(Base):
    __tablename__ = "quant2_factor_registry"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    factor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="factor-registry-v1")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    implementation_status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    direction: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    research_status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    definition: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_experiment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("quant2_factor_experiments.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("factor_id", "version", name="uq_q2_factor_registry"),)


class Quant2FactorIcResult(Base):
    __tablename__ = "quant2_factor_ic_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("quant2_factor_experiments.id", ondelete="CASCADE"),
        nullable=False, index=True)
    factor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    mean_rank_ic: Mapped[float | None] = mapped_column(nullable=True)
    p_value: Mapped[float | None] = mapped_column(nullable=True)
    q_value: Mapped[float | None] = mapped_column(nullable=True)
    windows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    subjects: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("run_id", "factor_id", "horizon_days", "scope",
                                       name="uq_q2_factor_ic"),)


class Quant2FactorCorrelationRun(Base):
    __tablename__ = "quant2_factor_correlation_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("quant2_factor_experiments.id", ondelete="CASCADE"),
        nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="COMPLETED")
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Quant2FactorAblationRun(Base):
    __tablename__ = "quant2_factor_ablation_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("quant2_factor_experiments.id", ondelete="CASCADE"),
        nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="COMPLETED")
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# --- Quant Lab 2.0 S02.3 financial data & news center (research layer) ---
class Quant2MarketProvider(Base):
    """Provider registry + health merged (one row per provider)."""
    __tablename__ = "quant2_market_data_providers"
    provider_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    provider_name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(32), nullable=False, default="market")
    supported_assets: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    authentication_type: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    api_key_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_required")
    rate_limit: Mapped[str | None] = mapped_column(String(120), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    retry_policy: Mapped[str] = mapped_column(String(120), nullable=False, default="exp_backoff")
    availability_status: Mapped[str] = mapped_column(String(24), nullable=False, default="DISABLED", index=True)
    data_quality: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limited_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_data_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Quant2StockDaily(Base):
    __tablename__ = "quant2_stock_daily"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    adjust: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    __table_args__ = (UniqueConstraint("symbol", "trade_date", "source", "adjust", name="uq_q2_stock_daily"),)


class Quant2NewsSource(Base):
    __tablename__ = "quant2_news_sources"
    source_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="rss")
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="zh")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DISABLED")
    license_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Quant2NewsFetchRun(Base):
    __tablename__ = "quant2_news_fetch_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    source_id: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING", index=True)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # S02.3-E01: bounded-retry evidence (attempts = retry_count + 1)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Quant2NewsItem(Base):
    __tablename__ = "quant2_news_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    source_id: Mapped[str] = mapped_column(String(60), ForeignKey("quant2_news_sources.source_id"), nullable=False, index=True)
    external_id: Mapped[str | None] = mapped_column(String(300), nullable=True)
    title: Mapped[str] = mapped_column(String(600), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(1000), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    author: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # published_at NULL + published_at_basis='UNKNOWN' when source gives none.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    published_at_basis: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    # available_at = when research system may use it; conservative first
    # system observation (fetched_at), never claimed at published_at.
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # S02.3-E02: FIRST_OBSERVED / BACKFILL_FIRST_OBSERVED /
    # FIRST_OBSERVED_PUBLISHED_UNKNOWN / UNKNOWN (legacy, unrepaired)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    ingestion_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    ingestion_status: Mapped[str] = mapped_column(String(24), nullable=False, default="stored")
    data_quality: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    duplicate_of: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_cluster_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    dedup_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # GDELT Tone kept separate from own sentiment (never merged).
    gdelt_tone: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("source_id", "canonical_url", name="uq_q2_news_src_url"),)


class Quant2NewsEvent(Base):
    __tablename__ = "quant2_news_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    news_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_news_items.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    event_confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    classification_method: Mapped[str] = mapped_column(String(40), nullable=False, default="rule_baseline_v1")
    model_version: Mapped[str] = mapped_column(String(40), nullable=False, default="rule-v1")
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    # S02.3-E03: event direction/intensity (research layer only)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="neutral")
    intensity: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("news_id", "event_type", "model_version", name="uq_q2_news_event"),)


class Quant2NewsSentiment(Base):
    __tablename__ = "quant2_news_sentiment_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    news_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_news_items.id", ondelete="CASCADE"), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(24), nullable=False, default="overall", index=True)
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    sentiment_score: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    sentiment_label: Mapped[str] = mapped_column(String(24), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    impact_direction: Mapped[str] = mapped_column(String(24), nullable=False, default="uncertain")
    affected_entities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    affected_industries: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    event_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str] = mapped_column(String(60), nullable=False, default="rule_baseline")
    model_version: Mapped[str] = mapped_column(String(40), nullable=False, default="rule-v1")
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("news_id", "scope", "entity_id", "model_version", name="uq_q2_news_sent"),
        CheckConstraint("sentiment_score >= -1 AND sentiment_score <= 1", name="ck_q2_sent_range"),
    )


class Quant2NewsEntityLink(Base):
    """Generic evidence link: news -> industry/company/index/etf/fund.
    Merges candidate industry/company/fund link tables (entity_type)."""
    __tablename__ = "quant2_news_entity_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    news_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_news_items.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    relation_type: Mapped[str] = mapped_column(String(48), nullable=False, default="mentions")
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    evidence_source: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    exposure_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    exposure_weight: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    data_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("news_id", "entity_type", "entity_id", "relation_type",
                                       name="uq_q2_news_link"),)


class Quant2NewsFundImpact(Base):
    """S02.3-E04 research-layer fund impact propagation:
    news event -> security -> fund holding -> industry exposure -> score.
    Isolated from formal scoring/signals; mention count is never equated
    with return impact. UNKNOWN/AMBIGUOUS identity or undisclosed holding
    => signal_eligible=False, confidence capped, available_at may be NULL.
    """
    __tablename__ = "quant2_news_fund_impacts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    news_id: Mapped[str] = mapped_column(String(36), ForeignKey("quant2_news_items.id", ondelete="CASCADE"), nullable=False, index=True)
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    security_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    industry: Mapped[str | None] = mapped_column(String(80), nullable=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="neutral")
    impact_score: Mapped[Decimal] = mapped_column(Numeric(12, 8), nullable=False, default=Decimal("0"))
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    signal_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    components: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    signal_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    execution_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    confirm_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    calendar_basis: Mapped[str] = mapped_column(String(60), nullable=False, default="weekday_only_holidays_not_configured")
    model_name: Mapped[str] = mapped_column(String(60), nullable=False, default="rule_baseline")
    model_version: Mapped[str] = mapped_column(String(40), nullable=False, default="impact-v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (UniqueConstraint("news_id", "fund_code", "security_id", "model_version",
                                       name="uq_q2_news_fund_impact"),)


# --- S02.4-A D01 trading calendar infrastructure (research layer) ---
class Quant2CalendarSnapshot(Base):
    """One append-only fetch batch of a calendar source (raw response kept).

    A re-fetch never overwrites an earlier snapshot. R4.1: de-duplication
    is only against the CURRENT latest snapshot in the per-(market,source)
    predecessor chain (predecessor_key unique, linear chain); a payload
    equal to an older version but different from the latest (A->B->A)
    creates a new snapshot. History is never updated or deleted.
    """
    __tablename__ = "quant2_calendar_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # SSE/SZSE/BSE/HKEX
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="THIRD_PARTY")  # OFFICIAL/THIRD_PARTY
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    calendar_basis: Mapped[str] = mapped_column(String(60), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    coverage_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    coverage_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    # R4-02/R4-03: authority is separate from completeness/quality.
    authority_level: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    announcement_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    # R4-01 observation timing chain (all UTC, timezone-aware).
    request_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    response_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    persisted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # R4.1 linear version chain: predecessor_key is the previous snapshot
    # id, or 'GENESIS|<market>|<source>' for the first. Unique, so two
    # concurrent ingests cannot both supersede the same latest snapshot.
    predecessor_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("predecessor_key", name="uq_q2_cal_snap_predecessor"),
        CheckConstraint("authority_level IN ('OFFICIAL_VERIFIED','THIRD_PARTY_VERIFIED','THIRD_PARTY_UNVERIFIED','UNKNOWN')", name="ck_q2_cal_snap_authority"),
        CheckConstraint("verification_status IN ('PENDING','VERIFIED','REJECTED')", name="ck_q2_cal_snap_verification"),
        CheckConstraint("market IN ('SSE','SZSE','BSE','HKEX')", name="ck_q2_cal_snap_market"),
        CheckConstraint("source_tier IN ('OFFICIAL','THIRD_PARTY')", name="ck_q2_cal_snap_tier"),
        CheckConstraint("basis_level IN ('A','B','C','D')", name="ck_q2_cal_snap_basis_level"),
    )


class Quant2TradingCalendar(Base):
    """Append-only calendar version rows (A02 dictionary section 1, D01).

    One row per (source, market, trade_date) *version*: historical revisions
    are new rows with their own available_at, never updates. PIT selection
    (calendar_service.pit_query) returns, per trade_date, the latest valid
    version with available_at strictly before the as_of cutoff, applying the
    pre-declared source priority across sources. is_open is nullable: an
    unverified date is stored quarantined with is_open NULL rather than
    asserted open/closed. All timestamps UTC; trade_date is the market-local
    (Asia/Shanghai / Asia/Hong_Kong) natural date.
    """
    __tablename__ = "quant2_trading_calendar"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_open: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    session_type: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    # FULL / HALF_DAY / CLOSED / UNKNOWN
    day_type: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    # TRADING / WEEKEND / HOLIDAY / HOLIDAY_OR_SUSPENDED / MAKEUP_WORKDAY /
    # SUSPENDED_SPECIAL / UNKNOWN
    holiday_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="THIRD_PARTY")
    source_record_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant2_calendar_snapshots.id", ondelete="RESTRICT"), nullable=True, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    calendar_basis: Mapped[str] = mapped_column(String(60), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN", index=True)
    quality_detail: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    authority_level: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN", index=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        # R4.1.1: authority/verification are part of version identity,
        # so a same-payload authority upgrade is a new version row,
        # not a unique-constraint collision (migration 0015).
        UniqueConstraint("source", "market", "source_record_id", "version",
                         "available_at", "raw_payload_hash",
                         "authority_level", "verification_status",
                         name="uq_q2_trading_calendar_version"),
        Index("ix_q2_trading_calendar_pit", "market", "trade_date", "available_at"),
        CheckConstraint("market IN ('SSE','SZSE','BSE','HKEX')", name="ck_q2_cal_market"),
        CheckConstraint("source_tier IN ('OFFICIAL','THIRD_PARTY')", name="ck_q2_cal_tier"),
        CheckConstraint("basis_level IN ('A','B','C','D')", name="ck_q2_cal_basis_level"),
        CheckConstraint("(basis_level = 'D') = (available_at IS NULL)",
                        name="ck_q2_cal_d_level_null_available"),
        CheckConstraint("authority_level IN ('OFFICIAL_VERIFIED','THIRD_PARTY_VERIFIED','THIRD_PARTY_UNVERIFIED','UNKNOWN')", name="ck_q2_cal_authority"),
        CheckConstraint("verification_status IN ('PENDING','VERIFIED','REJECTED')", name="ck_q2_cal_verification"),
    )


class Quant2CalendarAnnouncement(Base):
    """R4-03 official-announcement evidence (candidate until reviewed).

    R4.1 evidence semantics: document_hash / structured_payload_sha256 is
    the server-computed SHA256 of the canonicalised STRUCTURED
    transcription, NOT the byte-level hash of an original exchange PDF.
    source_document_sha256 is set only when real original-document bytes
    were supplied to the server; otherwise it stays NULL and must never
    be inferred from the URL or a client-supplied hash. A client-supplied
    hash is never proof. Rows are never overwritten:
    a re-submission with different content under the same announcement
    number is a conflict, and review history lives in the append-only
    reviews table.
    """
    __tablename__ = "quant2_calendar_announcements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False)
    announcement_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    document_content: Mapped[str] = mapped_column(Text, nullable=False)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING", index=True)
    verified_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # R4.1 evidence typing (see class docstring).
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False, default="STRUCTURED_TRANSCRIPTION")
    structured_payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_document_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    announcement_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("market", "announcement_id", name="uq_q2_cal_announcement"),
        CheckConstraint("evidence_type IN ('STRUCTURED_TRANSCRIPTION','ORIGINAL_DOCUMENT')", name="ck_q2_cal_ann_evidence_type"),
        CheckConstraint("(evidence_type = 'ORIGINAL_DOCUMENT') = (source_document_sha256 IS NOT NULL)", name="ck_q2_cal_ann_original_hash"),
        CheckConstraint("market IN ('SSE','SZSE','BSE','HKEX')", name="ck_q2_cal_ann_market"),
        CheckConstraint("verification_status IN ('PENDING','VERIFIED','REJECTED')", name="ck_q2_cal_ann_verification"),
    )


class Quant2CalendarAnnouncementReview(Base):
    """Append-only review history; reviews are never updated/deleted.
    R4.1: at most ONE terminal decision per announcement (unique
    announcement_pk), enforced by the database under concurrency."""
    __tablename__ = "quant2_calendar_announcement_reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    announcement_pk: Mapped[str] = mapped_column(
        ForeignKey("quant2_calendar_announcements.id", ondelete="RESTRICT"),
        nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # VERIFIED/REJECTED
    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("announcement_pk", name="uq_q2_cal_review_one_decision"),
        CheckConstraint("decision IN ('VERIFIED','REJECTED')", name="ck_q2_cal_review_decision"),
    )


class Quant2FundCalendarPolicy(Base):
    """R5 per-fund calendar/disclosure policy, append-only versions.

    available_at NULL = D-level, never PIT-visible. Rows are never
    updated or deleted (service layer refuses; UNIQUE(fund_code,
    version) makes re-submission a conflict, not an overwrite).
    evidence_announcement_id, when set, must reference a VERIFIED
    announcement before the policy may participate in a decision.
    """
    __tablename__ = "quant2_fund_calendar_policies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(6), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    exchanges_required: Mapped[list] = mapped_column(JSON, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    contract_clause_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    disclosure_cycle: Mapped[str | None] = mapped_column(String(60), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    pause_events: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    evidence_announcement_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant2_calendar_announcements.id", ondelete="RESTRICT"),
        nullable=True)
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("fund_code", "version", name="uq_q2_fund_policy_version"),
        Index("ix_q2_fund_policy_pit", "fund_code", "available_at"),
        Index("ix_quant2_fund_calendar_policies_evidence", "evidence_announcement_id"),
        CheckConstraint("length(fund_code) = 6", name="ck_q2_fund_policy_code_len"),
        CheckConstraint("version > 0", name="ck_q2_fund_policy_version_pos"),
        CheckConstraint("category IN ('OTC','ETF','QDII','MULTI_MARKET','SPECIAL')", name="ck_q2_fund_policy_category"),
        CheckConstraint("length(CAST(exchanges_required AS VARCHAR)) > 2", name="ck_q2_fund_policy_exchanges_nonempty"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_q2_fund_policy_effective_range"),
        CheckConstraint("length(trim(contract_clause_ref)) > 0", name="ck_q2_fund_policy_contract_ref"),
        CheckConstraint("source IN ('fund_contract','manager_announcement','custodian_notice')", name="ck_q2_fund_policy_source"),
        CheckConstraint("length(raw_payload_hash) = 64", name="ck_q2_fund_policy_hash"),
    )


# --- D02-A fund profile / NAV PIT foundation (additive, switches default off) ---
class Quant2FundProfileVersion(Base):
    """SCD Type 2 profile history (A02 dictionary 3.1/3.1.1, D02-A A1/A2/A8).

    Append-only versions; attribute change closes the old version and opens
    a new one in the same transaction. valid_to NULL = current version
    (partial unique). PostgreSQL exclusion constraint (migration 0016)
    forbids overlapping [valid_from, valid_to) intervals per fund.
    OBSERVED valid_from is never backfilled to a guessed effective date.
    Liquidated/merged funds are retained (status), never deleted.
    """
    __tablename__ = "quant2_fund_profile_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=False, index=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_from_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="OBSERVED")  # DISCLOSED/OBSERVED
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    fund_type_raw: Mapped[str | None] = mapped_column(String(80), nullable=True)
    canonical_category: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN", index=True)
    classification_version: Mapped[str] = mapped_column(String(24), nullable=False, default="d02a-v1")
    calendar_product: Mapped[str | None] = mapped_column(String(32), nullable=True)
    calendar_product_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    calendar_product_confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    # Non-formal until R1/R2 owner rulings: never a formal open-day conclusion.
    calendar_product_formal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    company: Mapped[str | None] = mapped_column(String(120), nullable=True)
    share_class: Mapped[str | None] = mapped_column(String(8), nullable=True)
    manager_names: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    manager_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    scale_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    scale_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    benchmark_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE", index=True)
    # ACTIVE/LIQUIDATED/MERGED/TRANSFORMED/SUSPENDED_SUBSCRIPTION/SUSPENDED/UNKNOWN
    status_event_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    management_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    custody_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    subscription_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    redemption_fee_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_q2_profile_interval"),
        CheckConstraint("valid_from_basis IN ('DISCLOSED','OBSERVED')", name="ck_q2_profile_vfb"),
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')", name="ck_q2_profile_avail_d"),
        CheckConstraint("NOT calendar_product_formal OR calendar_product_confidence = 'VERIFIED'",
                        name="ck_q2_profile_cal_formal"),
        Index("uq_q2_profile_current", "fund_code", unique=True,
              postgresql_where=__import__("sqlalchemy").text("valid_to IS NULL"),
              sqlite_where=__import__("sqlalchemy").text("valid_to IS NULL")),
        Index("ix_q2_profile_fund_valid", "fund_code", "valid_from"),
    )


class Quant2FundProfileObservation(Base):
    """Raw profile observation log (D02-A A1/A3): every enrich observation is
    retained, including same-day conflicts quarantined instead of silently
    overwriting (date intervals cannot express same-day change order)."""
    __tablename__ = "quant2_fund_profile_observations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    # NEW_VERSION/UNCHANGED/SAME_DAY_CONFLICT/CROSS_SOURCE_CONFLICT/INVALID
    raw_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    profile_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Quant2FundNavVersion(Base):
    """Append-only NAV versions (D02-A A4). Revisions are new rows; the
    legacy quant2_fund_nav row is only a current materialisation.
    Production PIT uses available_at/basis (A/B only); ASSUMED_T_PLUS_N
    research values live in assumed_* fields and never upgrade basis.
    A revision never reuses an earlier version's assumed available_at."""
    __tablename__ = "quant2_fund_nav_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=False, index=True)
    nav_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    unit_nav: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    accumulated_nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    daily_growth_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    disclosed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disclosed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    assumed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assumed_n: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assumed_calendar_basis: Mapped[str | None] = mapped_column(String(60), nullable=True)
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("unit_nav > 0", name="ck_q2_navver_positive"),
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')", name="ck_q2_navver_avail_d"),
        Index("ix_q2_navver_fund_date_avail", "fund_code", "nav_date", "available_at"),
    )


class Quant2FundDividend(Base):
    """Dividend events (D02-A A5). Upstream per-10-shares amount converted to
    per-share; original unit/value retained verbatim."""
    __tablename__ = "quant2_fund_dividends"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=False, index=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ex_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cash_per_share: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    raw_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    raw_unit: Mapped[str] = mapped_column(String(40), nullable=False, default="PER_10_SHARES")
    raw_text: Mapped[str | None] = mapped_column(String(200), nullable=True)
    share_conversion_factor: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    # No hash unique: A->B->A dividend revisions are distinct versions of
    # one logical identity (source_record_id + version), never blocked.
    __table_args__ = (
        CheckConstraint("cash_per_share >= 0", name="ck_q2_dividend_nonneg"),
        Index("ix_q2_dividend_identity", "source", "source_record_id", "version"),
    )


class Quant2FundDividendCollectionRun(Base):
    """Actual dividend collection attempt (D02-A-R1.1): external completeness
    evidence. A run records source, claimed coverage window, raw result
    count/hash and success state; completeness conclusions derive ONLY from
    such a run, never from caller dates + stored event counts."""
    __tablename__ = "quant2_fund_dividend_collection_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    coverage_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    coverage_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # SUCCESS/PARTIAL/FETCH_FAILED
    raw_result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_result_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    quarantined_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED')",
                        name="ck_q2_divrun_status"),
        CheckConstraint("coverage_from IS NULL OR coverage_to IS NULL "
                        "OR coverage_to >= coverage_from",
                        name="ck_q2_divrun_coverage"),
        Index("ix_q2_divrun_fund_source_done", "fund_code", "source", "completed_at"),
    )


class Quant2FundFeeTier(Base):
    """Versioned fee tiers (D02-A A6). Current snapshots never backfill
    history; parse failures are quarantined rows, cost stays incomplete."""
    __tablename__ = "quant2_fund_fee_tiers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    fund_code: Mapped[str] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=False, index=True)
    fee_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # SUBSCRIPTION/REDEMPTION
    amount_min_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    amount_max_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    holding_days_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    holding_days_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    fixed_fee_cny: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    original_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    discounted_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_from_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="OBSERVED")
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False, default="", index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_q2_fee_interval"),
        # UNKNOWN only for quarantined parse failures retaining raw text.
        CheckConstraint("fee_type IN ('SUBSCRIPTION','REDEMPTION','UNKNOWN')", name="ck_q2_fee_type"),
    )


# --- D02-B01 index profile / broad-index PIT market foundation --------------
class Quant2IndexProfile(Base):
    """Versioned index profile (D02-B01 B01-1). Identity is the stable
    index_id ``<publisher_namespace>:<index_code>`` -- never the bare code,
    so same-code indices from different publishers/markets stay distinct.
    Rows are profile versions (valid_from/valid_to, valid_to NULL=current,
    partial unique); attribute change closes/opens in one transaction.
    Legacy quant2_indices is untouched and never upgraded to PIT data."""
    __tablename__ = "quant2_index_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    index_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    index_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    publisher: Mapped[str] = mapped_column(String(120), nullable=False)
    publisher_namespace: Mapped[str] = mapped_column(String(32), nullable=False)
    market: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    index_type: Mapped[str] = mapped_column(String(16), nullable=False, default="BROAD", index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    return_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="PRICE")
    base_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    base_point: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    launch_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("index_type IN ('BROAD','INDUSTRY','STYLE','THEME')",
                        name="ck_q2_idx_profile_type"),
        CheckConstraint("return_basis IN ('PRICE','TOTAL_RETURN','NET_RETURN','UNKNOWN')",
                        name="ck_q2_idx_profile_return_basis"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from",
                        name="ck_q2_idx_profile_interval"),
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_idx_profile_avail_d"),
        Index("uq_q2_idx_profile_current", "index_id", unique=True,
              postgresql_where=__import__("sqlalchemy").text("valid_to IS NULL"),
              sqlite_where=__import__("sqlalchemy").text("valid_to IS NULL")),
    )


class Quant2IndexProviderAlias(Base):
    """Provider-code alias for one index identity (D02-B01 B01-1). The same
    provider_code may not point at two index_id values while current
    (partial unique); different providers naming the same index align here.
    Role is PRIMARY_CANDIDATE/SECONDARY_CANDIDATE only: a candidate label
    is NOT an approved cross-source priority (see priority registry)."""
    __tablename__ = "quant2_index_provider_aliases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    index_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    provider_code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="PRIMARY_CANDIDATE")
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    evidence: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("role IN ('PRIMARY_CANDIDATE','SECONDARY_CANDIDATE')",
                        name="ck_q2_idx_alias_role"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from",
                        name="ck_q2_idx_alias_interval"),
        Index("uq_q2_idx_alias_current", "provider", "provider_code", unique=True,
              postgresql_where=__import__("sqlalchemy").text("valid_to IS NULL"),
              sqlite_where=__import__("sqlalchemy").text("valid_to IS NULL")),
        Index("uq_q2_idx_alias_index_provider", "index_id", "provider", unique=True,
              postgresql_where=__import__("sqlalchemy").text("valid_to IS NULL"),
              sqlite_where=__import__("sqlalchemy").text("valid_to IS NULL")),
    )


class Quant2IndexDailyVersion(Base):
    """Append-only broad-index daily versions (D02-B01 B01-2).

    Four evidence classes (PIT alignment doc): ORIGINAL_RULE (timely
    observation or dual-source-agreed original -> MARKET_CLOSE A),
    BACKFILL_UNVERIFIED (single-source historical backfill that cannot be
    distinguished from a pre-observation revision -> first-observed B,
    never backfilled to 16:00), REVISION (later changed payload, own
    available_at), D_UNKNOWN / BACKCALC_PRE_LAUNCH (no usable evidence or
    pre-launch back-calculated series -> D, available_at NULL, quarantined).
    Legacy quant2_index_daily rows are never upgraded into this table."""
    __tablename__ = "quant2_index_daily_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    index_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    volume_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    amount_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    change_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    return_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="PRICE")
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    evidence_class: Mapped[str] = mapped_column(String(32), nullable=False, default="D_UNKNOWN")
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    quality_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_idx_daily_avail_d"),
        CheckConstraint("evidence_class IN ('ORIGINAL_RULE','BACKFILL_UNVERIFIED',"
                        "'REVISION','D_UNKNOWN','BACKCALC_PRE_LAUNCH')",
                        name="ck_q2_idx_daily_evidence"),
        CheckConstraint("return_basis IN ('PRICE','TOTAL_RETURN','NET_RETURN','UNKNOWN')",
                        name="ck_q2_idx_daily_return_basis"),
        Index("ix_q2_idx_daily_pit", "index_id", "trade_date", "available_at"),
        Index("ix_q2_idx_daily_identity", "source", "source_record_id", "version"),
    )


class Quant2IndexCollectionRun(Base):
    """One actual index collection attempt (D02-B01 B01-3): interface,
    parameters, observation time, raw-result summary and failure state.
    AKShare library licence and upstream data authorisation are recorded
    separately in detail; unverified authorisation is never claimed."""
    __tablename__ = "quant2_index_collection_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    index_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    interface: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_code: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    raw_result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    range_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    range_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED')",
                        name="ck_q2_idx_run_status"),
    )


class Quant2IndexSourcePriority(Base):
    """Versioned cross-source priority registry (D02-B01 B01-4). Empty by
    default: candidate labels confer no authority, and disagreement beyond
    field tolerances isolates as DATA_SOURCE_CONFLICT until an approved,
    effective-dated priority row exists."""
    __tablename__ = "quant2_index_source_priorities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    domain: Mapped[str] = mapped_column(String(40), nullable=False, default="index_daily")
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(String(120), nullable=False, default="ALL")
    alignment_key: Mapped[str] = mapped_column(String(120), nullable=False,
                                               default="index_id+trade_date+return_basis")
    tolerances: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="APPROVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('APPROVED','RETIRED')",
                        name="ck_q2_idx_priority_status"),
        CheckConstraint("effective_to IS NULL OR effective_to > effective_from",
                        name="ck_q2_idx_priority_interval"),
        Index("ix_q2_idx_priority_lookup", "domain", "source", "effective_from"),
    )


# --- D02-B02 ETF index mapping / daily versions / collection runs ----------
class Quant2EtfIndexMapping(Base):
    """Versioned ETF -> tracked-index mapping (D02-B02).

    ETF identity is the security identity ``MARKET:CODE`` (never the bare
    code, so cross-market code collisions stay distinct). index_id is the
    B01 index-profile identity; relation UNKNOWN requires index_id NULL
    and vice versa (DB check) -- an unverified relation is never guessed
    from the ETF name. Rows are append-only evidence versions: a changed
    claim is a new row, valid_to only ever comes from evidence supplied
    at insert time (never rewritten by later knowledge), so a historical
    PIT slice reproduces what was knowable at the cutoff. Overlapping
    same-period claims from different sources coexist and isolate as
    DATA_SOURCE_CONFLICT at selection; no winner is auto-decided.
    Legacy quant2_etfs.tracking_index free text is never upgraded into
    this table."""
    __tablename__ = "quant2_etf_index_mappings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    etf_security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    etf_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    index_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    relation_type: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    evidence_source: Mapped[str] = mapped_column(String(60), nullable=False)
    evidence_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    evidence_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "relation_type IN ('FULL_REPLICATION','SAMPLING','ENHANCED',"
            "'CROSS_BORDER','COMMODITY','OTHER','UNKNOWN')",
            name="ck_q2_etf_map_relation"),
        CheckConstraint("(index_id IS NULL) = (relation_type = 'UNKNOWN')",
                        name="ck_q2_etf_map_unknown_index"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from",
                        name="ck_q2_etf_map_interval"),
        CheckConstraint("evidence_on IS NULL OR valid_from >= evidence_on",
                        name="ck_q2_etf_map_valid_from_evidence"),
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_etf_map_avail_d"),
        CheckConstraint("etf_security_id = market || ':' || etf_code",
                        name="ck_q2_etf_map_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_etf_map_market"),
        Index("ix_q2_etf_map_pit", "etf_security_id", "valid_from",
              "available_at"),
        Index("ix_q2_etf_map_identity", "source", "source_record_id",
              "version"),
    )


class Quant2EtfNavIdentityLink(Base):
    """Versioned ETF security_id -> fund NAV identity evidence (D02-B02-R1).

    A bare ETF code never determines NAV identity: premium queries require
    an evidenced, PIT-knowable link from the qualified MARKET:CODE
    security to the fund_code whose NAV versions are consumed, plus an
    independently evidenced NAV currency. UNKNOWN links carry no fund;
    feeder (ETF_LINK) funds are rejected at the service layer. Rows are
    append-only; current relations are never backfilled into history.
    """
    __tablename__ = "quant2_etf_nav_identity_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    etf_security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    etf_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    fund_code: Mapped[str | None] = mapped_column(String(12), ForeignKey("quant2_funds.code", ondelete="RESTRICT"), nullable=True, index=True)
    relation_type: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    nav_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    nav_currency_source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    evidence_source: Mapped[str] = mapped_column(String(60), nullable=False)
    evidence_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    evidence_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("relation_type IN ('SAME_LISTED_FUND','UNKNOWN')", name="ck_q2_etf_navlink_relation"),
        CheckConstraint("(fund_code IS NULL) = (relation_type = 'UNKNOWN')", name="ck_q2_etf_navlink_unknown_fund"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_q2_etf_navlink_interval"),
        CheckConstraint("evidence_on IS NULL OR valid_from >= evidence_on", name="ck_q2_etf_navlink_valid_from_evidence"),
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')", name="ck_q2_etf_navlink_avail_d"),
        CheckConstraint("etf_security_id = market || ':' || etf_code", name="ck_q2_etf_navlink_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')", name="ck_q2_etf_navlink_market"),
        CheckConstraint("nav_currency IS NULL OR length(nav_currency) = 3", name="ck_q2_etf_navlink_currency"),
        CheckConstraint("nav_currency IS NULL OR nav_currency_source IS NOT NULL", name="ck_q2_etf_navlink_currency_source"),
        Index("ix_q2_etf_navlink_pit", "etf_security_id", "valid_from", "available_at"),
        Index("ix_q2_etf_navlink_identity", "source", "source_record_id", "version"),
    )



class Quant2EtfDailyVersion(Base):
    """Append-only ETF daily-bar versions (D02-B02).

    Adjustment basis is part of the logical identity: NONE / FORWARD /
    BACKWARD series never mix, and UNKNOWN (upstream adjustment
    unverified, e.g. sina klc) is labelled UNKNOWN, never passed off as
    NONE. Missing fields stay NULL (never zero-filled). Evidence classes
    mirror B01: ORIGINAL_RULE (timely mainland observation ->
    MARKET_CLOSE A 16:00 Asia/Shanghai), BACKFILL_UNVERIFIED (B,
    first-observed), REVISION (own available_at, never inherits),
    D_UNKNOWN (D, available_at NULL). Overseas markets never reuse the
    mainland 16:00 rule. Legacy quant2_etf_daily is a current
    materialisation without PIT governance and is never upgraded."""
    __tablename__ = "quant2_etf_daily_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    etf_security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    etf_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    volume_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    amount_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    change_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    adjustment: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    evidence_class: Mapped[str] = mapped_column(String(32), nullable=False, default="D_UNKNOWN")
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    quality_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_etf_daily_avail_d"),
        CheckConstraint("evidence_class IN ('ORIGINAL_RULE',"
                        "'BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')",
                        name="ck_q2_etf_daily_evidence"),
        CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD',"
                        "'UNKNOWN')", name="ck_q2_etf_daily_adjustment"),
        CheckConstraint("etf_security_id = market || ':' || etf_code",
                        name="ck_q2_etf_daily_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_etf_daily_market"),
        CheckConstraint("length(currency) = 3",
                        name="ck_q2_etf_daily_currency"),
        Index("ix_q2_etf_daily_pit", "etf_security_id", "trade_date",
              "available_at"),
        Index("ix_q2_etf_daily_identity", "source", "source_record_id",
              "version"),
    )


class Quant2EtfCollectionRun(Base):
    """One actual ETF collection attempt (D02-B02): interface, parameters,
    observation time, raw-result summary and failure/rate-limit state.
    AKShare library licence and upstream data authorisation are recorded
    separately in detail; unverified authorisation is never claimed."""
    __tablename__ = "quant2_etf_collection_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    etf_security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    interface: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_code: Mapped[str] = mapped_column(String(48), nullable=False)
    adjustment: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    raw_result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    range_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    range_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED')",
                        name="ck_q2_etf_run_status"),
        CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD',"
                        "'UNKNOWN')", name="ck_q2_etf_run_adjustment"),
    )


# --- D02-B03 stock unadjusted daily / adjustment-factor versions ----------
class Quant2StockDailyVersion(Base):
    """Append-only stock daily-bar versions (D02-B03).

    Identity is MARKET:CODE (never bare symbol). Adjustment basis is part
    of the logical identity: NONE (unadjusted) / FORWARD / BACKWARD /
    UNKNOWN series never mix, and only NONE feeds PIT adjustment maths.
    Evidence classes mirror B01/B02. Legacy quant2_stock_daily (bare
    symbol, mutable, no PIT governance) is retained untouched and never
    upgraded into this table."""
    __tablename__ = "quant2_stock_daily_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    volume_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    amount_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    change_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    adjustment: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    evidence_class: Mapped[str] = mapped_column(String(32), nullable=False, default="D_UNKNOWN")
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    quality_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_stock_daily_v_avail_d"),
        CheckConstraint("evidence_class IN ('ORIGINAL_RULE',"
                        "'BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')",
                        name="ck_q2_stock_daily_v_evidence"),
        CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD',"
                        "'UNKNOWN')", name="ck_q2_stock_daily_v_adjustment"),
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_stock_daily_v_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_stock_daily_v_market"),
        CheckConstraint("length(currency) = 3",
                        name="ck_q2_stock_daily_v_currency"),
        Index("ix_q2_stock_daily_v_pit", "security_id", "trade_date",
              "available_at"),
        Index("ix_q2_stock_daily_v_identity", "source", "source_record_id",
              "version"),
    )


class Quant2StockAdjustFactor(Base):
    """Append-only raw adjustment-factor versions (D02-B03).

    One row = one source claim that from effective_date (ex-date) the
    cumulative multiplier is `factor`, under the registered convention
    CUMULATIVE: backward-adjusted price = raw price * factor, and a
    PIT return over [t1, t2] is (P2*f2)/(P1*f1) - 1 using only factors
    knowable at the cutoff. UNKNOWN convention / UNVERIFIED rows are
    diagnostic only and never generate a formal research series; a
    ratio reverse-derived from forward/backward prices is never stored
    as a verified raw factor. Missing factor is MISSING, never 1."""
    __tablename__ = "quant2_stock_adjust_factors"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    factor: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    raw_factor_text: Mapped[str | None] = mapped_column(String(80), nullable=True)
    factor_convention: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    base_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNVERIFIED")
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disclosed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    evidence_class: Mapped[str] = mapped_column(String(32), nullable=False, default="D_UNKNOWN")
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    quality_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_stock_factor_avail_d"),
        CheckConstraint("factor_convention IN ('CUMULATIVE','UNKNOWN')",
                        name="ck_q2_stock_factor_convention"),
        CheckConstraint("verification_status IN ('VERIFIED','UNVERIFIED',"
                        "'QUARANTINED')", name="ck_q2_stock_factor_verification"),
        CheckConstraint("event_type IN ('BASELINE','DIVIDEND','BONUS',"
                        "'SPLIT','RIGHTS','COMBINED','UNKNOWN')",
                        name="ck_q2_stock_factor_event"),
        CheckConstraint("evidence_class IN ('ORIGINAL_RULE',"
                        "'BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')",
                        name="ck_q2_stock_factor_evidence"),
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_stock_factor_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_stock_factor_market"),
        CheckConstraint("factor IS NULL OR factor > 0",
                        name="ck_q2_stock_factor_positive"),
        Index("ix_q2_stock_factor_pit", "security_id", "effective_date",
              "available_at"),
        Index("ix_q2_stock_factor_identity", "source", "source_record_id",
              "version"),
    )


class Quant2StockCollectionRun(Base):
    """One actual stock collection attempt (D02-B03), mirroring B02 runs."""
    __tablename__ = "quant2_stock_collection_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    interface: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_code: Mapped[str] = mapped_column(String(48), nullable=False)
    adjustment: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    raw_result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    range_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    range_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('SUCCESS','PARTIAL','FETCH_FAILED',"
                        "'BLOCKED')", name="ck_q2_stock_run_status"),
        CheckConstraint("adjustment IN ('NONE','FORWARD','BACKWARD',"
                        "'UNKNOWN','FACTOR')", name="ck_q2_stock_run_adjustment"),
    )


class Quant2CorporateActionVersion(Base):
    """Append-only corporate-action event versions (D02-B04).

    One row = one source claim about one corporate action (cash/stock
    dividend, capitalization, split, reverse split, rights issue,
    combined, unknown). Announcement, record, ex and implementation
    dates are distinct facts; none of them is available_at. Unknown
    components stay NULL, never zero-filled. available_at is the
    first-observed (or evidenced publication) time of THIS version;
    revisions carry their own and never inherit. D-level (unknown
    availability) is never selected for formal use."""
    __tablename__ = "quant2_corporate_action_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    event_subtype: Mapped[str | None] = mapped_column(String(60), nullable=True)
    event_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    announcement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    announcement_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ex_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    implementation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cash_amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    cash_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    cash_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="UNKNOWN")
    bonus_ratio: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    capitalization_ratio: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    split_ratio: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    rights_ratio: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    rights_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    ratio_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    source_record_id: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    announcement_evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    evidence_grade: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    time_precision: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    evidence_class: Mapped[str] = mapped_column(String(32), nullable=False, default="D_UNKNOWN")
    is_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNVERIFIED")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    quality_detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    collection_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_corp_action_avail_d"),
        CheckConstraint("event_type IN ('CASH_DIVIDEND','STOCK_DIVIDEND',"
                        "'CAPITALIZATION','STOCK_SPLIT','REVERSE_SPLIT',"
                        "'RIGHTS_ISSUE','COMBINED','UNKNOWN')",
                        name="ck_q2_corp_action_type"),
        CheckConstraint("event_status IN ('PLANNED','ANNOUNCED','IMPLEMENTED',"
                        "'CANCELLED','UNKNOWN')",
                        name="ck_q2_corp_action_status"),
        CheckConstraint("evidence_class IN ('ORIGINAL_RULE',"
                        "'BACKFILL_UNVERIFIED','REVISION','D_UNKNOWN')",
                        name="ck_q2_corp_action_evidence"),
        CheckConstraint("verification_status IN ('VERIFIED','UNVERIFIED',"
                        "'QUARANTINED')",
                        name="ck_q2_corp_action_verification"),
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_corp_action_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_corp_action_market"),
        CheckConstraint("cash_amount IS NULL OR cash_amount >= 0",
                        name="ck_q2_corp_action_cash_nonneg"),
        CheckConstraint("rights_price IS NULL OR rights_price > 0",
                        name="ck_q2_corp_action_rights_price_pos"),
        Index("ix_q2_corp_action_pit", "security_id", "ex_date",
              "available_at"),
        Index("ix_q2_corp_action_identity", "source", "source_record_id",
              "version"),
    )


class Quant2FactorVerificationEvidence(Base):
    """Multi-dimensional adjustment-factor verification evidence (D02-B04).

    One row binds one factor version + the corporate-action versions +
    price evidence visible at one verification cutoff, with seven
    independent dimension results (never a single boolean). Current
    semantics matching never upgrades historical-PIT eligibility;
    future revisions never retroactively change an old cutoff's
    evidence (append-only, new verification = new row)."""
    __tablename__ = "quant2_factor_verification_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    factor_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    prev_factor_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    factor_effective_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    event_version_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    verification_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scope_current_semantics: Mapped[str] = mapped_column(String(24), nullable=False, default="BLOCKED")
    scope_current_visible: Mapped[str] = mapped_column(String(24), nullable=False, default="BLOCKED")
    scope_historical_pit: Mapped[str] = mapped_column(String(24), nullable=False, default="BLOCKED")
    dim_convention: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_effective_date: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_event_mapping: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_numeric: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_source_authenticity: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_historical_availability: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    dim_revision_completeness: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    formal_research_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    prev_close: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    prev_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    theoretical_ref_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    theoretical_factor_ratio: Mapped[Decimal | None] = mapped_column(Numeric(24, 12), nullable=True)
    observed_factor_ratio: Mapped[Decimal | None] = mapped_column(Numeric(24, 12), nullable=True)
    numeric_rel_diff: Mapped[Decimal | None] = mapped_column(Numeric(24, 12), nullable=True)
    tolerance: Mapped[Decimal] = mapped_column(Numeric(12, 10), nullable=False)
    method: Mapped[str] = mapped_column(String(60), nullable=False, default="EXCHANGE_REF_PRICE")
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_factor_verify_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_factor_verify_market"),
        CheckConstraint("NOT formal_research_eligible OR ("
                        "scope_historical_pit = 'PASS' AND "
                        "dim_convention = 'PASS' AND "
                        "dim_effective_date = 'PASS' AND "
                        "dim_event_mapping = 'PASS' AND "
                        "dim_numeric = 'PASS' AND "
                        "dim_source_authenticity = 'PASS' AND "
                        "dim_historical_availability = 'PASS' AND "
                        "dim_revision_completeness = 'PASS')",
                        name="ck_q2_factor_verify_formal_gate"),
        Index("ix_q2_factor_verify_pit", "security_id",
              "factor_effective_date", "verification_cutoff"),
    )


# --- D02-B05 multi-source cross-validation & conflict governance ----------
# Append-only governance layer over the B01-B04 versioned tables. It never
# overwrites source records, never deletes conflicts, and cross-source
# agreement alone NEVER grants formal-research eligibility (DB CHECK).

class Quant2SourceLineageVersion(Base):
    """Append-only data-source identity / lineage versions (D02-B05).

    One row = one evidenced claim about one provider interface in one
    data domain: who the upstream actually is, the source family/role,
    authorization state, supported markets/types/fields, time precision,
    revision policy, semantic basis and units. Independence is a
    pairwise judgement derived from upstream identity plus evidence;
    the same upstream reached through different libraries/interfaces is
    SAME_UPSTREAM, and unprovable independence stays UNKNOWN. No
    absolute credibility ranking is stored."""
    __tablename__ = "quant2_source_lineage_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    provider_id: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    upstream_source_id: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    source_family: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    data_domain: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    interface: Mapped[str] = mapped_column(String(120), nullable=False)
    source_role: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    source_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    authorization_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    supported_markets: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_security_types: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    time_precision: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    update_frequency: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    revision_policy: Mapped[str] = mapped_column(String(120), nullable=False, default="UNKNOWN")
    semantic_basis: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    units: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    independence_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    independence_evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at_basis: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    basis_level: Mapped[str] = mapped_column(String(1), nullable=False, default="D")
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("(available_at IS NULL) = (basis_level = 'D')",
                        name="ck_q2_lineage_avail_d"),
        CheckConstraint("source_role IN ('AGGREGATOR','ORIGINAL_SUPPLIER',"
                        "'OFFICIAL','UNKNOWN')", name="ck_q2_lineage_role"),
        CheckConstraint("authorization_status IN ('AUTHORIZED','UNVERIFIED',"
                        "'BLOCKED','UNKNOWN')", name="ck_q2_lineage_auth"),
        CheckConstraint("independence_status IN ('INDEPENDENT_EVIDENCED',"
                        "'SAME_UPSTREAM','UNKNOWN')",
                        name="ck_q2_lineage_independence"),
        CheckConstraint("data_domain IN ('STOCK_DAILY','ADJUST_FACTOR',"
                        "'CORPORATE_ACTION','FUND_NAV','FUND_PROFILE',"
                        "'ETF_DAILY','INDEX_DAILY','COMMODITY','UNKNOWN')",
                        name="ck_q2_lineage_domain"),
        CheckConstraint("independence_status <> 'INDEPENDENT_EVIDENCED' OR "
                        "independence_evidence_ref IS NOT NULL",
                        name="ck_q2_lineage_indep_evidence"),
        Index("ix_q2_lineage_pit", "provider_id", "data_domain",
              "available_at"),
        Index("ix_q2_lineage_identity", "provider_id", "data_domain",
              "version"),
    )


class Quant2CrossSourceEvidence(Base):
    """Append-only cross-source comparison evidence (D02-B05).

    One row binds the two compared record versions (ids + raw hashes +
    their own available_at), the independence judgement, comparability
    pre-checks, normalized values, versioned tolerance profile,
    multi-cause difference classes and the result at one
    verification_cutoff. The evidence itself has available_at: a
    historical cutoff only sees evidence available strictly before it,
    so later sources/revisions/handling never rewrite an old cutoff's
    judgement. formal_research_eligible is CHECK-locked false:
    cross-source agreement is necessary, never sufficient, and no
    consumption path may bypass the B04 seven-dimension gate."""
    __tablename__ = "quant2_cross_source_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    data_domain: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    logical_key: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    comparison_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="CURRENT")
    verification_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    left_source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    left_record_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    left_source_record_id: Mapped[str | None] = mapped_column(String(240), nullable=True)
    left_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    left_raw_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    left_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    right_source: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    right_record_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    right_source_record_id: Mapped[str | None] = mapped_column(String(240), nullable=True)
    right_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    right_raw_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    right_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    independent_source_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    independence_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    comparability_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    difference_classes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    result_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_VERIFICATION", index=True)
    rule_version: Mapped[str] = mapped_column(String(60), nullable=False)
    tolerance_profile: Mapped[str] = mapped_column(String(60), nullable=False)
    tolerance_detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    normalized_left: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    normalized_right: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    field_differences: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    comparability_detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    independence_detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evidence_refs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    formal_research_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    selected_candidate_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    selected_candidate_record_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    selection_basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    selection_scope: Mapped[str | None] = mapped_column(String(60), nullable=True)
    supersedes_evidence_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_xsrc_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_xsrc_market"),
        CheckConstraint("data_domain IN ('STOCK_DAILY','ADJUST_FACTOR',"
                        "'CORPORATE_ACTION','FUND_NAV','FUND_PROFILE',"
                        "'ETF_DAILY','INDEX_DAILY','COMMODITY','UNKNOWN')",
                        name="ck_q2_xsrc_domain"),
        CheckConstraint("comparison_scope IN ('CURRENT','HISTORICAL_PIT')",
                        name="ck_q2_xsrc_scope"),
        CheckConstraint("independence_status IN ('INDEPENDENT_EVIDENCED',"
                        "'SAME_UPSTREAM','UNKNOWN')",
                        name="ck_q2_xsrc_independence"),
        CheckConstraint("comparability_status IN ('COMPARABLE',"
                        "'NOT_COMPARABLE','UNKNOWN')",
                        name="ck_q2_xsrc_comparability"),
        CheckConstraint("result_status IN ('PENDING_VERIFICATION',"
                        "'VERIFIED_CURRENT','VERIFIED_HISTORICAL_PIT',"
                        "'CONFLICTED','UNRESOLVED','SUPERSEDED')",
                        name="ck_q2_xsrc_result"),
        CheckConstraint("NOT formal_research_eligible",
                        name="ck_q2_xsrc_never_formal"),
        CheckConstraint("source_count >= 1",
                        name="ck_q2_xsrc_source_count"),
        CheckConstraint("independent_source_count IS NULL OR "
                        "(independent_source_count >= 0 AND "
                        "independent_source_count <= source_count)",
                        name="ck_q2_xsrc_indep_count"),
        CheckConstraint("selected_candidate_source IS NULL OR "
                        "(selection_basis IS NOT NULL AND "
                        "selection_scope IS NOT NULL)",
                        name="ck_q2_xsrc_selection_basis"),
        CheckConstraint("result_status NOT IN ('VERIFIED_CURRENT',"
                        "'VERIFIED_HISTORICAL_PIT') OR "
                        "(independence_status = 'INDEPENDENT_EVIDENCED' AND "
                        "comparability_status = 'COMPARABLE')",
                        name="ck_q2_xsrc_verified_gate"),
        Index("ix_q2_xsrc_pit", "security_id", "data_domain",
              "verification_cutoff"),
        Index("ix_q2_xsrc_avail", "security_id", "available_at"),
        Index("ix_q2_xsrc_logical", "logical_key", "result_status"),
    )


class Quant2ConflictGovernanceVersion(Base):
    """Append-only conflict-governance actions (D02-B05).

    Handling history for one cross-source evidence row: acknowledgement,
    candidate selection (with basis + scope, originals retained),
    resolution or confirmed-unresolved. Actions carry their own
    available_at, so an old cutoff never sees later handling; no action
    deletes or rewrites the evidence or the source records."""
    __tablename__ = "quant2_conflict_governance_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    evidence_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(String(60), nullable=False)
    selected_candidate_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    selected_candidate_record_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_action_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("security_id = market || ':' || code",
                        name="ck_q2_conflict_gov_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ','HK','US')",
                        name="ck_q2_conflict_gov_market"),
        CheckConstraint("action IN ('OPEN','ACKNOWLEDGED',"
                        "'SELECTED_CANDIDATE','RESOLVED_WITH_BASIS',"
                        "'UNRESOLVED_CONFIRMED','SUPERSEDED','REOPENED')",
                        name="ck_q2_conflict_gov_action"),
        CheckConstraint("action <> 'SELECTED_CANDIDATE' OR "
                        "selected_candidate_source IS NOT NULL",
                        name="ck_q2_conflict_gov_selection"),
        Index("ix_q2_conflict_gov_pit", "evidence_id", "available_at"),
        Index("ix_q2_conflict_gov_security", "security_id", "available_at"),
    )


# --- D02-B06 data-quality governance (additive) ---
class Quant2QualityRuleVersion(Base):
    """Versioned quality-rule/threshold config. Issues themselves reuse
    quant2_data_quality (A02 F.1); this table only versions the rules."""
    __tablename__ = "quant2_quality_rule_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    rule_version: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    data_domain: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("rule_version", "data_domain", name="uq_q2_quality_rule_domain"),
        CheckConstraint("length(config_hash) = 64", name="ck_q2_quality_rule_hash"),
        Index("ix_q2_quality_rule_pit", "data_domain", "available_at"),
    )


class Quant2QualityRun(Base):
    """One idempotent quality-check execution at a historical cutoff.
    available_at = executed_at: later runs never rewrite old cutoffs."""
    __tablename__ = "quant2_quality_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    data_domain: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    rule_version: Mapped[str] = mapped_column(String(60), nullable=False)
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("data_domain", "rule_version", "cutoff", "input_hash",
                         name="uq_q2_quality_run_idempotent"),
        CheckConstraint("status IN ('PASS','WARNING','FAIL','BLOCKED')",
                        name="ck_q2_quality_run_status"),
        CheckConstraint("available_at = executed_at", name="ck_q2_quality_run_avail"),
        Index("ix_q2_quality_run_pit", "data_domain", "cutoff", "available_at"),
    )


class Quant2QualityAdjudication(Base):
    """Append-only manual adjudication of a quality issue. Never edits
    raw data and can never grant formal-research eligibility."""
    __tablename__ = "quant2_quality_adjudications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    issue_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    formal_research_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_adjudication_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    adjudication_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        CheckConstraint("decision IN ('ACKNOWLEDGED','CONFIRMED_ISSUE',"
                        "'EXPLAINED_MISSING','QUARANTINE_CONFIRMED',"
                        "'UNRESOLVED_CONFIRMED','SUPERSEDED')",
                        name="ck_q2_quality_adj_decision"),
        CheckConstraint("formal_research_eligible = false",
                        name="ck_q2_quality_adj_never_formal"),
        Index("ix_q2_quality_adj_pit", "issue_id", "available_at"),
    )


# --- C04 historical PIT first-observation registry (additive) ---
class Quant2ObservationLog(Base):
    """Append-only first-observation registry (C04).

    first_observed_at is the trusted server clock at registration;
    claimed published/available times are stored separately and
    never backfill it. Effective availability is never earlier
    than first_observed_at. Same (domain, entity, hash) re-observed
    is idempotent: the original row (and its earlier
    first_observed_at) stands.
    """
    __tablename__ = "quant2_observation_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    domain: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(120), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prev_observation_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant2_observation_log.id", ondelete="RESTRICT"), nullable=True)
    change_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    diff_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("domain", "entity_key", "content_hash", name="uq_q2_obs_domain_entity_hash"),
        Index("ix_q2_obs_pit", "domain", "entity_key", "first_observed_at"),
        Index("ix_quant2_observation_log_prev", "prev_observation_id"),
        CheckConstraint("domain IN ('fund_nav','calendar','fund_policy','fund_profile','holdings','news','index','etf','stock','corporate_action','other')", name="ck_q2_obs_domain"),
        CheckConstraint("length(content_hash) = 64", name="ck_q2_obs_hash"),
        CheckConstraint("length(trim(entity_key)) > 0", name="ck_q2_obs_entity"),
        CheckConstraint("length(trim(source)) > 0", name="ck_q2_obs_source"),
        CheckConstraint("change_kind IN ('NEW','CHANGED')", name="ck_q2_obs_change_kind"),
        CheckConstraint("claimed_available_at IS NULL OR claimed_available_at <= first_observed_at", name="ck_q2_obs_claimed_not_future"),
    )


# --- S09 simulated holdings ledger (physically isolated sim_* tables) ---
class SimAccount(Base):
    """Simulated account. Never references real holdings/ledger tables."""
    __tablename__ = "sim_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_sim_accounts_owner_user"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    initial_cash_cny: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        Index("ix_sim_accounts_owner", "owner_user_id"),
        CheckConstraint("initial_cash_cny > 0", name="ck_sim_account_cash"),
        CheckConstraint("length(trim(name)) > 0", name="ck_sim_account_name"),
    )


class SimOrder(Base):
    """Simulated subscribe/redeem order; timing fields mirror OrderTiming.
    Formal simulated holdings derive ONLY from confirmed orders."""
    __tablename__ = "sim_orders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    account_id: Mapped[str] = mapped_column(
        ForeignKey("sim_accounts.id", ondelete="RESTRICT"), nullable=False)
    fund_code: Mapped[str] = mapped_column(String(6), nullable=False)
    order_type: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    shares: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    fee_cny: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    fee_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, default=Decimal("0"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    nav_date: Mapped[date] = mapped_column(Date, nullable=False)
    confirm_date: Mapped[date] = mapped_column(Date, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cash_arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    calendar_basis: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        Index("ix_sim_orders_account", "account_id"),
        Index("ix_sim_orders_account_status", "account_id", "status"),
        CheckConstraint("order_type IN ('subscribe','redeem')", name="ck_sim_order_type"),
        CheckConstraint("status IN ('pending','confirmed','cash_arrived')", name="ck_sim_order_status"),
        CheckConstraint("length(fund_code) = 6", name="ck_sim_order_code"),
        CheckConstraint("fee_cny >= 0 AND fee_rate >= 0", name="ck_sim_order_fee"),
        CheckConstraint("(order_type = 'subscribe' AND amount_cny > 0) OR (order_type = 'redeem' AND shares > 0)", name="ck_sim_order_amount"),
        CheckConstraint("nav IS NULL OR nav > 0", name="ck_sim_order_nav"),
        CheckConstraint("confirm_date > trade_date", name="ck_sim_order_t1"),
    )


# --- C07 industry classification / historical constituents ---
class Quant2IndustryClassification(Base):
    """Versioned industry classification scheme registration (C07).

    available_at NULL = D-grade, never PIT-visible. A current
    snapshot must never be backfilled as historical constituents;
    historical claims require HISTORICAL_EVIDENCE + evidence_ref.
    """
    __tablename__ = "quant2_industry_classifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    scheme: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    basis: Mapped[str] = mapped_column(String(24), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("scheme", "version", name="uq_q2_ind_class_scheme_version"),
        Index("ix_q2_ind_class_pit", "scheme", "available_at"),
        CheckConstraint("basis IN ('HISTORICAL_EVIDENCE','CURRENT_SNAPSHOT')", name="ck_q2_ind_class_basis"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_q2_ind_class_effective"),
        CheckConstraint("length(trim(scheme)) > 0 AND length(trim(version)) > 0 AND length(trim(source)) > 0", name="ck_q2_ind_class_identity"),
        CheckConstraint("raw_payload_hash IS NULL OR length(raw_payload_hash) = 64", name="ck_q2_ind_class_hash"),
        CheckConstraint("basis <> 'HISTORICAL_EVIDENCE' OR (evidence_ref IS NOT NULL AND length(trim(evidence_ref)) > 0)", name="ck_q2_ind_class_hist_evidence"),
        CheckConstraint("available_at >= first_observed_at AND (claimed_available_at IS NULL OR claimed_available_at <= available_at)", name="ck_q2_ind_class_trusted_clock"),
    )


class Quant2IndustryConstituent(Base):
    """One security's industry membership under a classification
    version, with its own effective interval and available_at."""
    __tablename__ = "quant2_industry_constituents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    classification_id: Mapped[str] = mapped_column(
        ForeignKey("quant2_industry_classifications.id", ondelete="RESTRICT"), nullable=False)
    industry_code: Mapped[str] = mapped_column(String(40), nullable=False)
    security_id: Mapped[str] = mapped_column(String(40), nullable=False)
    weight: Mapped[Decimal | None] = mapped_column(Numeric(12, 8), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("classification_id", "industry_code", "security_id", "effective_from",
                         name="uq_q2_ind_constituent"),
        Index("ix_q2_ind_constituent_pit", "classification_id", "industry_code", "available_at"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_q2_ind_const_effective"),
        CheckConstraint("weight IS NULL OR (weight >= 0 AND weight <= 1)", name="ck_q2_ind_const_weight"),
        CheckConstraint("length(trim(industry_code)) > 0 AND length(trim(security_id)) > 0", name="ck_q2_ind_const_identity"),
        CheckConstraint("available_at >= first_observed_at AND (claimed_available_at IS NULL OR claimed_available_at <= available_at)", name="ck_q2_ind_const_trusted_clock"),
    )


# --- C08 commodity contract / rollover governance ---
class Quant2CommodityContract(Base):
    """Registered commodity futures contract (C08). No registered
    contract = explicit MISSING, never inferred from product names."""
    __tablename__ = "quant2_commodity_contracts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)
    product_code: Mapped[str] = mapped_column(String(20), nullable=False)
    contract_code: Mapped[str] = mapped_column(String(30), nullable=False)
    delivery_month: Mapped[str] = mapped_column(String(7), nullable=False)
    listed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_trade_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    night_session: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("exchange", "contract_code", name="uq_q2_cmdty_contract"),
        UniqueConstraint("exchange", "contract_code", "product_code", name="uq_q2_cmdty_contract_product"),
        Index("ix_q2_cmdty_contract_product", "exchange", "product_code", "available_at"),
        CheckConstraint("length(delivery_month) = 7 AND substr(delivery_month, 5, 1) = '-' AND substr(delivery_month, 6, 2) BETWEEN '01' AND '12'", name="ck_q2_cmdty_delivery_month"),
        CheckConstraint("available_at >= first_observed_at AND (claimed_available_at IS NULL OR claimed_available_at <= available_at)", name="ck_q2_cmdty_contract_trusted_clock"),
        CheckConstraint("last_trade_date IS NULL OR listed_date IS NULL OR last_trade_date >= listed_date", name="ck_q2_cmdty_dates"),
        CheckConstraint("length(trim(exchange)) > 0 AND length(trim(product_code)) > 0 AND length(trim(contract_code)) > 0 AND length(trim(source)) > 0", name="ck_q2_cmdty_identity"),
    )


class Quant2CommodityRollover(Base):
    """Main-contract rollover evidence (C08). Rollover without
    evidence_ref is refused; no evidence = BLOCKED, never guessed
    from volume/open-interest heuristics at query time."""
    __tablename__ = "quant2_commodity_rollovers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)
    product_code: Mapped[str] = mapped_column(String(20), nullable=False)
    from_contract: Mapped[str] = mapped_column(String(30), nullable=False)
    to_contract: Mapped[str] = mapped_column(String(30), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    rule: Mapped[str] = mapped_column(String(200), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("exchange", "product_code", "effective_date", name="uq_q2_cmdty_rollover"),
        Index("ix_q2_cmdty_rollover_pit", "exchange", "product_code", "available_at"),
        CheckConstraint("from_contract <> to_contract", name="ck_q2_cmdty_rollover_change"),
        CheckConstraint("length(trim(evidence_ref)) > 0 AND length(trim(rule)) > 0", name="ck_q2_cmdty_rollover_evidence"),
        CheckConstraint("available_at >= first_observed_at AND (claimed_available_at IS NULL OR claimed_available_at <= available_at)", name="ck_q2_cmdty_rollover_trusted_clock"),
        ForeignKeyConstraint(["exchange", "from_contract", "product_code"], ["quant2_commodity_contracts.exchange", "quant2_commodity_contracts.contract_code", "quant2_commodity_contracts.product_code"], name="fk_q2_cmdty_rollover_from", ondelete="RESTRICT"),
        ForeignKeyConstraint(["exchange", "to_contract", "product_code"], ["quant2_commodity_contracts.exchange", "quant2_commodity_contracts.contract_code", "quant2_commodity_contracts.product_code"], name="fk_q2_cmdty_rollover_to", ondelete="RESTRICT"),
    )


# --- C06 corporate-action official-original evidence binding ---
class Quant2CorpActionEvidenceBinding(Base):
    """Append-only binding of one corporate-action event version to
    one piece of announcement evidence (C06).

    Payload fields are immutable after registration (a correction is
    a new revision row chained via revision_of_id, A->B->A retained);
    the only in-place transition is the review state machine
    PENDING -> VERIFIED/REJECTED by a reviewer distinct from the
    submitter. available_at is NULL until VERIFIED, then
    max(first_observed_at, reviewed_at) with first_observed_at from
    the trusted server clock only. admissible / formal eligibility
    are CHECK-locked false: this layer never grants D01-style
    authority admission, and transcription / third-party evidence
    can never become official-source-bound by review."""
    __tablename__ = "quant2_corp_action_evidence_bindings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    binding_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    revision_of_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant2_corp_action_evidence_bindings.id", ondelete="RESTRICT"), nullable=True, index=True)
    corp_action_version_id: Mapped[str] = mapped_column(
        ForeignKey("quant2_corporate_action_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    security_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    event_source_record_id: Mapped[str] = mapped_column(String(240), nullable=False)
    event_raw_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    institution_code: Mapped[str] = mapped_column(String(20), nullable=False)
    institution_name: Mapped[str] = mapped_column(String(120), nullable=False)
    announcement_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_host: Mapped[str] = mapped_column(String(255), nullable=False)
    original_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    original_byte_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bytes_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    official_source_bound: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_evidence: Mapped[str | None] = mapped_column(String(500), nullable=True)
    claimed_first_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(120), nullable=False)
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    admissible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    formal_research_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("binding_key", "version_seq", name="uq_q2_ca_ev_binding_seq"),
        Index("ix_q2_ca_ev_pit", "security_id", "review_status", "available_at"),
        CheckConstraint("security_id = market || ':' || code", name="ck_q2_ca_ev_identity"),
        CheckConstraint("market IN ('CN_SH','CN_SZ','CN_BJ')", name="ck_q2_ca_ev_market"),
        CheckConstraint("evidence_type IN ('ORIGINAL_DOCUMENT','STRUCTURED_TRANSCRIPTION','DYNAMIC_PAGE_SNAPSHOT','THIRD_PARTY_REFERENCE')", name="ck_q2_ca_ev_type"),
        CheckConstraint("review_status IN ('PENDING','VERIFIED','REJECTED')", name="ck_q2_ca_ev_review_status"),
        CheckConstraint("length(original_sha256) = 64 AND length(payload_hash) = 64 AND length(binding_key) = 64", name="ck_q2_ca_ev_hash_len"),
        CheckConstraint("NOT admissible AND NOT formal_research_eligible", name="ck_q2_ca_ev_never_admissible"),
        CheckConstraint("NOT official_source_bound OR evidence_type IN ('ORIGINAL_DOCUMENT','DYNAMIC_PAGE_SNAPSHOT')", name="ck_q2_ca_ev_official_type"),
        CheckConstraint("evidence_type <> 'ORIGINAL_DOCUMENT' OR (announcement_no IS NOT NULL AND length(trim(announcement_no)) > 0)", name="ck_q2_ca_ev_original_notice"),
        CheckConstraint("evidence_type <> 'DYNAMIC_PAGE_SNAPSHOT' OR published_at IS NULL", name="ck_q2_ca_ev_dynamic_no_published"),
        CheckConstraint("published_at IS NULL OR (published_evidence IS NOT NULL AND length(trim(published_evidence)) > 0)", name="ck_q2_ca_ev_published_evidence"),
        CheckConstraint("(review_status = 'PENDING' AND reviewed_by IS NULL AND reviewed_at IS NULL AND available_at IS NULL) OR (review_status = 'REJECTED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND available_at IS NULL) OR (review_status = 'VERIFIED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND available_at IS NOT NULL AND available_at >= first_observed_at AND available_at >= reviewed_at)", name="ck_q2_ca_ev_review_available"),
        CheckConstraint("reviewed_by IS NULL OR reviewed_by <> submitted_by", name="ck_q2_ca_ev_reviewer_separation"),
        CheckConstraint("published_at IS NULL OR published_at <= first_observed_at", name="ck_q2_ca_ev_published_le_observed"),
        CheckConstraint("claimed_first_observed_at IS NULL OR claimed_first_observed_at <= first_observed_at", name="ck_q2_ca_ev_claimed_le_observed"),
        CheckConstraint("original_byte_length IS NULL OR original_byte_length > 0", name="ck_q2_ca_ev_byte_length"),
        CheckConstraint("version_seq >= 1", name="ck_q2_ca_ev_version_seq"),
    )


# --- C09 coverage-expansion sample planning ---
class Quant2CoverageExpansionPlan(Base):
    """Append-only coverage-expansion sample plan (C09).

    A plan is a deterministic, stratified selection of candidate
    subjects from the archive snapshot at creation time, with batch /
    daily-quota scheduling arithmetic. It is planning only:
    collection_authorized and formal_research_eligible are
    CHECK-locked false -- executing collection (first real NAV sync
    scope) still needs separate owner approval, and a selected
    candidate subject is never a verified independent subject without
    subject_id evidence. The archive denominator stays UNKNOWN (no
    historical liquidation universe source), so survivorship is
    never resolved by a plan. Corrections are new revisions chained
    via revision_of_id (A->B->A retained); identical re-creation
    against the latest revision is idempotent.
    """
    __tablename__ = "quant2_coverage_expansion_plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    plan_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    revision_of_id: Mapped[str | None] = mapped_column(
        ForeignKey("quant2_coverage_expansion_plans.id", ondelete="RESTRICT"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    selection_rule_version: Mapped[str] = mapped_column(String(60), nullable=False)
    seed: Mapped[str] = mapped_column(String(120), nullable=False)
    targets: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_quota_subjects: Mapped[int] = mapped_column(Integer, nullable=False)
    min_interval_seconds: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    min_nav_points: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    denominator_status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNKNOWN")
    survivorship_status: Mapped[str] = mapped_column(String(40), nullable=False)
    archive_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    member_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collection_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    formal_research_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("plan_key", "version_seq", name="uq_q2_cov_plan_seq"),
        Index("ix_q2_cov_plan_status", "status", "first_observed_at"),
        CheckConstraint("source = 'akshare'", name="ck_q2_cov_plan_source"),
        CheckConstraint("status IN ('TARGET_SELECTED_CANDIDATE','INSUFFICIENT_UNIVERSE')", name="ck_q2_cov_plan_status"),
        CheckConstraint("denominator_status = 'UNKNOWN'", name="ck_q2_cov_plan_denominator"),
        CheckConstraint("survivorship_status = 'SURVIVORSHIP_BIAS_UNRESOLVED'", name="ck_q2_cov_plan_survivorship"),
        CheckConstraint("batch_size BETWEEN 1 AND 20", name="ck_q2_cov_plan_batch"),
        CheckConstraint("daily_quota_subjects BETWEEN 1 AND 200", name="ck_q2_cov_plan_daily"),
        CheckConstraint("batch_size <= daily_quota_subjects", name="ck_q2_cov_plan_batch_le_daily"),
        CheckConstraint("min_interval_seconds >= 1", name="ck_q2_cov_plan_interval"),
        CheckConstraint("min_nav_points >= 252", name="ck_q2_cov_plan_min_points"),
        CheckConstraint("member_count >= 0 AND version_seq >= 1", name="ck_q2_cov_plan_counts"),
        CheckConstraint("length(plan_key) = 64 AND length(payload_hash) = 64 AND length(archive_snapshot_hash) = 64", name="ck_q2_cov_plan_hash_len"),
        CheckConstraint("NOT collection_authorized AND NOT formal_research_eligible", name="ck_q2_cov_plan_never_authorized"),
        CheckConstraint("length(trim(name)) > 0 AND length(trim(seed)) > 0 AND length(trim(created_by)) > 0", name="ck_q2_cov_plan_identity"),
    )


class Quant2CoverageSampleMember(Base):
    """One selected candidate subject in a C09 plan.

    subject_key is the auditable identity only (subject_id evidence
    when present, else the fund code itself -- share classes are
    never merged by name inference, mirroring D02-A coverage).
    verified_independent is true only with subject_id evidence.
    Batch/day assignment is scheduling arithmetic under the plan
    quota; member status is CHECK-locked PLANNED_NOT_AUTHORIZED so
    a member row can never read as collected or authorised.
    """
    __tablename__ = "quant2_coverage_sample_members"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("quant2_coverage_expansion_plans.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_key: Mapped[str] = mapped_column(String(240), nullable=False)
    fund_code: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    lifecycle_status: Mapped[str] = mapped_column(String(24), nullable=False)
    verified_independent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fee_status: Mapped[str] = mapped_column(String(16), nullable=False)
    legacy_nav_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    selection_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    category_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_no: Mapped[int] = mapped_column(Integer, nullable=False)
    day_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PLANNED_NOT_AUTHORIZED")
    member_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__ = (
        UniqueConstraint("plan_id", "subject_key", name="uq_q2_cov_member_subject"),
        UniqueConstraint("plan_id", "selection_rank", name="uq_q2_cov_member_rank"),
        Index("ix_q2_cov_member_plan_cat", "plan_id", "category", "category_rank"),
        CheckConstraint("category IN ('EQUITY','MIXED','BOND','INDEX','ETF','ETF_LINK','QDII','MONEY_MARKET','FOF','COMMODITY','OTHER')", name="ck_q2_cov_member_category"),
        CheckConstraint("lifecycle_status IN ('ACTIVE','LIQUIDATED','MERGED','UNKNOWN')", name="ck_q2_cov_member_lifecycle"),
        CheckConstraint("fee_status IN ('COMPLETE','INCOMPLETE','UNKNOWN')", name="ck_q2_cov_member_fee"),
        CheckConstraint("status = 'PLANNED_NOT_AUTHORIZED'", name="ck_q2_cov_member_status"),
        CheckConstraint("length(fund_code) = 6", name="ck_q2_cov_member_code"),
        CheckConstraint("legacy_nav_points >= 0 AND selection_rank >= 0 AND category_rank >= 0 AND batch_no >= 0 AND day_offset >= 0", name="ck_q2_cov_member_counts"),
        CheckConstraint("length(member_hash) = 64", name="ck_q2_cov_member_hash_len"),
        CheckConstraint("NOT verified_independent OR subject_key LIKE 'subject:%'", name="ck_q2_cov_member_verified_evidence"),
    )
