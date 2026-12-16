"""S02.3 Provider Registry: metadata + health for market/news providers.

Statuses: ACTIVE / DEGRADED / BLOCKED / KEY_REQUIRED / DISABLED.
Keys come from environment only; never stored in DB/Git.
"""
from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Quant2MarketProvider

PROVIDERS = [
    dict(provider_id="akshare", provider_name="AKShare 1.20.81", provider_type="market",
         supported_assets=["fund", "etf", "index", "stock", "industry", "macro", "bond"],
         supported_fields=["fund_profile", "fund_nav", "etf_daily", "index_daily",
                           "stock_daily", "industry_board", "capital_flow", "macro", "bond_yield"],
         authentication_type="none", rate_limit="self-imposed interval + daily caps",
         detail={"license": "personal research only; no redistribution",
                 "note": "eastmoney push2 endpoints rate-limited upstream at times"}),
    dict(provider_id="baostock", provider_name="Baostock", provider_type="market",
         supported_assets=["stock", "index"],
         supported_fields=["stock_daily", "stock_basic", "trade_dates", "adjust_factor"],
         authentication_type="anonymous_login", rate_limit="sequential queries",
         detail={"license": "free for research; login required by protocol"}),
    dict(provider_id="tushare", provider_name="Tushare", provider_type="market",
         supported_assets=["stock", "index", "etf", "fund", "industry", "financials"],
         supported_fields=["daily", "fund_nav", "index_daily"],
         authentication_type="token_points", rate_limit="points-tier dependent",
         detail={"license": "paid points tiers; not purchased (owner decision)"}),
    dict(provider_id="finnhub", provider_name="Finnhub", provider_type="market+news",
         supported_assets=["us_stock", "etf", "company_news", "market_news"],
         supported_fields=["quote", "company_news", "market_news", "fundamentals"],
         authentication_type="api_key", rate_limit="free tier 60/min (vendor terms)",
         detail={"license": "API key required; not purchased"}),
    dict(provider_id="yfinance", provider_name="yfinance (unofficial)", provider_type="market",
         supported_assets=["global_stock", "index", "etf"],
         supported_fields=["history"],
         authentication_type="none", rate_limit="unofficial, may break/throttle",
         detail={"license": "unofficial Yahoo scrape; delayed; NOT exchange-official realtime"}),
    dict(provider_id="gdelt", provider_name="GDELT DOC 2.0", provider_type="news",
         supported_assets=["global_news", "events"],
         supported_fields=["artlist", "tone", "sourcecountry", "language", "seendate"],
         authentication_type="none", rate_limit="be polite; cache results",
         detail={"license": "open data; cite GDELT; tone stored separately"}),
    dict(provider_id="google_news_rss", provider_name="Google News RSS", provider_type="news",
         supported_assets=["news"],
         supported_fields=["title", "link", "pubDate", "source"],
         authentication_type="none", rate_limit="RSS polling; cache",
         detail={"license": "headline/link/summary only; no full-text redistribution"}),
    dict(provider_id="rsshub", provider_name="RSSHub", provider_type="news",
         supported_assets=["news"],
         supported_fields=["title", "link", "pubDate", "description"],
         authentication_type="none_or_self_hosted", rate_limit="public instance limits apply",
         detail={"license": "route-dependent; self-host recommended for stability"}),
    dict(provider_id="newsapi", provider_name="NewsAPI", provider_type="news",
         supported_assets=["news"], supported_fields=["headlines", "everything"],
         authentication_type="api_key", rate_limit="free dev tier limited",
         detail={"license": "key required; production use paid; not purchased"}),
    dict(provider_id="newsdata", provider_name="NewsData.io", provider_type="news",
         supported_assets=["news"], supported_fields=["latest", "archive"],
         authentication_type="api_key", rate_limit="free tier credits",
         detail={"license": "key required; not purchased"}),
    dict(provider_id="aktools", provider_name="AKTools", provider_type="market",
         supported_assets=["akshare_http"], supported_fields=["http_wrapper"],
         authentication_type="self_hosted", rate_limit="n/a",
         detail={"license": "not adopted: existing FastAPI already unifies API surface"}),
]

