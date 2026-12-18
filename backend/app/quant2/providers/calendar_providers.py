"""D01 calendar source adapters.

Source tiers (owner D01.1): OFFICIAL exchange notices outrank THIRD_PARTY
republication; third-party data is never upgraded to authoritative without
checking against exchange notices.

Implemented:
- SinaCalendarAdapter (THIRD_PARTY, via AKShare calendar_trade_date_hist_sina,
  owner-authorized personal research): trading-day list for mainland A-share.
  Non-trading days inside coverage are derived from absence and labelled as
  such; holiday names are NOT invented. calendar_basis stays
  'sina_calendar_unverified' until annual exchange-notice checks pass.
- OfficialNoticeAdapter: parses a structured holiday-notice payload that a
  human/verified fetch supplied (market, year, closed ranges, half days,
  published date, source URL). It does not scrape exchange sites by itself:
  automated official fetching is BLOCKED until each exchange's page format
  and access terms are verified (see D01 acceptance report); feeding it a
  payload transcribed from an official notice is the supported path, with
  the raw payload preserved verbatim.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from ..services.calendar_service import CalendarDayInput


@dataclass
class CalendarFetch:
    market: str
    source: str
    source_tier: str
    calendar_basis: str
    version: str
    days: list[CalendarDayInput]
    raw_payload: str
    fetched_at: datetime
    published_at: datetime | None = None
    source_url: str | None = None
    quality_status: str = "WARNING"
    detail: dict | None = None
    # R4-01 observation timing chain.
    request_started_at: datetime | None = None
    response_received_at: datetime | None = None
    validated_at: datetime | None = None


class CalendarSourceBlocked(RuntimeError):
    pass


class SinaCalendarAdapter:
    """AKShare/Sina A-share trading-day list -> SSE calendar rows.

    The list is a mainland unified trading-day list; it is ingested for SSE
    only. Applying it to SZSE/BSE without per-exchange verification would
    assert facts the source does not state, so those markets stay BLOCKED
    for this source (official notices can cover them).
    """
    source = "akshare_sina_calendar"
    source_tier = "THIRD_PARTY"
    calendar_basis = "sina_calendar_unverified"
    supported_markets = ("SSE",)

    def __init__(self, ak_module=None):
        self._ak = ak_module

    def fetch(self, market: str = "SSE") -> CalendarFetch:
        if market not in self.supported_markets:
            raise CalendarSourceBlocked(
                f"sina A-share list is not verified per-exchange for {market}; "
                "use official notices")
        ak = self._ak
        if ak is None:
            import akshare as ak  # owner-authorized, pinned 1.20.81
        # R4-01: request start is NOT observation. fetched_at is only
        # stamped after the response returns AND parses/validates, so
        # a request spanning 15:00 cannot claim pre-cutoff availability.
        request_started_at = datetime.now(timezone.utc)
        frame = ak.calendar_trade_date_hist_sina()  # failure: no record
        response_received_at = datetime.now(timezone.utc)
        col = "trade_date" if "trade_date" in frame.columns else frame.columns[0]
        trading = sorted({date.fromisoformat(str(v)[:10]) for v in frame[col]})
        if not trading:
            raise CalendarSourceBlocked("sina calendar returned no rows")
        raw_payload = json.dumps(
            {"function": "calendar_trade_date_hist_sina",
             "trade_dates": [d.isoformat() for d in trading]},
            ensure_ascii=False, separators=(",", ":"))
        trading_set = set(trading)
        days: list[CalendarDayInput] = []
        cur = trading[0]
        while cur <= trading[-1]:
            if cur in trading_set:
                weekend = cur.weekday() >= 5
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=True, session_type="FULL",
                    day_type="TRADING",
                    detail={"weekend_special_open": weekend} if weekend else {}))
            else:
                weekend = cur.weekday() >= 5
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=False, session_type="CLOSED",
                    day_type="WEEKEND" if weekend else "HOLIDAY_OR_SUSPENDED",
                    detail={"derived_from_absence_in_trading_day_list": True}))
            cur += timedelta(days=1)
        validated_at = datetime.now(timezone.utc)
        fetched_at = validated_at
        return CalendarFetch(
            market=market, source=self.source, source_tier=self.source_tier,
            calendar_basis=self.calendar_basis,
            version=f"sina-{fetched_at.date().isoformat()}",
            days=days, raw_payload=raw_payload, fetched_at=fetched_at,
            request_started_at=request_started_at,
            response_received_at=response_received_at,
            validated_at=validated_at,
            quality_status="WARNING",
            detail={"trading_day_count": len(trading),
                    "coverage": [trading[0].isoformat(), trading[-1].isoformat()],
                    "note": "third-party republication, not yet checked "
                            "against exchange notices for all years"})


class OfficialNoticeAdapter:
    """Structured payload transcribed from an official exchange notice.

    Payload shape:
      {"market": "SSE", "year": 2026, "published_on": "2025-12-22",
       "source_url": "https://...", "notice_no": "...",
       "closed": [{"start": "2026-01-01", "end": "2026-01-03",
                   "holiday_name": "元旦"}, ...],
       "half_days": ["2026-02-16", ...]}   # HKEX half-day sessions
    Every date of the year gets a row: closed ranges and weekends closed,
    half days open/HALF_DAY, remaining weekdays open/FULL. Weekends are
    closed per the notices' own statement, not a weekday-rule substitute
    for the holiday schedule.
    """
    source_tier = "OFFICIAL"

    def parse(self, payload: dict, *, fetched_at: datetime | None = None) -> CalendarFetch:
        market = payload["market"]
        year = int(payload["year"])
        request_started_at = fetched_at or datetime.now(timezone.utc)
        published_on = payload.get("published_on")
        published_at = None
        if published_on:
            # Date-only evidence: stored at market-local day start for
            # reference only; available_at still derives from first
            # observation in the service (never earlier than fetched_at).
            published_at = datetime.fromisoformat(published_on).replace(
                tzinfo=timezone.utc)
        closed: dict[date, str | None] = {}
        for item in payload.get("closed", []):
            start = date.fromisoformat(item["start"])
            end = date.fromisoformat(item["end"])
            cur = start
            while cur <= end:
                closed[cur] = item.get("holiday_name")
                cur += timedelta(days=1)
        half = {date.fromisoformat(d) for d in payload.get("half_days", [])}
        days: list[CalendarDayInput] = []
        cur = date(year, 1, 1)
        while cur.year == year:
            if cur in closed:
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=False, session_type="CLOSED",
                    day_type="WEEKEND" if cur.weekday() >= 5 else "HOLIDAY",
                    holiday_name=closed[cur]))
            elif cur in half:
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=True, session_type="HALF_DAY",
                    day_type="TRADING"))
            elif cur.weekday() >= 5:
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=False, session_type="CLOSED",
                    day_type="WEEKEND"))
            else:
                days.append(CalendarDayInput(
                    trade_date=cur, is_open=True, session_type="FULL",
                    day_type="TRADING"))
            cur += timedelta(days=1)
        # R4-01/03: observation only after successful parse/validation;
        # an official name/URL alone never yields PASS or authority --
        # the announcement must pass review (calendar_service).
        validated_at = fetched_at or datetime.now(timezone.utc)
        return CalendarFetch(
            market=market, source=f"{market.lower()}_official_notice",
            source_tier=self.source_tier,
            calendar_basis=f"{market.lower()}_official_notice_{year}",
            version=f"{market.lower()}-notice-{year}",
            days=days,
            raw_payload=json.dumps(payload, ensure_ascii=False, sort_keys=True),
            fetched_at=validated_at, published_at=published_at,
            source_url=payload.get("source_url"),
            request_started_at=request_started_at,
            response_received_at=validated_at,
            validated_at=validated_at,
            quality_status="WARNING",
            detail={"notice_no": payload.get("notice_no"),
                    "source_verified": False,
                    "published_on": published_on,
                    "transcription": "structured payload from official notice; "
                                     "raw payload preserved"})
