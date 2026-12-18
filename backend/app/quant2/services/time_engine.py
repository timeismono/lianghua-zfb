"""S02.3-E02 T+1 time-credibility engine for news research data.

Five times are kept strictly separate and never backfilled into each
other:
- published_at   source-claimed publication time (may be NULL/UNKNOWN)
- fetched_at     first time THIS system verifiably observed the item
- available_at   earliest time a strategy may use the item
- disclosed_on   fund-holding disclosure date (NULL when upstream has
                 none - never fetched_at, never report-period end)
- execution_date first fund trade date a signal may execute on, via the
                 unified trading_rules layer (15:00 Asia/Shanghai cutoff,
                 trading calendar - never natural-day +1)

Credibility rules:
- Realtime collection: available_at = fetched_at (first system
  observation), basis FIRST_OBSERVED. We never claim availability at
  published_at: the system did not have it then.
- Historical backfill (published long before fetched): available_at is
  still fetched_at, basis BACKFILL_FIRST_OBSERVED. Backfill NEVER
  fabricates a historical first-available time, so backtests cannot use
  backfilled news before the day it was actually collected.
- published_at unknown: available_at = fetched_at, basis
  FIRST_OBSERVED_PUBLISHED_UNKNOWN, lower credibility.
- Holding-derived links: available only when disclosed_on is known;
  then available_at = max(news available, disclosure). Unknown
  disclosed_on keeps available_at NULL (research clue only).
- UNKNOWN / AMBIGUOUS identity never yields a high-confidence signal:
  signal_eligible=False and confidence capped (see news_impact).

Calendar honesty: trading_rules default calendar is weekday-only with
basis 'weekday_only_holidays_not_configured' until an authoritative
holiday feed is injected; every execution_date carries that basis.
D01.2-FINAL-REVIEW-R1: a weekday-only execution_date is research_only,
execution_date_verified=False and backtest_usable=False - it is NOT a
verified execution date and must not enter formal factor panel, label,
backtest return accounting or training chains. Only a strict-evidence
calendar (calendar_service.build_trading_calendar) verifies dates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from app.config import settings
from app.trading_rules import (DEFAULT_CALENDAR, SHANGHAI,
                               FormalCalendarRequiredError, TradingCalendar,
                               _FORMAL_PROVENANCE, _has_formal_provenance,
                               execution_for_signal)

BASIS_FIRST_OBSERVED = "FIRST_OBSERVED"
BASIS_BACKFILL = "BACKFILL_FIRST_OBSERVED"
BASIS_PUBLISHED_UNKNOWN = "FIRST_OBSERVED_PUBLISHED_UNKNOWN"
BASIS_DISCLOSED_ON = "disclosed_on"
BASIS_UNKNOWN_DISCLOSED_ON = "UNKNOWN_DISCLOSED_ON"
BASIS_UNKNOWN = "UNKNOWN"


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class NewsAvailability:
    available_at: datetime | None
    basis: str
    ingestion_mode: str        # realtime / backfill / published_unknown
    lag_hours: float | None    # fetched - published, when both known
    credibility: float         # 0..1 time-credibility of available_at


def classify_availability(published_at: datetime | None,
                          fetched_at: datetime,
                          realtime_max_lag_hours: float | None = None
                          ) -> NewsAvailability:
    """Conservative availability from verifiable observation only."""
    fetched = _aware(fetched_at)
    published = _aware(published_at)
    max_lag = (settings.news_realtime_max_lag_hours
               if realtime_max_lag_hours is None else realtime_max_lag_hours)
    if published is None:
        return NewsAvailability(fetched, BASIS_PUBLISHED_UNKNOWN,
                                "published_unknown", None, 0.6)
    lag_h = (fetched - published).total_seconds() / 3600.0
    if lag_h < 0:
        # Source clock ahead of ours / future-dated: not usable before
        # we observed it, and the published claim is suspect.
        return NewsAvailability(fetched, BASIS_FIRST_OBSERVED,
                                "realtime", round(lag_h, 3), 0.7)
    if lag_h <= max_lag:
        return NewsAvailability(fetched, BASIS_FIRST_OBSERVED,
                                "realtime", round(lag_h, 3), 1.0)
    return NewsAvailability(fetched, BASIS_BACKFILL,
                            "backfill", round(lag_h, 3), 0.85)


@dataclass(frozen=True)
class SignalTiming:
    signal_created_at: datetime | None
    available_at: datetime | None
    available_at_basis: str
    execution_date: date | None       # first trade_date (NAV date) allowed
    confirm_date: date | None         # T+1 confirmation
    calendar_basis: str
    calendar_status: str = "CONDITIONAL"  # OK evidenced / CONDITIONAL fallback
    backtest_usable: bool = False
    note: str = ""
    # R1 date-safety marking (see module docstring).
    research_only: bool = True
    execution_date_verified: bool = False
    formal_use_allowed: bool = False
    _formal_provenance: object | None = field(
        default=None, repr=False, compare=False)


def signal_timing(available_at: datetime | None, basis: str,
                  calendar: TradingCalendar = DEFAULT_CALENDAR) -> SignalTiming:
    """Signal may be created no earlier than available_at; execution via
    unified T+1 rules (post-15:00 Asia/Shanghai rolls to next trading
    day's NAV; weekends/holidays per calendar, never natural +1)."""
    if available_at is None:
        return SignalTiming(None, None, basis, None, None, calendar.basis,
                            calendar.status, False,
                            "available_at unknown (e.g. undisclosed holding): "
                            "research clue only, never backtest-usable, "
                            "no high-confidence signal")
    avail = _aware(available_at)
    timing = execution_for_signal(avail, data_available_at=avail,
                                  calendar=calendar)
    verified = calendar.formal_use_allowed
    return SignalTiming(
        signal_created_at=avail, available_at=avail, available_at_basis=basis,
        execution_date=timing.trade_date, confirm_date=timing.confirm_date,
        calendar_basis=calendar.basis, calendar_status=calendar.status,
        # R1: previously True even on the weekday-only calendar - a
        # silent upgrade of an unverified date. Now verified-only.
        backtest_usable=verified,
        research_only=not verified,
        execution_date_verified=verified,
        formal_use_allowed=verified,
        _formal_provenance=_FORMAL_PROVENANCE if verified else None,
        note=("execution via unified trading_rules: 15:00 Asia/Shanghai "
              f"cutoff, calendar_basis={calendar.basis}"
              + ("" if verified else
                 "; RESEARCH ONLY: weekday-only/unevidenced calendar, "
                 "execution_date is not verified and must not enter "
                 "formal factor/label/backtest/training chains")))


def holding_link_availability(news_available_at: datetime | None,
                              disclosed_on: date | None
                              ) -> tuple[datetime | None, str]:
    """Fund-holding link availability: both the news AND the holding
    disclosure must have been available. Unknown disclosed_on -> NULL."""
    if disclosed_on is None:
        return None, BASIS_UNKNOWN_DISCLOSED_ON
    disclosed_dt = datetime.combine(disclosed_on, time(0, 0),
                                    tzinfo=SHANGHAI).astimezone(timezone.utc)
    if news_available_at is None:
        return None, BASIS_UNKNOWN
    return max(_aware(news_available_at), disclosed_dt), BASIS_DISCLOSED_ON


def usable_at(available_at: datetime | None, as_of: datetime) -> bool:
    """Backtest guard: data usable at as_of only if available strictly
    before the as_of cutoff (A02 PIT: available_at < cutoff; equality
    is leakage - R1 aligned this from <=)."""
    if available_at is None:
        return False
    return _aware(available_at) < _aware(as_of)


def assert_formal_signal_timing(timing: SignalTiming,
                                purpose: str = "formal chain") -> SignalTiming:
    """Guard: reject research-only news execution dates from formal
    factor panel / label / backtest accounting / training chains."""
    if not timing.formal_use_allowed or not timing.execution_date_verified \
            or timing.research_only or not _has_formal_provenance(timing):
        raise FormalCalendarRequiredError(
            f"BLOCKED: {purpose} received research-only signal timing "
            f"(calendar_basis={timing.calendar_basis!r}, "
            f"calendar_status={timing.calendar_status}, "
            f"execution_date={timing.execution_date}); weekday-only "
            "dates are not verified execution dates.")
    return timing


def backfill_legacy_link_availability(db) -> dict:
    """Repair legacy entity links whose available_at is NULL (owner DB:
    97 rows, basis UNKNOWN / UNKNOWN_DISCLOSED_ON).

    Credible rule, no fabrication:
    - mentions/industry/company/fund/etf links (basis UNKNOWN): the link
      became knowable when the news was first observed -> available_at =
      item.fetched_at, basis FIRST_OBSERVED (or BACKFILL_... when the
      item itself was backfilled). This is a verifiable observation time,
      not a claimed historical availability.
    - holding-derived links with UNKNOWN_DISCLOSED_ON: disclosed_on is
      still unknown -> available_at stays NULL. Never repaired by
      fetched_at or report-period end.
    Idempotent: rows already having available_at are untouched.
    """
    from sqlalchemy import select

    from app.models import Quant2NewsEntityLink, Quant2NewsItem

    stats = {"examined": 0, "repaired_first_observed": 0,
             "kept_null_unknown_disclosed_on": 0, "kept_null_other": 0}
    links = list(db.scalars(select(Quant2NewsEntityLink).where(
        Quant2NewsEntityLink.available_at.is_(None))))
    items = {i.id: i for i in db.scalars(select(Quant2NewsItem).where(
        Quant2NewsItem.id.in_({l.news_id for l in links})))} if links else {}
    for link in links:
        stats["examined"] += 1
        if link.available_at_basis == BASIS_UNKNOWN_DISCLOSED_ON:
            stats["kept_null_unknown_disclosed_on"] += 1
            continue
        item = items.get(link.news_id)
        if item is None or item.fetched_at is None:
            stats["kept_null_other"] += 1
            continue
        avail = classify_availability(item.published_at, item.fetched_at)
        link.available_at = avail.available_at
        link.available_at_basis = avail.basis
        stats["repaired_first_observed"] += 1
    db.commit()
    return stats


def time_quality_stats(db) -> dict:
    """Data-quality snapshot over news items + entity links."""
    from sqlalchemy import func, select

    from app.models import Quant2NewsEntityLink, Quant2NewsItem

    def counts(model, col):
        return {str(k): v for k, v in db.execute(
            select(col, func.count()).group_by(col)).all()}

    items_total = db.scalar(select(func.count()).select_from(Quant2NewsItem)) or 0
    items_avail_null = db.scalar(select(func.count()).select_from(
        Quant2NewsItem).where(Quant2NewsItem.available_at.is_(None))) or 0
    links_total = db.scalar(select(func.count()).select_from(
        Quant2NewsEntityLink)) or 0
    links_avail_null = db.scalar(select(func.count()).select_from(
        Quant2NewsEntityLink).where(
            Quant2NewsEntityLink.available_at.is_(None))) or 0
    return {
        "news_items": items_total,
        "news_items_available_at_null": items_avail_null,
        "news_items_by_ingestion_mode": counts(
            Quant2NewsItem, Quant2NewsItem.ingestion_mode),
        "news_items_by_available_at_basis": counts(
            Quant2NewsItem, Quant2NewsItem.available_at_basis),
        "entity_links": links_total,
        "entity_links_available_at_null": links_avail_null,
        "entity_links_by_available_at_basis": counts(
            Quant2NewsEntityLink, Quant2NewsEntityLink.available_at_basis),
        "entity_links_by_type": counts(
            Quant2NewsEntityLink, Quant2NewsEntityLink.entity_type),
    }
