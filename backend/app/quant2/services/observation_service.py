"""C04 historical PIT first-observation registry.

Every collection of a key domain registers what was seen, when
the server first saw it (trusted server clock), from which
source, and how it differs from the previous version. Rules:

- first_observed_at comes only from the server clock; callers
  cannot supply it (no backfill, no masquerading current
  collection as historically known).
- Claimed published/available times are stored separately for
  audit; they never move effective availability earlier than
  first_observed_at, and future claimed times are rejected.
- Append-only: update/delete refused at the service layer.
- Re-observing identical content is idempotent and returns the
  original row, preserving the earliest first_observed_at.
- PIT reads use strict first_observed_at < cutoff.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Quant2ObservationLog, utc_now

logger = logging.getLogger(__name__)

DOMAINS = frozenset({
    "fund_nav", "calendar", "fund_policy", "fund_profile",
    "holdings", "news", "index", "etf", "stock",
    "corporate_action", "other",
})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


class ObservationError(ValueError):
    pass


def _aware(dt: datetime, name: str) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        raise ObservationError(f"{name} must be timezone-aware datetime")
    return dt.astimezone(timezone.utc)


def register_observation(
    db: Session, *, domain: str, entity_key: str,
    content_hash: str, source: str,
    diff_summary: dict | None = None,
    claimed_published_at: datetime | None = None,
    claimed_available_at: datetime | None = None,
    _clock=None,
) -> Quant2ObservationLog:
    """Register one collection observation (append-only).

    _clock is a test seam for the server clock only; production
    callers must not pass it. There is deliberately no
    first_observed_at parameter.
    """
    if domain not in DOMAINS:
        raise ObservationError(f"unknown domain: {domain!r}")
    if not entity_key or not entity_key.strip():
        raise ObservationError("entity_key required")
    if not source or not source.strip():
        raise ObservationError("source required")
    if not _HASH_RE.match(content_hash or ""):
        raise ObservationError("content_hash must be sha256 hex")
    now = (_clock() if _clock else utc_now())
    now = _aware(now, "server clock")
    for name, claimed in (("claimed_published_at", claimed_published_at),
                          ("claimed_available_at", claimed_available_at)):
        if claimed is not None:
            claimed = _aware(claimed, name)
            if claimed > now:
                raise ObservationError(
                    f"{name} in the future rejected")
    existing = (db.query(Quant2ObservationLog)
                .filter_by(domain=domain, entity_key=entity_key,
                           content_hash=content_hash)
                .one_or_none())
    if existing is not None:
        return existing  # idempotent; earliest observation stands
    prev = (db.query(Quant2ObservationLog)
            .filter_by(domain=domain, entity_key=entity_key)
            .order_by(Quant2ObservationLog.first_observed_at.desc(),
                      Quant2ObservationLog.created_at.desc())
            .first())
    row = Quant2ObservationLog(
        domain=domain, entity_key=entity_key,
        content_hash=content_hash, source=source,
        first_observed_at=now,
        claimed_published_at=claimed_published_at,
        claimed_available_at=claimed_available_at,
        prev_observation_id=prev.id if prev else None,
        change_kind="CHANGED" if prev else "NEW",
        diff_summary=diff_summary or {},
    )
    db.add(row)
    db.flush()
    return row


def _canonical(value):
    """Normalize a payload value for hashing: Decimals by numeric value
    (1.10 == 1.1), dates/datetimes ISO, dict keys sorted by json dump,
    list order preserved (callers sort set-like rows themselves)."""
    if isinstance(value, Decimal):
        return {"$decimal": format(value.normalize(), "f")}
    if isinstance(value, datetime):
        return {"$datetime": value.astimezone(timezone.utc).isoformat()
                if value.tzinfo else value.isoformat()}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def canonical_content_hash(payload) -> str:
    """SHA256 over the canonical JSON of collected content.

    Payloads must contain content fields only -- never fetched_at or
    other observation-time metadata, or re-collecting identical content
    would hash differently and break idempotency."""
    text = json.dumps(_canonical(payload), sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def observe_collected(db: Session, entries: list[dict]) -> int:
    """Register observations for already-committed collection writes.

    Call ONLY after the collection transaction has committed: this runs
    in its own transaction, so a registration failure can never roll
    back collected data -- it is logged and skipped instead. Gated by
    settings.quant2_observation_enabled (default off). Each entry:
    {domain, entity_key, payload, source, diff_summary?,
    claimed_published_at?, claimed_available_at?}. Returns the number
    of entries registered (idempotent re-observations included).
    """
    if not entries or not settings.quant2_observation_enabled:
        return 0
    registered = 0
    for entry in entries:
        try:
            with db.begin_nested():
                register_observation(
                    db, domain=entry["domain"],
                    entity_key=entry["entity_key"],
                    content_hash=canonical_content_hash(entry["payload"]),
                    source=entry["source"],
                    diff_summary=entry.get("diff_summary"),
                    claimed_published_at=entry.get(
                        "claimed_published_at"),
                    claimed_available_at=entry.get(
                        "claimed_available_at"))
            registered += 1
        except Exception:
            logger.exception(
                "C04 observation registration failed domain=%s "
                "entity=%s source=%s; collected data kept",
                entry.get("domain"), entry.get("entity_key"),
                entry.get("source"))
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "C04 observation commit failed for %d entries; "
            "collected data kept", len(entries))
        return 0
    return registered


def effective_available_at(row: Quant2ObservationLog) -> datetime:
    """Never earlier than first observation, whatever is claimed."""
    return row.first_observed_at


def observations_as_of(db: Session, *, domain: str, entity_key: str,
                       cutoff: datetime) -> list[Quant2ObservationLog]:
    cutoff = _aware(cutoff, "cutoff")
    rows = (db.query(Quant2ObservationLog)
            .filter_by(domain=domain, entity_key=entity_key)
            .order_by(Quant2ObservationLog.first_observed_at)
            .all())
    return [r for r in rows
            if _aware(r.first_observed_at
                      if r.first_observed_at.tzinfo
                      else r.first_observed_at.replace(
                          tzinfo=timezone.utc),
                      "first_observed_at") < cutoff]


def latest_known_as_of(db: Session, *, domain: str, entity_key: str,
                       cutoff: datetime) -> Quant2ObservationLog | None:
    rows = observations_as_of(db, domain=domain,
                              entity_key=entity_key, cutoff=cutoff)
    return rows[-1] if rows else None


def update_observation(*args, **kwargs):
    raise ObservationError("observation log is append-only")


def delete_observation(*args, **kwargs):
    raise ObservationError("observation log is append-only")
