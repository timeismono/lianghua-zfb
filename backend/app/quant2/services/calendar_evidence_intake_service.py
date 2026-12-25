"""C10 calendar transcription-evidence intake (pending-admission queue).

Links the three archived 2026 exchange-calendar transcriptions
(BSE / NASDAQ / NYSE) into one auditable intake census so a future
admission review has structured, hash-bound input instead of loose
text files:

- Every item is STRUCTURED_TRANSCRIPTION. Intake never upgrades a
  transcription to an original, never grants VERIFIED / admissible /
  formal-research eligibility, and never self-reviews. Admission
  still requires the D01 registered-source + announcement review
  flow with a reviewer different from the submitter (owner decision).
- File bytes are verified against the pinned SHA256 manifest before
  parsing; a mismatch or a missing file fails closed
  (HASH_MISMATCH / MISSING) and yields no entries -- a tampered or
  swapped transcription can never enter the queue silently.
- available_at is the trusted first-observation time only, never
  backfilled to the claimed publication date. The BSE notice date
  (2025-12-22, from the notice itself) is stored separately as
  claimed_publication_date and is never used as available_at.
- NYSE vs NASDAQ agreement is recorded as CORROBORATION_ONLY: two
  transcriptions agreeing proves neither independence (lineage is
  unproven) nor authenticity, so it grants no VERIFIED status.
  Disagreement is kept as CONFLICT with both sides retained.
- Pure/read-only: no DB writes, no provider imports, no network.
  Switch quant2_calendar_evidence_intake_enabled defaults off;
  the census is still truthful (PENDING_ADMISSION) when off.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
RULE_VERSION = "c10-calendar-evidence-intake-v1"
EVIDENCE_TYPE = "STRUCTURED_TRANSCRIPTION"
STATUS_PENDING = "PENDING_ADMISSION"

# Pinned manifest: path relative to repo root, sha256 of the archived
# transcription bytes, first-observation (trusted) and claimed
# publication evidence kept strictly separate.
MANIFEST = (
    {
        "market": "BSE", "year": 2026,
        "path": "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
        "sha256": "18b692b0b31076f637ab15a4916e6742d883428cf542c0a509ecfd86fe8e0e1a",
        "source_url": "https://www.bse.cn/important_news/200027428.html",
        "announcement_id": "北证公告〔2025〕58号",
        "first_observed_at": "2026-12-20T05:28:00+00:00",
        "claimed_publication_date": "2025-12-22",
    },
    {
        "market": "NASDAQ", "year": 2026,
        "path": "docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt",
        "sha256": "5606db16b562cd04c790b6f0dbf8a395f85a60fb1a9acd700b66d4d670b0d882",
        "source_url": "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule",
        "announcement_id": None,
        "first_observed_at": "2026-12-20T05:28:00+00:00",
        "claimed_publication_date": None,
    },
    {
        "market": "NYSE", "year": 2026,
        "path": "docs/quant/d02/evidence/nyse-2026-holiday-schedule-transcription.txt",
        "sha256": "561ed1d0277c31c0bd63f5edef06b2e67f5fe734a4a5e05fa8561d3916184c6b",
        "source_url": "https://www.nyse.com/trade/hours-calendars",
        "announcement_id": None,
        "first_observed_at": "2026-12-25T00:00:00+08:00",
        "claimed_publication_date": None,
    },
)


@dataclass(frozen=True)
class CalendarEntry:
    market: str
    day: date
    status: str  # CLOSED | EARLY_CLOSE
    detail: str = ""


def _parse_nyse(text: str) -> list[CalendarEntry]:
    out = []
    for m in re.finditer(r"^(\d{4}-\d{2}-\d{2}) \| (.+)$", text, re.M):
        day = date.fromisoformat(m.group(1))
        status = "EARLY_CLOSE" if "Early close" in m.group(2) else "CLOSED"
        out.append(CalendarEntry("NYSE", day, status, m.group(2).strip()))
    return out


_MONTHS = {m: i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])}


def _parse_nasdaq(text: str) -> list[CalendarEntry]:
    out = []
    pat = re.compile(r"^(.+?) \| (\w+) (\d{1,2}), (\d{4}) \| (.+)$", re.M)
    for m in pat.finditer(text):
        if m.group(2) not in _MONTHS:
            continue
        day = date(int(m.group(4)), _MONTHS[m.group(2)], int(m.group(3)))
        status = "EARLY_CLOSE" if "p.m" in m.group(5) else "CLOSED"
        out.append(CalendarEntry("NASDAQ", day, status,
                                 f"{m.group(1).strip()}: {m.group(5).strip()}"))
    return out


_BSE_RANGE = re.compile(
    r"(\d{1,2})月(\d{1,2})日（星期.）至(\d{1,2})月(\d{1,2})日（星期.）休市")
_BSE_SINGLE = re.compile(r"(\d{1,2})月(\d{1,2})日（星期.）为周末休市")


def _parse_bse(text: str, year: int = 2026) -> list[CalendarEntry]:
    days: set[date] = set()
    for m in _BSE_RANGE.finditer(text):
        start = date(year, int(m.group(1)), int(m.group(2)))
        end = date(year, int(m.group(3)), int(m.group(4)))
        if end < start:
            raise ValueError(f"BSE range end before start: {m.group(0)}")
        d = start
        while d <= end:
            days.add(d)
            d += timedelta(days=1)
    for m in _BSE_SINGLE.finditer(text):
        days.add(date(year, int(m.group(1)), int(m.group(2))))
    # Enumerated weekend closures: "2月14日（星期六）、2月28日（星期六）
    # 为周末休市" -- the first date is not adjacent to 为周末休市.
    for m in re.finditer(r"((?:\d{1,2}月\d{1,2}日（星期.）、?)+)为周末休市", text):
        for d in re.finditer(r"(\d{1,2})月(\d{1,2})日", m.group(1)):
            days.add(date(year, int(d.group(1)), int(d.group(2))))
    return [CalendarEntry("BSE", d, "CLOSED") for d in sorted(days)]


_PARSERS = {"NYSE": lambda t, y: _parse_nyse(t),
            "NASDAQ": lambda t, y: _parse_nasdaq(t),
            "BSE": _parse_bse}


def intake_item(repo_root: Path, spec: dict,
                evidence_dir: Path | None = None) -> dict:
    """Verify + parse one manifest item; fail closed on any doubt."""
    base = {
        "market": spec["market"], "year": spec["year"],
        "path": spec["path"], "source_url": spec["source_url"],
        "announcement_id": spec["announcement_id"],
        "evidence_type": EVIDENCE_TYPE,
        "status": STATUS_PENDING,
        "admissible": False, "verified": False,
        "formal_research_eligible": False,
        "first_observed_at": spec["first_observed_at"],
        # available_at = first observation only; never backfilled
        # to the claimed publication date.
        "available_at": spec["first_observed_at"],
        "claimed_publication_date": spec["claimed_publication_date"],
        "expected_sha256": spec["sha256"],
        "entries": [], "closed_days": 0, "early_close_days": 0,
    }
    # Docker acceptance mounts only the controlled evidence context
    # (layout: <evidence_dir>/evidence/<file>); never fall back.
    path = (evidence_dir / "evidence" / Path(spec["path"]).name
            if evidence_dir is not None else repo_root / spec["path"])
    if not path.is_file():
        return {**base, "integrity": "MISSING"}
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    base["actual_sha256"] = digest
    if digest != spec["sha256"]:
        return {**base, "integrity": "HASH_MISMATCH"}
    try:
        entries = _PARSERS[spec["market"]](raw.decode("utf-8"), spec["year"])
    except (UnicodeDecodeError, ValueError) as exc:
        return {**base, "integrity": "PARSE_FAILED", "error": str(exc)}
    if not entries:
        return {**base, "integrity": "PARSE_EMPTY"}
    seen = [(e.day, e.status) for e in entries]
    if len(seen) != len(set(seen)):
        return {**base, "integrity": "DUPLICATE_ENTRIES"}
    base.update(
        integrity="TRANSCRIPTION_HASH_MATCH",
        entries=[{"day": e.day.isoformat(), "status": e.status,
                  "detail": e.detail} for e in sorted(entries, key=lambda e: e.day)],
        closed_days=sum(1 for e in entries if e.status == "CLOSED"),
        early_close_days=sum(1 for e in entries if e.status == "EARLY_CLOSE"),
    )
    return base


def cross_check(items: list[dict]) -> dict:
    """NYSE vs NASDAQ agreement = corroboration only, never VERIFIED."""
    by = {i["market"]: i for i in items}
    nyse, nasdaq = by.get("NYSE"), by.get("NASDAQ")
    if not nyse or not nasdaq or nyse["integrity"] != "TRANSCRIPTION_HASH_MATCH" \
            or nasdaq["integrity"] != "TRANSCRIPTION_HASH_MATCH":
        return {"pair": "NYSE/NASDAQ", "result": "NOT_COMPARABLE",
                "independence": "UNKNOWN", "verified": False}
    a = {(e["day"], e["status"]) for e in nyse["entries"]}
    b = {(e["day"], e["status"]) for e in nasdaq["entries"]}
    if a == b:
        return {"pair": "NYSE/NASDAQ", "result": "CORROBORATION_ONLY",
                "agreed_entries": len(a), "independence": "UNKNOWN",
                "verified": False,
                "note": "agreement of two transcriptions proves neither "
                        "independence nor authenticity"}
    return {"pair": "NYSE/NASDAQ", "result": "CONFLICT",
            "only_nyse": sorted(f"{d}|{s}" for d, s in a - b),
            "only_nasdaq": sorted(f"{d}|{s}" for d, s in b - a),
            "independence": "UNKNOWN", "verified": False}


def intake_census(repo_root: Path, enabled: bool = False,
                  evidence_dir: Path | None = None) -> dict:
    items = [intake_item(repo_root, spec, evidence_dir) for spec in MANIFEST]
    return {
        "rule_version": RULE_VERSION,
        "enabled": enabled,
        "generated_at": datetime.now(UTC).isoformat(),
        "items": items,
        "cross_check": cross_check(items),
        "pending_admission": sum(1 for i in items
                                 if i["status"] == STATUS_PENDING),
        "admissible_count": 0,
        "verified_count": 0,
        "authoritative_calendar": "UNKNOWN",
        "formal_research": "BLOCKED",
        "next_step": "owner-approved D01 registered-source + "
                     "announcement review (reviewer != submitter); "
                     "intake alone admits nothing",
    }
