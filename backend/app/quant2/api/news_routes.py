"""S02.3 financial data & news center API (/api/v1/quant2/...).
QUANT2_ENABLED=false (default) -> 404 like other quant2 routes.
Collection additionally requires NEWS_ENABLED=true. Research layer only:
news sentiment never feeds scoring/signals (S02.4 validates increment).
"""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import (Quant2Etf, Quant2Fund, Quant2FundHolding, Quant2Index,
                        Quant2MarketProvider, Quant2NewsEntityLink,
                        Quant2NewsEvent, Quant2NewsFetchRun, Quant2NewsItem,
                        Quant2NewsFundImpact, Quant2NewsSentiment, Quant2NewsSource,
                        Quant2StockDaily, User)
from ..providers.akshare_provider import AkshareProvider
from ..providers.baostock_provider import BaostockProvider
from ..providers.base import ProviderUnavailable, UnsupportedCapability
from ..providers.news_providers import (FinnhubNewsProvider, GdeltProvider,
                                        GoogleNewsRssProvider, RssHubProvider)
from ..providers.registry import provider_out, record_result, sync_registry
from ..security_identity import normalize_security
from ..services import news_service, time_engine
from ..services.news_fetch_queue import GLOBAL_QUEUE

def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")

router = APIRouter(tags=["quant2-news"], dependencies=[Depends(require_quant2_enabled)])
iso = lambda v: v.isoformat() if v else None
dec = lambda v: float(v) if v is not None else None

# ---------------- providers / market ----------------
@router.get("/quant2/data/providers")
def providers(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"items": [provider_out(r) for r in sync_registry(db)],
            "news_enabled": settings.news_enabled, "news_scheduler_enabled": settings.news_scheduler_enabled,
            "finnhub_enabled": settings.finnhub_enabled, "news_llm_enabled": settings.news_llm_enabled}

