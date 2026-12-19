"""Quant Lab 2.0 data-center API under existing /api/v1 prefix:
GET  /api/v1/quant2/data/status|funds|funds/{code}|funds/{code}/nav|etfs|indices|sources|sync/history|quality
POST /api/v1/quant2/data/sync/funds|sync/nav|sync/market|sync/holdings|quality/check
QUANT2_ENABLED=false (default) -> every route 404, mirroring QUANT_ENABLED.
Reads require login; sync/quality POSTs additionally require CSRF.
"""
from __future__ import annotations
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import (Quant2DataQuality, Quant2DataSource, Quant2Etf, Quant2Fund,
                        Quant2FundNav, Quant2Index, Quant2SyncRun, User)
from ..providers.akshare_provider import AkshareProvider
from ..providers.base import valid_fund_code
from ..providers.official_provider import OfficialProvider
from ..providers.tushare_provider import TushareProvider
from ..services import sync_service
from ..services.quality_service import check_nav_series
from ..providers.base import NavRecord

def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")

router = APIRouter(tags=["quant2-data"], dependencies=[Depends(require_quant2_enabled)])

def _provider():
    if not settings.akshare_enabled:
        raise HTTPException(status_code=409, detail="AKSHARE_ENABLED=false; sync disabled")
    return AkshareProvider()

def _run_out(r: Quant2SyncRun) -> dict:
    return {"id": r.id, "job_type": r.job_type, "provider": r.provider, "status": r.status,
            "params": r.params, "cursor": r.cursor, "fetched": r.fetched, "inserted": r.inserted,
            "updated": r.updated, "skipped": r.skipped, "invalid": r.invalid, "error": r.error,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}

def _nav_quality_score(db: Session):
    rows = dict(db.execute(select(Quant2FundNav.quality_status, func.count())
                           .group_by(Quant2FundNav.quality_status)).all())
    total = sum(rows.values())
    return round(100 * rows.get("PASS", 0) / total, 1) if total else None

@router.get("/quant2/data/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    last = db.scalar(select(Quant2SyncRun).order_by(Quant2SyncRun.started_at.desc()))
    quality = dict(db.execute(select(Quant2DataQuality.status, func.count())
                              .group_by(Quant2DataQuality.status)).all())
    total_q = sum(quality.values())
    return {
        "quant2_enabled": settings.quant2_enabled,
        "scheduler_enabled": settings.quant2_scheduler_enabled,
        "akshare_enabled": settings.akshare_enabled,
        "tushare_enabled": settings.tushare_enabled,
        "funds": db.scalar(select(func.count()).select_from(Quant2Fund)),
        "etfs": db.scalar(select(func.count()).select_from(Quant2Etf)),
        "indices": db.scalar(select(func.count()).select_from(Quant2Index)),
        "nav_records": db.scalar(select(func.count()).select_from(Quant2FundNav)),
        "last_sync": _run_out(last) if last else None,
        "failed_runs": db.scalar(select(func.count()).select_from(Quant2SyncRun)
                                 .where(Quant2SyncRun.status == "failed")),
        "quality_counts": quality,
        # Score over stored NAV rows (findings table only records anomalies,
        # so a findings-based ratio would misleadingly read 0).
        "quality_score": _nav_quality_score(db),
        "sources": [p.health() for p in (AkshareProvider(), TushareProvider(), OfficialProvider())],
    }

@router.get("/quant2/data/funds")
def funds(q: str = "", fund_type: str = "", company: str = "",
          limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
          db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Quant2Fund)
    if q: stmt = stmt.where(Quant2Fund.code.like(f"%{q}%") | Quant2Fund.name.like(f"%{q}%"))
    if fund_type: stmt = stmt.where(Quant2Fund.fund_type == fund_type)
    if company: stmt = stmt.where(Quant2Fund.company == company)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Quant2Fund.code).limit(limit).offset(offset)).all()
    return {"total": total, "items": [_fund_out(f) for f in rows]}

def _fund_out(f: Quant2Fund) -> dict:
    return {"code": f.code, "name": f.name, "fund_type": f.fund_type, "company": f.company,
            "manager": f.manager, "established_on": f.established_on.isoformat() if f.established_on else None,
            "scale_cny": str(f.scale_cny) if f.scale_cny is not None else None, "status": f.status,
            "share_class": f.share_class,
            "management_fee_pct": str(f.management_fee_pct) if f.management_fee_pct is not None else None,
            "custody_fee_pct": str(f.custody_fee_pct) if f.custody_fee_pct is not None else None,
            "source": f.source, "fetched_at": f.fetched_at.isoformat() if f.fetched_at else None,
            "quality_status": f.quality_status}

