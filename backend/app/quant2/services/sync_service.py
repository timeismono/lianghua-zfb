"""Sync orchestration: full/incremental, idempotent upserts, run records,
task lock (one running job per type), cursor for resume. No auto-start:
callers are the authenticated API or the (default-off) scheduler."""
from __future__ import annotations
from datetime import date, datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import (Quant2DataQuality, Quant2DataSource, Quant2Etf, Quant2EtfDaily,
                        Quant2Fund, Quant2FundHolding, Quant2FundNav, Quant2Index,
                        Quant2IndexDaily, Quant2SyncRun)
from ..providers.base import DataProvider, ProviderUnavailable, UnsupportedCapability
from .quality_service import INVALID, check_nav_series, row_status

def _now(): return datetime.now(timezone.utc)

class SyncLocked(Exception): pass

def _start_run(db: Session, job_type: str, provider: str, params: dict) -> Quant2SyncRun:
    running = db.scalar(select(Quant2SyncRun).where(
        Quant2SyncRun.job_type == job_type, Quant2SyncRun.status == "running"))
    if running is not None:
        raise SyncLocked(f"{job_type} already running (run {running.id})")
    run = Quant2SyncRun(job_type=job_type, provider=provider, params=params, status="running")
    db.add(run); db.commit(); db.refresh(run)
    return run

def _finish(db, run, status, error=None):
    run.status = status; run.error = error; run.finished_at = _now(); db.commit(); db.refresh(run)
    return run

def _valid_profile_name(code: str, name: str | None) -> bool:
    """A profile is only valid with a real upstream name; code-as-name is a
    placeholder and must never count as a valid profile (S02.3-B)."""
    return bool(name and name.strip() and name.strip() != code)

def audit_placeholder_profiles(db: Session) -> dict:
    """Read-only dependency audit for placeholder profiles (name == code).
    Never deletes: cleanup requires owner confirmation after checking the
    dependency counts returned here."""
    out = {"etfs": [], "indices": [], "funds": []}
    for e in db.scalars(select(Quant2Etf)).all():
        if not _valid_profile_name(e.code, e.name):
            out["etfs"].append({"code": e.code, "name": e.name,
                "quality_status": e.quality_status,
                "daily_rows": db.scalar(select(func.count()).select_from(Quant2EtfDaily)
                                        .where(Quant2EtfDaily.etf_code == e.code))})
    for i in db.scalars(select(Quant2Index)).all():
        if not _valid_profile_name(i.code, i.name):
            out["indices"].append({"code": i.code, "name": i.name,
                "quality_status": i.quality_status,
                "daily_rows": db.scalar(select(func.count()).select_from(Quant2IndexDaily)
                                        .where(Quant2IndexDaily.index_code == i.code))})
    for f in db.scalars(select(Quant2Fund)).all():
        if not _valid_profile_name(f.code, f.name):
            out["funds"].append({"code": f.code, "name": f.name,
                "quality_status": f.quality_status,
                "nav_rows": db.scalar(select(func.count()).select_from(Quant2FundNav)
                                      .where(Quant2FundNav.fund_code == f.code)),
                "holding_rows": db.scalar(select(func.count()).select_from(Quant2FundHolding)
                                          .where(Quant2FundHolding.fund_code == f.code))})
    return out