def _key_status(pid: str) -> tuple[str, str]:
    """(api_key_status, availability_status) from settings only."""
    if pid == "akshare":
        return "not_required", ("ACTIVE" if settings.akshare_enabled else "DISABLED")
    if pid == "tushare":
        if not settings.tushare_token:
            return "missing", "KEY_REQUIRED"
        return "configured", ("ACTIVE" if settings.tushare_enabled else "DISABLED")
    if pid == "finnhub":
        if not settings.finnhub_api_key:
            return "missing", "KEY_REQUIRED"
        return "configured", ("ACTIVE" if settings.finnhub_enabled else "DISABLED")
    if pid == "newsapi":
        return ("configured", "ACTIVE") if settings.newsapi_api_key else ("missing", "KEY_REQUIRED")
    if pid == "newsdata":
        return ("configured", "ACTIVE") if settings.newsdata_api_key else ("missing", "KEY_REQUIRED")
    if pid == "aktools":
        return "not_required", "DISABLED"
    if pid in ("gdelt", "google_news_rss", "rsshub", "baostock"):
        return "not_required", ("ACTIVE" if settings.news_enabled or pid == "baostock" and settings.quant2_enabled else "DISABLED")
    return "not_required", "DISABLED"

def sync_registry(db: Session) -> list[Quant2MarketProvider]:
    rows = []
    for spec in PROVIDERS:
        row = db.get(Quant2MarketProvider, spec["provider_id"])
        if row is None:
            row = Quant2MarketProvider(**spec)
            db.add(row)
        key_status, avail = _key_status(spec["provider_id"])
        row.api_key_status = key_status
        # Preserve BLOCKED/DEGRADED learned from real failures unless disabled/key.
        if avail in ("DISABLED", "KEY_REQUIRED") or row.availability_status not in ("BLOCKED", "DEGRADED"):
            row.availability_status = avail
        row.updated_at = datetime.now(timezone.utc)
        rows.append(row)
    db.commit()
    return rows

def record_result(db: Session, provider_id: str, ok: bool, error: str | None = None,
                  rate_limited: bool = False, data_at: datetime | None = None):
    sync_registry(db)
    row = db.get(Quant2MarketProvider, provider_id)
    if row is None:
        return
    now = datetime.now(timezone.utc)
    row.request_count += 1
    if ok:
        row.last_success_at = now
        row.last_data_at = data_at or now
        if row.availability_status in ("BLOCKED", "DEGRADED"):
            row.availability_status = "ACTIVE"
    else:
        row.error_count += 1
        row.last_failure_at = now
        row.last_error = (error or "")[:2000]
        if rate_limited:
            row.rate_limited_count += 1
            row.availability_status = "BLOCKED"
        elif row.availability_status == "ACTIVE":
            row.availability_status = "DEGRADED"
    row.updated_at = now
    db.commit()

def provider_out(r: Quant2MarketProvider) -> dict:
    f = lambda v: v.isoformat() if v else None
    return {"provider_id": r.provider_id, "provider_name": r.provider_name,
            "provider_type": r.provider_type, "supported_assets": r.supported_assets,
            "supported_fields": r.supported_fields, "authentication_type": r.authentication_type,
            "api_key_status": r.api_key_status, "rate_limit": r.rate_limit,
            "timeout_seconds": r.timeout_seconds, "retry_policy": r.retry_policy,
            "availability_status": r.availability_status, "data_quality": r.data_quality,
            "request_count": r.request_count, "error_count": r.error_count,
            "rate_limited_count": r.rate_limited_count,
            "last_success_at": f(r.last_success_at), "last_failure_at": f(r.last_failure_at),
            "last_data_at": f(r.last_data_at), "last_error": r.last_error, "detail": r.detail}