@router.get("/quant2/data/providers/health")
def providers_health(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = sync_registry(db)
    return {"items": [{"provider_id": r.provider_id, "availability_status": r.availability_status,
                       "api_key_status": r.api_key_status, "request_count": r.request_count,
                       "error_count": r.error_count, "rate_limited_count": r.rate_limited_count,
                       "last_success_at": iso(r.last_success_at), "last_failure_at": iso(r.last_failure_at),
                       "last_data_at": iso(r.last_data_at), "last_error": r.last_error} for r in rows]}

@router.get("/quant2/data/providers/capabilities")
def providers_capabilities(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"items": [{"provider_id": r.provider_id, "supported_assets": r.supported_assets,
                       "supported_fields": r.supported_fields,
                       "availability_status": r.availability_status} for r in sync_registry(db)]}

@router.get("/quant2/data/providers/{provider_id}")
def provider_detail(provider_id: str, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    sync_registry(db)
    row = db.get(Quant2MarketProvider, provider_id)
    if row is None:
        raise HTTPException(404, "provider not found")
    return provider_out(row)

@router.get("/quant2/market/stocks")
def market_stocks(symbol: str = "", limit: int = Query(100, ge=1, le=500),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Quant2StockDaily).order_by(Quant2StockDaily.trade_date.desc()).limit(limit)
    if symbol:
        stmt = stmt.where(Quant2StockDaily.symbol == symbol.zfill(6))
    rows = list(db.scalars(stmt))
    return {"items": [{"symbol": r.symbol, "trade_date": r.trade_date.isoformat(),
                       "open": dec(r.open), "high": dec(r.high), "low": dec(r.low),
                       "close": dec(r.close), "volume": dec(r.volume),
                       "amount_cny": dec(r.amount_cny), "adjust": r.adjust, "source": r.source,
                       "fetched_at": iso(r.fetched_at), "quality_status": r.quality_status}
                      for r in rows],
            "total": db.scalar(select(func.count()).select_from(Quant2StockDaily))}

@router.get("/quant2/market/etfs")
def market_etfs(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    rows = list(db.scalars(select(Quant2Etf).limit(limit)))
    return {"items": [{"code": r.code, "name": r.name, "latest_price": dec(r.latest_price),
                       "tracking_index": r.tracking_index, "source": r.source,
                       "fetched_at": iso(r.fetched_at), "quality_status": r.quality_status} for r in rows],
            "total": db.scalar(select(func.count()).select_from(Quant2Etf))}

@router.get("/quant2/market/indices")
def market_indices(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    rows = list(db.scalars(select(Quant2Index).limit(limit)))
    return {"items": [{"code": r.code, "name": r.name, "source": r.source,
                       "fetched_at": iso(r.fetched_at)} for r in rows],
            "total": db.scalar(select(func.count()).select_from(Quant2Index))}

@router.get("/quant2/market/industries")
def market_industries(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    counts = dict(db.execute(select(Quant2NewsEntityLink.entity_id, func.count())
                             .where(Quant2NewsEntityLink.entity_type == "industry")
                             .group_by(Quant2NewsEntityLink.entity_id)).all())
    return {"items": [{"industry": k, "aliases": v, "news_links": counts.get(k, 0)}
                      for k, v in news_service.INDUSTRIES.items()],
            "taxonomy": "single internal taxonomy; UNKNOWN when no evidence"}

@router.get("/quant2/market/macro")
def market_macro(indicator: str = "gdp", db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    if not settings.akshare_enabled:
        return {"status": "DISABLED", "detail": "AKSHARE_ENABLED=false", "items": []}
    try:
        items = AkshareProvider().get_macro(indicator)
        record_result(db, "akshare", True)
        return {"status": "ACTIVE", "source": "akshare", "indicator": indicator, "items": items}
    except Exception as e:
        record_result(db, "akshare", False, str(e))
        return {"status": "BLOCKED", "source": "akshare", "error": str(e)[:500], "items": []}

class CrossCheckIn(BaseModel):
    symbol: str = Field(pattern=r"^\d{6}$")
    days: int = Field(40, ge=5, le=180)

@router.post("/quant2/market/cross-check")
def market_cross_check(body: CrossCheckIn, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user), _=Depends(require_csrf)):
    """AKShare vs Baostock same-symbol daily bars; conflicts flagged, never merged."""
    end = date.today(); start = end - timedelta(days=body.days)
    results, errors = {}, {}
    if settings.akshare_enabled:
        try:
            results["akshare"] = AkshareProvider().get_stock_daily(body.symbol, start, end, adjust="")
            record_result(db, "akshare", True)
        except Exception as e:
            errors["akshare"] = str(e)[:500]; record_result(db, "akshare", False, str(e))
    else:
        errors["akshare"] = "AKSHARE_ENABLED=false"
    try:
        results["baostock"] = BaostockProvider().get_stock_daily(body.symbol, start, end, adjust="none")
        record_result(db, "baostock", True)
    except Exception as e:
        errors["baostock"] = str(e)[:500]; record_result(db, "baostock", False, str(e))
    for src, bars in results.items():
        for b in bars:
            exists = db.scalar(select(Quant2StockDaily).where(
                Quant2StockDaily.symbol == b.code, Quant2StockDaily.trade_date == b.trade_date,
                Quant2StockDaily.source == src, Quant2StockDaily.adjust == "none"))
            if exists is None:
                db.add(Quant2StockDaily(symbol=b.code, trade_date=b.trade_date, open=b.open,
                                        high=b.high, low=b.low, close=b.close, volume=b.volume,
                                        amount_cny=b.amount_cny, adjust="none", source=src,
                                        quality_status="PASS"))
    db.commit()
    diffs = []
    if "akshare" in results and "baostock" in results:
        a = {b.trade_date: b for b in results["akshare"]}
        for b in results["baostock"]:
            x = a.get(b.trade_date)
            if x and x.close and b.close and abs(float(x.close) - float(b.close)) > 0.011:
                diffs.append({"trade_date": b.trade_date.isoformat(),
                              "akshare_close": float(x.close), "baostock_close": float(b.close),
                              "status": "DATA_SOURCE_CONFLICT"})
    return {"symbol": body.symbol, "counts": {k: len(v) for k, v in results.items()},
            "errors": errors, "conflicts": diffs,
            "adjust_note": "both unadjusted (akshare adjust='' / baostock adjustflag=3); volume units may differ by source"}

# ---------------- news ----------------
def _item_out(db: Session, r: Quant2NewsItem) -> dict:
    sent = db.scalar(select(Quant2NewsSentiment).where(
        Quant2NewsSentiment.news_id == r.id, Quant2NewsSentiment.scope == "overall"))
    events = list(db.scalars(select(Quant2NewsEvent.event_type).where(
        Quant2NewsEvent.news_id == r.id)))
    links = list(db.scalars(select(Quant2NewsEntityLink).where(
        Quant2NewsEntityLink.news_id == r.id)))
    return {"news_id": r.id, "source_id": r.source_id, "external_id": r.external_id,
            "title": r.title, "summary": r.summary, "url": r.url,
            "canonical_url": r.canonical_url, "language": r.language, "author": r.author,
            "published_at": iso(r.published_at), "published_at_basis": r.published_at_basis,
            "fetched_at": iso(r.fetched_at), "available_at": iso(r.available_at),
            "available_at_basis": r.available_at_basis,
            "ingestion_mode": r.ingestion_mode,
            "content_hash": r.content_hash, "data_quality": r.data_quality,
            # S02.3-C: no provider fetches full text; metadata_only means
            # analysis is title/summary-level, never full-text.
            "content_basis": (r.raw or {}).get("content_basis")
                             or news_service.content_basis(r.title, r.summary),
            "has_full_text": False,
            "duplicate_of": r.duplicate_of, "event_cluster_id": r.event_cluster_id,
            "similarity_score": dec(r.similarity_score), "dedup_method": r.dedup_method,
            "gdelt_tone": dec(r.gdelt_tone),
            "sentiment": ({"score": dec(sent.sentiment_score), "label": sent.sentiment_label,
                           "confidence": dec(sent.confidence), "model": sent.model_name,
                           "model_version": sent.model_version,
                           "reasoning": sent.reasoning} if sent else None),
            "events": events,
            "links": [{"entity_type": l.entity_type, "entity_id": l.entity_id,
                       "entity_name": l.entity_name, "relation_type": l.relation_type,
                       "confidence": dec(l.confidence), "evidence_source": l.evidence_source,
                       "evidence": l.evidence, "exposure_type": l.exposure_type,
                       "exposure_weight": dec(l.exposure_weight),
                       "data_as_of": l.data_as_of.isoformat() if l.data_as_of else None,
                       "available_at": iso(l.available_at),
                       "available_at_basis": l.available_at_basis} for l in links]}

@router.get("/quant2/news")
def news_list(q: str = "", source_id: str = "", sentiment: str = "", industry: str = "",
              company: str = "", limit: int = Query(50, ge=1, le=200),
              offset: int = Query(0, ge=0), db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    stmt = select(Quant2NewsItem).order_by(Quant2NewsItem.fetched_at.desc())
    if q:
        stmt = stmt.where(Quant2NewsItem.title.like(f"%{q}%"))
    if source_id:
        stmt = stmt.where(Quant2NewsItem.source_id == source_id)
    if industry or company:
        etype, eid = ("industry", industry) if industry else ("company", company)
        ids = select(Quant2NewsEntityLink.news_id).where(
            Quant2NewsEntityLink.entity_type == etype, Quant2NewsEntityLink.entity_id == eid)
        stmt = stmt.where(Quant2NewsItem.id.in_(ids))
    if sentiment:
        ids = select(Quant2NewsSentiment.news_id).where(
            Quant2NewsSentiment.scope == "overall",
            Quant2NewsSentiment.sentiment_label.like(f"%{sentiment}%"))
        stmt = stmt.where(Quant2NewsItem.id.in_(ids))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(db.scalars(stmt.limit(limit).offset(offset)))
    return {"total": total, "items": [_item_out(db, r) for r in rows],
            "news_enabled": settings.news_enabled}

@router.get("/quant2/news/market-overview")
def news_overview(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    avg = db.scalar(select(func.avg(Quant2NewsSentiment.sentiment_score)).where(
        Quant2NewsSentiment.scope == "overall"))
    labels = dict(db.execute(select(Quant2NewsSentiment.sentiment_label, func.count())
                             .where(Quant2NewsSentiment.scope == "overall")
                             .group_by(Quant2NewsSentiment.sentiment_label)).all())
    ind = db.execute(select(Quant2NewsSentiment.entity_id,
                            func.avg(Quant2NewsSentiment.sentiment_score), func.count())
                     .where(Quant2NewsSentiment.scope == "industry")
                     .group_by(Quant2NewsSentiment.entity_id)).all()
    return {"today_news": db.scalar(select(func.count()).select_from(Quant2NewsItem)
                                    .where(Quant2NewsItem.fetched_at >= today)),
            "total_news": db.scalar(select(func.count()).select_from(Quant2NewsItem)),
            "today_events": db.scalar(select(func.count()).select_from(Quant2NewsEvent)
                                      .where(Quant2NewsEvent.created_at >= today)),
            "market_sentiment_avg": float(avg) if avg is not None else None,
            "sentiment_labels": labels,
            "industry_sentiment": [{"industry": i, "avg_score": float(a), "count": c}
                                   for i, a, c in ind],
            "sources": [{"source_id": s.source_id, "status": s.status,
                         "last_success_at": iso(s.last_success_at), "last_error": s.last_error}
                        for s in db.scalars(select(Quant2NewsSource))],
            "disclaimer": "research layer only; sentiment is not a trading signal"}

@router.get("/quant2/news/events")
def news_events(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    counts = dict(db.execute(select(Quant2NewsEvent.event_type, func.count())
                             .group_by(Quant2NewsEvent.event_type)).all())
    rows = list(db.scalars(select(Quant2NewsEvent).order_by(
        Quant2NewsEvent.created_at.desc()).limit(limit)))
    return {"counts": counts, "items": [
        {"news_id": r.news_id, "event_type": r.event_type,
         "confidence": dec(r.event_confidence), "method": r.classification_method,
         "model_version": r.model_version, "evidence": r.evidence} for r in rows]}

@router.get("/quant2/news/sentiment")
def news_sentiment(scope: str = "overall", entity_id: str = "",
                   limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    stmt = select(Quant2NewsSentiment).where(Quant2NewsSentiment.scope == scope) \
        .order_by(Quant2NewsSentiment.analyzed_at.desc()).limit(limit)
    if entity_id:
        stmt = stmt.where(Quant2NewsSentiment.entity_id == entity_id)
    rows = list(db.scalars(stmt))
    return {"items": [{"news_id": r.news_id, "scope": r.scope, "entity_id": r.entity_id,
                       "score": dec(r.sentiment_score), "label": r.sentiment_label,
                       "confidence": dec(r.confidence), "impact_direction": r.impact_direction,
                       "affected_industries": r.affected_industries,
                       "model_name": r.model_name, "model_version": r.model_version,
                       "analyzed_at": iso(r.analyzed_at)} for r in rows]}

@router.get("/quant2/news/industry-impact")
def news_industry_impact(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(select(Quant2NewsSentiment.entity_id,
                             func.avg(Quant2NewsSentiment.sentiment_score), func.count())
                      .where(Quant2NewsSentiment.scope == "industry")
                      .group_by(Quant2NewsSentiment.entity_id)).all()
    return {"items": [{"industry": i, "avg_score": float(a), "news_count": c} for i, a, c in rows]}

@router.get("/quant2/news/company/{symbol}")
def news_company(symbol: str, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    # S02.3-D: accept 688041 / CN_SH:688041 / SH:688041 / 688041.SH /
    # 00175 / HK:00175 / AAPL / US:AAPL. Company links store security_id
    # (MARKET:CODE); pre-D spellings (SH:688041, bare code) still match.
    ident = normalize_security(symbol)
    if ident is None:
        raise HTTPException(422, f"unrecognised security code: {symbol}")
    ids = select(Quant2NewsEntityLink.news_id).where(
        Quant2NewsEntityLink.entity_type == "company",
        Quant2NewsEntityLink.entity_id.in_(ident.legacy_ids()))
    rows = list(db.scalars(select(Quant2NewsItem).where(Quant2NewsItem.id.in_(ids))
                           .order_by(Quant2NewsItem.fetched_at.desc()).limit(100)))
    # Holdings evidence by confirmed identity; legacy UNKNOWN rows whose
    # stored code could be this security (incl. zfill-polluted HK form)
    # are included but flagged market=UNKNOWN, never silently claimed.
    legacy_codes = {ident.code}
    if ident.market == "HK":
        legacy_codes.add("0" + ident.code)
    holdings = list(db.scalars(select(Quant2FundHolding).where(
        (Quant2FundHolding.security_id == ident.security_id)
        | ((Quant2FundHolding.market == "UNKNOWN")
           & Quant2FundHolding.security_code.in_(sorted(legacy_codes)))
    ).limit(50)))
    return {"symbol": ident.code, "market": ident.market,
            "exchange": ident.exchange, "security_id": ident.security_id,
            "qualified_id": ident.security_id,
            "news": [_item_out(db, r) for r in rows],
            "fund_holdings_evidence": [
                {"fund_code": h.fund_code, "security_name": h.security_name,
                 "raw_security_code": h.raw_security_code,
                 "security_code": h.security_code, "market": h.market,
                 "exchange": h.exchange, "security_id": h.security_id,
                 "weight_pct": dec(h.weight_pct),
                 "report_period": h.report_period,
                 "disclosed_on": h.disclosed_on.isoformat() if h.disclosed_on else None,
                 "quality_status": h.quality_status}
                for h in holdings]}

@router.get("/quant2/news/fund/{fund_code}")
def news_fund(fund_code: str, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return _fund_intelligence(db, fund_code)

@router.get("/quant2/intelligence/fund/{fund_code}")
def intelligence_fund(fund_code: str, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    return _fund_intelligence(db, fund_code)

def _fund_intelligence(db: Session, fund_code: str) -> dict:
    code = fund_code.zfill(6)
    fund = db.get(Quant2Fund, code)
    ids = select(Quant2NewsEntityLink.news_id).where(
        Quant2NewsEntityLink.entity_type == "fund",
        Quant2NewsEntityLink.entity_id == code)
    rows = list(db.scalars(select(Quant2NewsItem).where(Quant2NewsItem.id.in_(ids))
                           .order_by(Quant2NewsItem.fetched_at.desc()).limit(100)))
    holdings = list(db.scalars(select(Quant2FundHolding).where(
        Quant2FundHolding.fund_code == code).limit(100)))
    return {"fund_code": code,
            "fund": ({"name": fund.name, "fund_type": fund.fund_type, "company": fund.company}
                     if fund else None),
            "news": [_item_out(db, r) for r in rows],
            "holdings": [{"raw_security_code": h.raw_security_code,
                          "security_code": h.security_code, "market": h.market,
                          "exchange": h.exchange, "security_id": h.security_id,
                          "security_name": h.security_name,
                          "weight_pct": dec(h.weight_pct), "report_period": h.report_period,
                          "disclosed_on": h.disclosed_on.isoformat() if h.disclosed_on else None,
                          "quality_status": h.quality_status,
                          "source": h.source} for h in holdings],
            "note": "links require holding-disclosure evidence; fund name alone never implies holdings"}

@router.get("/quant2/intelligence/industry/{industry_code}")
def intelligence_industry(industry_code: str, db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    ids = select(Quant2NewsEntityLink.news_id).where(
        Quant2NewsEntityLink.entity_type == "industry",
        Quant2NewsEntityLink.entity_id == industry_code)
    rows = list(db.scalars(select(Quant2NewsItem).where(Quant2NewsItem.id.in_(ids))
                           .order_by(Quant2NewsItem.fetched_at.desc()).limit(100)))
    avg = db.scalar(select(func.avg(Quant2NewsSentiment.sentiment_score)).where(
        Quant2NewsSentiment.scope == "industry",
        Quant2NewsSentiment.entity_id == industry_code))
    return {"industry": industry_code, "avg_sentiment": float(avg) if avg is not None else None,
            "news": [_item_out(db, r) for r in rows]}

# ---------------- E02/E04 time quality & fund impact ----------------
@router.get("/quant2/news/time-quality")
def news_time_quality(db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    return {**time_engine.time_quality_stats(db),
            "calendar_basis": "weekday_only_holidays_not_configured",
            "note": "available_at = first system observation; backfill "
                    "never fabricates historical availability; "
                    "UNKNOWN_DISCLOSED_ON links stay NULL"}

@router.get("/quant2/news/{news_id}")
def news_detail(news_id: str, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    row = db.get(Quant2NewsItem, news_id)
    if row is None:
        raise HTTPException(404, "news not found")
    return _item_out(db, row)

@router.post("/quant2/news/time-quality/backfill-legacy-links")
def news_backfill_legacy_links(db: Session = Depends(get_db),
                               user: User = Depends(get_current_user),
                               _=Depends(require_csrf)):
    """Repair legacy NULL available_at links by the credible rule only
    (mentions -> fetched_at; UNKNOWN_DISCLOSED_ON stays NULL)."""
    return time_engine.backfill_legacy_link_availability(db)

@router.get("/quant2/news/fund-impact/{fund_code}")
def news_fund_impact(fund_code: str, limit: int = Query(50, ge=1, le=200),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    rows = list(db.scalars(select(Quant2NewsFundImpact).where(
        Quant2NewsFundImpact.fund_code == fund_code).order_by(
        Quant2NewsFundImpact.created_at.desc()).limit(limit)))
    return {"fund_code": fund_code, "research_only": True,
            "disclaimer": "research impact score; not formal scoring, "
                          "not a trading signal",
            "items": [{"news_id": r.news_id, "security_id": r.security_id,
                       "industry": r.industry, "direction": r.direction,
                       "impact_score": dec(r.impact_score),
                       "confidence": dec(r.confidence),
                       "signal_eligible": r.signal_eligible,
                       "components": r.components,
                       "signal_created_at": iso(r.signal_created_at),
                       "available_at": iso(r.available_at),
                       "available_at_basis": r.available_at_basis,
                       "execution_date": r.execution_date.isoformat() if r.execution_date else None,
                       "confirm_date": r.confirm_date.isoformat() if r.confirm_date else None,
                       "calendar_basis": r.calendar_basis,
                       # R1: legacy rows without the marking are
                       # research-only by default (never upgraded).
                       "calendar_status": (r.components or {}).get(
                           "calendar_status", "CONDITIONAL"),
                       "execution_date_research_only": (r.components or {}).get(
                           "execution_date_research_only", True),
                       "execution_date_verified": (r.components or {}).get(
                           "execution_date_verified", False),
                       "formal_use_allowed": (r.components or {}).get(
                           "formal_use_allowed", False)} for r in rows]}

# ---------------- collection ----------------
@router.get("/quant2/news/collection/status")
def collection_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    runs = list(db.scalars(select(Quant2NewsFetchRun).order_by(
        Quant2NewsFetchRun.started_at.desc()).limit(20)))
    return {"news_enabled": settings.news_enabled,
            "news_scheduler_enabled": settings.news_scheduler_enabled,
            "sources": [{"source_id": s.source_id, "name": s.name, "status": s.status,
                         "enabled": s.enabled, "last_success_at": iso(s.last_success_at),
                         "last_failure_at": iso(s.last_failure_at), "last_error": s.last_error}
                        for s in db.scalars(select(Quant2NewsSource))],
            "queue": {src: GLOBAL_QUEUE.status(src) for src in
                      ("gdelt", "google_news_rss", "rsshub", "finnhub", "akshare_news")},
            "runs": [{"id": r.id, "source_id": r.source_id, "status": r.status,
                      "fetched": r.fetched, "inserted": r.inserted, "duplicates": r.duplicates,
                      "invalid": r.invalid, "error": r.error,
                      "retry_count": r.retry_count, "failure_reason": r.failure_reason,
                      "started_at": iso(r.started_at), "finished_at": iso(r.finished_at)}
                     for r in runs]}

class CollectIn(BaseModel):
    source: str = Field(pattern=r"^(gdelt|google_news_rss|rsshub|finnhub|akshare_news)$")
    query: str = Field("半导体", max_length=200)
    route: str = Field("/cls/telegraph", max_length=300)
    max_items: int = Field(50, ge=1, le=200)

@router.post("/quant2/news/collection/run")
def collection_run(body: CollectIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user), _=Depends(require_csrf)):
    if not settings.news_enabled:
        raise HTTPException(409, "NEWS_ENABLED=false; collection disabled")
    running = db.scalar(select(Quant2NewsFetchRun).where(
        Quant2NewsFetchRun.source_id == body.source,
        Quant2NewsFetchRun.status == "RUNNING"))
    if running:
        raise HTTPException(409, f"collection already running: {running.id}")
    meta = {"gdelt": ("GDELT DOC 2.0", "gdelt", "api"),
            "google_news_rss": ("Google News RSS", "google_news_rss", "rss"),
            "rsshub": ("RSSHub", "rsshub", "rss"),
            "finnhub": ("Finnhub News", "finnhub", "api"),
            "akshare_news": ("AKShare 东财个股/全球新闻", "akshare", "api")}[body.source]
    src = news_service.ensure_source(db, body.source, meta[0], meta[1], meta[2],
                                     license_note="title/summary/url only; no full-text redistribution")
    run = Quant2NewsFetchRun(source_id=body.source, status="RUNNING",
                             params={"query": body.query, "route": body.route})
    db.add(run); db.commit()
    # E01: restore persisted 429 cooldown, then run through the global
    # queue (per-provider concurrency/pacing/bounded retry/cooldown).
    detail = src.detail or {}
    if detail.get("cooldown_until"):
        try:
            GLOBAL_QUEUE.seed_cooldown(
                body.source, datetime.fromisoformat(detail["cooldown_until"]))
        except ValueError:
            pass
    def _fetch_records():
        if body.source == "gdelt":
            records = GdeltProvider().fetch(body.query, body.max_items)
        elif body.source == "google_news_rss":
            records = GoogleNewsRssProvider().fetch(body.query, body.max_items)
        elif body.source == "rsshub":
            records = RssHubProvider().fetch_route(body.route, body.max_items)
        elif body.source == "akshare_news":
            if not settings.akshare_enabled:
                raise UnsupportedCapability("akshare_news: AKSHARE_ENABLED=false")
            from ..providers.news_providers import NewsRecord
            from datetime import datetime as _dt
            ak = AkshareProvider()
            rows = ak.get_stock_news(body.query) if body.query.isdigit() else ak.get_global_news()
            records = []
            for r in rows[:body.max_items]:
                title = r.get("新闻标题") or r.get("标题") or ""
                url = r.get("新闻链接") or r.get("链接") or ""
                if not title or not url:
                    continue
                pub = None
                for k in ("发布时间", "时间", "日期"):
                    if r.get(k):
                        try:
                            pub = _dt.fromisoformat(str(r[k])[:19]).replace(tzinfo=timezone.utc)
                        except ValueError:
                            pub = None
                        break
                records.append(NewsRecord(source_id="akshare_news", title=title, url=url,
                    summary=r.get("新闻内容") or r.get("摘要"), external_id=url,
                    language="zh", author=r.get("文章来源") or r.get("来源"),
                    published_at=pub, raw={"keys": list(r.keys())}))
        else:
            records = FinnhubNewsProvider().fetch()
        return records
    try:
        outcome = GLOBAL_QUEUE.execute(body.source, _fetch_records)
        records = outcome.value
        run.retry_count = outcome.retries
        stats = news_service.ingest(db, records, run)
        run.status = "COMPLETED"; run.finished_at = datetime.now(timezone.utc)
        src.status = "ACTIVE"; src.last_success_at = run.finished_at; src.last_error = None
        src.detail = {**(src.detail or {}), "cooldown_until": None}
        db.commit(); record_result(db, body.source, True)
        return {"run_id": run.id, "status": run.status, **stats}
    except (ProviderUnavailable, UnsupportedCapability) as e:
        db.rollback()
        run = db.get(Quant2NewsFetchRun, run.id)
        src = db.get(Quant2NewsSource, body.source)
        outcome = getattr(e, "outcome", None)
        run.retry_count = outcome.retries if outcome else 0
        run.failure_reason = ("; ".join(outcome.failures)[:2000]
                              if outcome and outcome.failures else str(e)[:2000])
        # 429/cooldown failures are recoverable after cooldown, not dead.
        run.status = "FAILED_RECOVERABLE" if (outcome and outcome.rate_limited) else "FAILED"
        run.error = str(e)[:2000]
        run.finished_at = datetime.now(timezone.utc)
        src.status = "BLOCKED"; src.last_failure_at = run.finished_at; src.last_error = run.error
        if outcome and outcome.cooldown_until:
            src.detail = {**(src.detail or {}),
                          "cooldown_until": outcome.cooldown_until.isoformat()}
        db.commit(); record_result(db, body.source, False, str(e),
                                   rate_limited="429" in str(e) or "rate" in str(e).lower())
        return {"run_id": run.id, "status": run.status, "error": run.error,
                "retry_count": run.retry_count,
                "cooldown_until": (src.detail or {}).get("cooldown_until")}

@router.post("/quant2/news/collection/pause")
def collection_pause(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                     _=Depends(require_csrf)):
    # Scheduler is default-off and collection is synchronous per run; pause is
    # an explicit state marker for sources (no background loop to kill).
    for s in db.scalars(select(Quant2NewsSource)):
        s.enabled = False; s.status = "DISABLED"
    db.commit()
    return {"status": "paused", "scheduler_enabled": settings.news_scheduler_enabled}

@router.post("/quant2/news/collection/resume")
def collection_resume(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                      _=Depends(require_csrf)):
    if not settings.news_enabled:
        raise HTTPException(409, "NEWS_ENABLED=false; cannot resume")
    for s in db.scalars(select(Quant2NewsSource)):
        s.enabled = True; s.status = "ACTIVE"
    db.commit()
    return {"status": "resumed"}