def upsert_funds(db: Session, provider: DataProvider, limit: int | None = None) -> Quant2SyncRun:
    run = _start_run(db, "sync_funds", provider.name, {"limit": limit})
    try:
        records = provider.get_fund_list()
        if limit: records = records[:limit]
        run.fetched = len(records)
        existing = {f.code: f for f in db.scalars(select(Quant2Fund)).all()}
        for r in records:
            cur = existing.get(r.code)
            if cur is None:
                db.add(Quant2Fund(code=r.code, name=r.name, fund_type=r.fund_type, company=r.company,
                                  manager=r.manager, established_on=r.established_on, scale_cny=r.scale_cny,
                                  status=r.status, share_class=r.share_class,
                                  management_fee_pct=r.management_fee_pct, custody_fee_pct=r.custody_fee_pct,
                                  subscription_fee_pct=r.subscription_fee_pct,
                                  redemption_fee_pct=r.redemption_fee_pct,
                                  source=provider.name, fetched_at=_now(), quality_status="PASS"))
                run.inserted += 1
            else:
                changed = False
                for attr in ("name", "fund_type", "share_class"):
                    v = getattr(r, attr)
                    if v and getattr(cur, attr) != v:
                        setattr(cur, attr, v); changed = True
                cur.fetched_at = _now(); cur.source = provider.name
                run.updated += 1 if changed else 0
                run.skipped += 0 if changed else 1
            run.cursor = r.code
        db.commit()
        return _finish(db, run, "succeeded")
    except Exception as e:
        db.rollback(); return _finish(db, run, "failed", f"{type(e).__name__}: {e}")

def sync_nav(db: Session, provider: DataProvider, codes: list[str],
             incremental: bool = True) -> Quant2SyncRun:
    """Per-code transaction boundary (S02.3-B): profile metadata and NAV rows
    for one code commit together or not at all. If the fund profile is absent
    and upstream metadata fails, no placeholder profile (name=code) is created
    and that code's NAV is not stored; the error is recorded on the run."""
    run = _start_run(db, "sync_nav", provider.name, {"codes": codes, "incremental": incremental})
    errors = []
    for code in codes:
        try:
            profile = db.get(Quant2Fund, code)
            info = None
            if profile is None or not _valid_profile_name(code, profile.name):
                info = provider.get_fund_info(code)  # raises on upstream failure
                if not _valid_profile_name(code, info.name):
                    raise ProviderUnavailable(f"fund {code}: upstream returned no real name")
            start = None
            if incremental:
                start = db.scalar(select(func.max(Quant2FundNav.nav_date)).where(
                    Quant2FundNav.fund_code == code, Quant2FundNav.source == provider.name))
            rows = provider.get_fund_nav(code, start=start)
            # All upstream fetches succeeded; only now write, in one txn.
            if profile is None:
                profile = Quant2Fund(code=code, name=info.name, fund_type=info.fund_type,
                                     company=info.company, share_class=info.share_class,
                                     source=provider.name, fetched_at=_now(), quality_status="PASS")
                db.add(profile); db.flush()
            elif info is not None:  # repair placeholder with real metadata
                profile.name = info.name
                profile.fund_type = info.fund_type or profile.fund_type
                profile.company = info.company or profile.company
                profile.share_class = info.share_class or profile.share_class
                profile.source = provider.name; profile.fetched_at = _now()
                profile.quality_status = "PASS"
            run.fetched += len(rows)
            findings = check_nav_series(code, rows)
            for f in findings:
                db.add(Quant2DataQuality(entity_type="fund_nav", entity_key=f["entity_key"],
                                         check_name=f["check"], status=f["status"],
                                         detail=f["detail"], source=provider.name))
            existing = {n.nav_date: n for n in db.scalars(select(Quant2FundNav).where(
                Quant2FundNav.fund_code == code, Quant2FundNav.source == provider.name)).all()}
            for r in rows:
                status = row_status(findings, f"{code}:{r.nav_date.isoformat()}")
                if status == INVALID:
                    run.invalid += 1; continue
                cur = existing.get(r.nav_date)
                if cur is None:
                    db.add(Quant2FundNav(fund_code=code, nav_date=r.nav_date, unit_nav=r.unit_nav,
                                         accumulated_nav=r.accumulated_nav,
                                         daily_growth_pct=r.daily_growth_pct, dividend=r.dividend,
                                         source=provider.name, event_time=None, available_at=None,
                                         available_at_basis="unknown", fetched_at=_now(),
                                         quality_status=status))
                    run.inserted += 1
                elif cur.unit_nav != r.unit_nav or cur.accumulated_nav != r.accumulated_nav:
                    cur.unit_nav, cur.accumulated_nav = r.unit_nav, r.accumulated_nav
                    cur.daily_growth_pct = r.daily_growth_pct; cur.fetched_at = _now()
                    cur.quality_status = status; run.updated += 1
                else:
                    run.skipped += 1
            run.cursor = code
            db.commit()
        except Exception as e:
            db.rollback()
            errors.append(f"nav {code}: {type(e).__name__}: {e}")
    if errors and run.inserted == 0 and run.updated == 0 and run.fetched == 0:
        return _finish(db, run, "failed", "; ".join(errors))
    return _finish(db, run, "partial" if errors else "succeeded", "; ".join(errors) or None)