@router.get("/quant2/data/funds/{code}")
def fund_detail(code: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    f = db.get(Quant2Fund, code)
    if f is None: raise HTTPException(404, "Fund not in data center")
    out = _fund_out(f)
    out["nav_records"] = db.scalar(select(func.count()).select_from(Quant2FundNav)
                                   .where(Quant2FundNav.fund_code == code))
    latest = db.scalar(select(Quant2FundNav).where(Quant2FundNav.fund_code == code)
                       .order_by(Quant2FundNav.nav_date.desc()))
    out["latest_nav"] = _nav_out(latest) if latest else None
    return out

def _nav_out(n: Quant2FundNav) -> dict:
    return {"fund_code": n.fund_code, "nav_date": n.nav_date.isoformat(),
            "unit_nav": str(n.unit_nav),
            "accumulated_nav": str(n.accumulated_nav) if n.accumulated_nav is not None else None,
            "daily_growth_pct": str(n.daily_growth_pct) if n.daily_growth_pct is not None else None,
            "source": n.source, "available_at": n.available_at.isoformat() if n.available_at else None,
            "available_at_basis": n.available_at_basis,
            "fetched_at": n.fetched_at.isoformat() if n.fetched_at else None,
            "quality_status": n.quality_status}

@router.get("/quant2/data/funds/{code}/nav")
def fund_nav(code: str, limit: int = Query(500, ge=1, le=5000),
             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2FundNav).where(Quant2FundNav.fund_code == code)
                      .order_by(Quant2FundNav.nav_date.desc()).limit(limit)).all()
    return {"fund_code": code, "items": [_nav_out(n) for n in reversed(rows)]}

@router.get("/quant2/data/etfs")
def etfs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2Etf).order_by(Quant2Etf.code).limit(500)).all()
    return {"items": [{"code": e.code, "name": e.name,
                       "latest_price": str(e.latest_price) if e.latest_price is not None else None,
                       "tracking_index": e.tracking_index, "trading_status": e.trading_status,
                       "source": e.source, "quality_status": e.quality_status} for e in rows]}

@router.get("/quant2/data/indices")
def indices(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2Index).order_by(Quant2Index.code).limit(500)).all()
    return {"items": [{"code": i.code, "name": i.name, "source": i.source,
                       "quality_status": i.quality_status} for i in rows]}

@router.get("/quant2/data/sources")
def sources(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    for p, en in ((AkshareProvider(), settings.akshare_enabled),
                  (TushareProvider(), settings.tushare_enabled),
                  (OfficialProvider(), False)):
        sync_service.record_source_health(db, p, en)
    rows = db.scalars(select(Quant2DataSource).order_by(Quant2DataSource.name)).all()
    return {"items": [{"name": s.name, "enabled": s.enabled, "configured": s.configured,
                       "status": s.status, "last_error": s.last_error, "detail": s.detail,
                       "last_checked_at": s.last_checked_at.isoformat() if s.last_checked_at else None}
                      for s in rows]}

@router.get("/quant2/data/sync/history")
def sync_history(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2SyncRun).order_by(Quant2SyncRun.started_at.desc()).limit(limit)).all()
    return {"items": [_run_out(r) for r in rows]}

@router.get("/quant2/data/quality")
def quality(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2DataQuality).order_by(Quant2DataQuality.checked_at.desc())
                      .limit(limit)).all()
    return {"items": [{"entity_type": q.entity_type, "entity_key": q.entity_key,
                       "check_name": q.check_name, "status": q.status, "detail": q.detail,
                       "source": q.source,
                       "checked_at": q.checked_at.isoformat() if q.checked_at else None} for q in rows]}

class SyncFundsIn(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=40000)
class SyncNavIn(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=200)
    incremental: bool = True
class SyncMarketIn(BaseModel):
    etf_codes: list[str] = Field(default_factory=list, max_length=100)
    index_codes: list[str] = Field(default_factory=list, max_length=100)
    days: int = Field(default=365, ge=1, le=3650)

def _guard_codes(codes):
    bad = [c for c in codes if not valid_fund_code(c)]
    if bad: raise HTTPException(422, f"Invalid 6-digit codes: {bad}")