def sync_market(db: Session, provider: DataProvider, etf_codes: list[str],
                index_codes: list[str], start: date, end: date) -> Quant2SyncRun:
    """Transaction boundaries (S02.3-B):
    1) ETF metadata (get_etf_list) is its own transaction; only records with a
       real name (never name=code) create/repair a profile, quality PASS only
       then. Metadata failure creates nothing.
    2) Daily bars are fetched BEFORE any write, per code in its own
       transaction; a failed fetch rolls back that code only and leaves no
       placeholder profile. Daily rows are stored only when a valid profile
       already exists (daily tables FK to the profile) -- otherwise the code
       is skipped with a recorded error instead of inventing a profile.
    Retries are idempotent: profiles keyed by code, daily by unique constraint.
    """
    run = _start_run(db, "sync_market", provider.name,
                     {"etf_codes": etf_codes, "index_codes": index_codes,
                      "start": start.isoformat(), "end": end.isoformat()})
    errors = []
    # Phase 1: ETF metadata transaction.
    try:
        records = provider.get_etf_list()
        for e in records:
            if not _valid_profile_name(e.code, e.name):
                run.invalid += 1; continue
            cur = db.get(Quant2Etf, e.code)
            if cur is None:
                db.add(Quant2Etf(code=e.code, name=e.name, latest_price=e.latest_price,
                                 tracking_index=e.tracking_index, trading_status=e.trading_status,
                                 source=provider.name, fetched_at=_now(), quality_status="PASS"))
                run.inserted += 1
            elif not _valid_profile_name(cur.code, cur.name):
                cur.name = e.name; cur.latest_price = e.latest_price
                cur.tracking_index = e.tracking_index or cur.tracking_index
                cur.source = provider.name; cur.fetched_at = _now()
                cur.quality_status = "PASS"; run.updated += 1
            run.fetched += 1
        db.commit()
    except Exception as e:
        db.rollback(); errors.append(f"etf_list: {type(e).__name__}: {e}")
    # Phase 2: per-code daily transactions (fetch first, then write).
    for code in etf_codes:
        try:
            profile = db.get(Quant2Etf, code)
            if profile is None or not _valid_profile_name(code, profile.name):
                errors.append(f"etf_daily {code}: no valid ETF profile "
                              "(metadata unavailable); daily not stored, no placeholder created")
                continue
            bars = provider.get_etf_daily(code, start, end)
            for b in bars:
                run.fetched += 1
                exists = db.scalar(select(Quant2EtfDaily).where(
                    Quant2EtfDaily.etf_code == code, Quant2EtfDaily.trade_date == b.trade_date,
                    Quant2EtfDaily.source == provider.name))
                if exists is None:
                    db.add(Quant2EtfDaily(etf_code=code, trade_date=b.trade_date, open=b.open,
                                          high=b.high, low=b.low, close=b.close, volume=b.volume,
                                          amount_cny=b.amount_cny, source=provider.name,
                                          fetched_at=_now(), quality_status="PASS"))
                    run.inserted += 1
                else: run.skipped += 1
            db.commit()
        except Exception as e:
            db.rollback(); errors.append(f"etf_daily {code}: {type(e).__name__}: {e}")
    for code in index_codes:
        try:
            profile = db.get(Quant2Index, code)
            if profile is None or not _valid_profile_name(code, profile.name):
                errors.append(f"index_daily {code}: no valid index profile "
                              "(no index metadata source); daily not stored, no placeholder created")
                continue
            bars = provider.get_index_daily(code, start, end)
            for b in bars:
                run.fetched += 1
                exists = db.scalar(select(Quant2IndexDaily).where(
                    Quant2IndexDaily.index_code == code,
                    Quant2IndexDaily.trade_date == b.trade_date,
                    Quant2IndexDaily.source == provider.name))
                if exists is None:
                    db.add(Quant2IndexDaily(index_code=code, trade_date=b.trade_date, close=b.close,
                                            change_pct=b.change_pct, amount_cny=b.amount_cny,
                                            source=provider.name, fetched_at=_now(),
                                            quality_status="PASS"))
                    run.inserted += 1
                else: run.skipped += 1
            db.commit()
        except Exception as e:
            db.rollback(); errors.append(f"index_daily {code}: {type(e).__name__}: {e}")
    if errors and run.inserted == 0 and run.updated == 0 and run.fetched == 0:
        return _finish(db, run, "failed", "; ".join(errors))
    return _finish(db, run, "partial" if errors else "succeeded", "; ".join(errors) or None)

def holding_quality_status(disclosed_on) -> str:
    """PASS only with a real disclosure date. Unknown disclosed_on is WARNING:
    the row is a current research clue, never historical-backtest usable, and
    report_period/fetched_at must not impersonate the disclosure date."""
    return "PASS" if disclosed_on is not None else "WARNING"

def sync_holdings(db: Session, provider: DataProvider, code: str, year: str) -> Quant2SyncRun:
    run = _start_run(db, "sync_holdings", provider.name, {"code": code, "year": year})
    try:
        rows = provider.get_fund_holdings(code, year)
        run.fetched = len(rows)
        for r in rows:
            if not r.security_code or not r.report_period:
                run.invalid += 1; continue
            exists = db.scalar(select(Quant2FundHolding).where(
                Quant2FundHolding.fund_code == code, Quant2FundHolding.report_period == r.report_period,
                Quant2FundHolding.asset_type == r.asset_type,
                Quant2FundHolding.security_code == r.security_code,
                Quant2FundHolding.source == provider.name))
            if exists is None:
                db.add(Quant2FundHolding(fund_code=code, report_period=r.report_period,
                                         disclosed_on=r.disclosed_on, asset_type=r.asset_type,
                                         security_code=r.security_code, security_name=r.security_name,
                                         weight_pct=r.weight_pct, shares=r.shares,
                                         market_value_cny=r.market_value_cny, source=provider.name,
                                         fetched_at=_now(),
                                         quality_status=holding_quality_status(r.disclosed_on)))
                run.inserted += 1
            elif exists.disclosed_on is None and r.disclosed_on is not None:
                exists.disclosed_on = r.disclosed_on
                exists.quality_status = holding_quality_status(r.disclosed_on)
                exists.fetched_at = _now(); run.updated += 1
            else: run.skipped += 1
        db.commit()
        return _finish(db, run, "succeeded")
    except Exception as e:
        db.rollback(); return _finish(db, run, "failed", f"{type(e).__name__}: {e}")

def record_source_health(db: Session, provider: DataProvider, enabled: bool) -> Quant2DataSource:
    h = provider.health()
    row = db.scalar(select(Quant2DataSource).where(Quant2DataSource.name == provider.name))
    if row is None:
        row = Quant2DataSource(name=provider.name); db.add(row)
    row.enabled = enabled
    row.configured = h.get("configured", h.get("status") == "configured")
    row.status = h.get("status", "unknown")
    row.last_checked_at = _now(); row.last_error = h.get("error"); row.detail = h
    db.commit(); db.refresh(row)
    return row