@router.post("/quant2/data/sync/funds")
def sync_funds(body: SyncFundsIn, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    try: return _run_out(sync_service.upsert_funds(db, _provider(), limit=body.limit))
    except sync_service.SyncLocked as e: raise HTTPException(409, str(e)) from e

@router.post("/quant2/data/sync/nav")
def sync_nav(body: SyncNavIn, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    _guard_codes(body.codes)
    try: return _run_out(sync_service.sync_nav(db, _provider(), body.codes, body.incremental))
    except sync_service.SyncLocked as e: raise HTTPException(409, str(e)) from e

@router.post("/quant2/data/sync/market")
def sync_market(body: SyncMarketIn, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    _guard_codes(body.etf_codes + body.index_codes)
    end = date.today(); start = end - timedelta(days=body.days)
    try: return _run_out(sync_service.sync_market(db, _provider(), body.etf_codes, body.index_codes, start, end))
    except sync_service.SyncLocked as e: raise HTTPException(409, str(e)) from e

class SyncHoldingsIn(BaseModel):
    code: str
    year: int = Field(ge=2000, le=2100)

@router.post("/quant2/data/sync/holdings")
def sync_holdings(body: SyncHoldingsIn, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    """Single-fund holdings sync only (S02.3-B): no full-market traversal.
    QUANT2_ENABLED via router dependency (404 when off); AKSHARE_ENABLED via
    _provider() (409 when off); login+CSRF via require_csrf. Upstream
    timeout/rate-limit surfaces as a failed sync run, not a 500."""
    _guard_codes([body.code])
    if db.get(Quant2Fund, body.code) is None:
        raise HTTPException(404, f"Fund {body.code} not in data center; sync fund profile first")
    try:
        return _run_out(sync_service.sync_holdings(db, _provider(), body.code, str(body.year)))
    except sync_service.SyncLocked as e:
        raise HTTPException(409, str(e)) from e

@router.post("/quant2/data/quality/check")
def quality_check(db: Session = Depends(get_db), user: User = Depends(require_operator)):
    codes = db.scalars(select(Quant2FundNav.fund_code).distinct()).all()
    findings_total = 0
    for code in codes:
        rows = db.scalars(select(Quant2FundNav).where(Quant2FundNav.fund_code == code)
                          .order_by(Quant2FundNav.nav_date)).all()
        recs = [NavRecord(fund_code=code, nav_date=n.nav_date, unit_nav=n.unit_nav,
                          accumulated_nav=n.accumulated_nav) for n in rows]
        for f in check_nav_series(code, recs):
            db.add(Quant2DataQuality(entity_type="fund_nav", entity_key=f["entity_key"],
                                     check_name=f["check"], status=f["status"], detail=f["detail"]))
            findings_total += 1
    db.commit()
    return {"funds_checked": len(codes), "findings": findings_total}

# --- S01.1-04 NAV batch collection (priority queue, pause/resume) ---
from ..services import nav_batch_service

class NavBatchEnqueueIn(BaseModel):
    items: list[dict] = Field(min_length=1, max_length=500)

@router.get("/quant2/data/nav-batch/status")
def nav_batch_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return nav_batch_service.status(db)

@router.post("/quant2/data/nav-batch/enqueue")
def nav_batch_enqueue(body: NavBatchEnqueueIn, db: Session = Depends(get_db),
                      user: User = Depends(require_operator)):
    return nav_batch_service.enqueue(db, body.items)

@router.post("/quant2/data/nav-batch/run")
def nav_batch_run(db: Session = Depends(get_db), user: User = Depends(require_operator)):
    return nav_batch_service.run_batch(db, _provider())

@router.post("/quant2/data/nav-batch/pause")
def nav_batch_pause(db: Session = Depends(get_db), user: User = Depends(require_operator)):
    return nav_batch_service.set_paused(db, True)

@router.post("/quant2/data/nav-batch/resume")
def nav_batch_resume(db: Session = Depends(get_db), user: User = Depends(require_operator)):
    return nav_batch_service.set_paused(db, False)


# --- S02.1 coverage detail / nav-batch progress ---
from ..services import validation_service as _vsvc

@router.get("/quant2/data/coverage/detail")
def coverage_detail(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _vsvc.coverage_detail(db)

@router.get("/quant2/data/nav-batch/progress")
def nav_batch_progress(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    st = nav_batch_service.status(db)
    done, queue = st.get("done", 0), st.get("queue", 0)
    total = done + queue
    return {**st, "total": total,
            "progress_pct": round(100 * done / total, 1) if total else None,
            "note": "手动关注基金经 POST /quant2/data/nav-batch/enqueue 以 P0 入队。"}
