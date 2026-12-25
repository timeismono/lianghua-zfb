"""C09 coverage-expansion sample planning (planning only).

Turns the A02 sample targets (each category >= 50 candidate
subjects, ETF >= 20) into an auditable, reproducible expansion
plan over the current archive snapshot:

- Selection unit is the D02-A candidate subject: explicit
  subject_id evidence when present, otherwise the fund code itself.
  Share classes are never merged by name inference, and a candidate
  subject is never a verified independent subject without
  subject_id evidence (formal sample counts stay evidence-bound).
- Selection is deterministic and performance-blind: within each
  category, slots are allocated proportionally across lifecycle
  strata (ACTIVE / LIQUIDATED / MERGED / UNKNOWN, largest-remainder)
  and filled in sha256(seed|category|lifecycle|subject_key) order.
  Returns, scores, scale and fees never influence who is picked, so
  the plan cannot cherry-pick winners or survivors. Liquidated /
  merged subjects present in the archive are retained in their
  stratum; their absence proves nothing -- the historical
  liquidation universe has no source, so the denominator stays
  UNKNOWN and survivorship stays SURVIVORSHIP_BIAS_UNRESOLVED.
- Targets can only be raised, never lowered below the A02 floor;
  a category whose archive universe is smaller than its target
  yields INSUFFICIENT_UNIVERSE with the shortfall recorded, never
  padding from share classes or other categories.
- Batch / daily-quota arithmetic respects the conservative
  collection caps (batch <= 20, daily <= 200 subjects, interval
  >= 1s, source akshare only -- the one source authorised for
  personal research collection). Members are interleaved across
  categories so an interrupted run still covers every category.
- Planning never authorises collection: collection_authorized and
  formal_research_eligible are CHECK-locked false, member status
  is CHECK-locked PLANNED_NOT_AUTHORIZED, and assert_collection_
  authorized always raises. The first real NAV sync scope still
  needs separate owner approval; this module imports no provider
  and enqueues nothing.
- Append-only revisions chained via revision_of_id (A->B->A
  retained); identical re-creation against the latest revision
  (same parameters AND same archive snapshot) is idempotent.
  first_observed_at comes only from the trusted server clock; the
  plan is a snapshot as of creation and is never backdated.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (Quant2CoverageExpansionPlan,
                        Quant2CoverageSampleMember, Quant2Fund,
                        Quant2FundNav, Quant2FundProfileVersion)
from app.quant2.services.calendar_governance_service import (
    AuthenticatedPrincipal, _server_now_utc)
from app.quant2.services.fund_foundation_service import (
    COVERAGE_CATEGORIES, SURVIVORSHIP_MARKER, _subject_key,
    canonicalize_fund_type)

UTC = timezone.utc
RULE_VERSION = "c09-coverage-expansion-v1"
SELECTION_RULE_VERSION = "c09-stratified-hash-v1"
CATEGORIES = COVERAGE_CATEGORIES
MIN_TARGETS = {c: (20 if c == "ETF" else 50) for c in CATEGORIES}
MAX_TARGET = 500
MAX_BATCH_SIZE = 20
MAX_DAILY_QUOTA = 200
MIN_INTERVAL_SECONDS = Decimal("1")
MIN_NAV_POINTS_FLOOR = 252
ALLOWED_SOURCES = ("akshare",)
# Request-unit estimate per subject if collection were ever
# approved: NAV history + fee tiers + profile refresh. An estimate
# for budgeting only; it authorises nothing.
REQUEST_UNITS_PER_SUBJECT = 3
_LIFECYCLES = ("ACTIVE", "LIQUIDATED", "MERGED", "UNKNOWN")
_FEE_FIELDS = ("management_fee_pct", "custody_fee_pct",
               "subscription_fee_pct", "redemption_fee_pct")
_CODE = re.compile(r"^[0-9]{6}$")


class C09Disabled(ValueError):
    pass


class CollectionNotAuthorized(ValueError):
    pass


def _enabled(enabled: bool | None) -> bool:
    if enabled is not None:
        return bool(enabled)
    from app.config import settings
    return bool(settings.quant2_coverage_expansion_enabled)


def _require_enabled(enabled: bool | None) -> None:
    if not _enabled(enabled):
        raise C09Disabled(
            "c09_disabled: QUANT2_COVERAGE_EXPANSION_ENABLED=false")


def _server_now(_clock) -> datetime:
    now = _clock() if _clock else _server_now_utc()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("server_clock_must_be_aware_datetime")
    return now.astimezone(UTC)


def _hash(payload) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _strict_int(value, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field}_must_be_int")
    return value


def _clean_text(value, field: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field}_must_be_str")
    text = unicodedata.normalize("NFKC", value).strip()
    if not text or len(text) > max_len:
        raise ValueError(f"{field}_invalid_length")
    if any(unicodedata.category(ch).startswith("C") for ch in text):
        raise ValueError(f"{field}_control_characters")
    return text


def _lifecycle(raw: str | None) -> str:
    text = (raw or "").strip().upper()
    if text in ("LIQUIDATED", "TERMINATED") or "清盘" in (raw or ""):
        return "LIQUIDATED"
    if text == "MERGED" or "合并" in (raw or ""):
        return "MERGED"
    if text == "ACTIVE":
        return "ACTIVE"
    return "UNKNOWN"


def _validate_targets(targets: dict | None) -> dict:
    if targets is None:
        return dict(MIN_TARGETS)
    if not isinstance(targets, dict) or not targets:
        raise ValueError("targets_must_be_nonempty_dict")
    out = {}
    for cat, value in targets.items():
        if cat not in CATEGORIES:
            raise ValueError(f"target_category_unknown:{cat}")
        value = _strict_int(value, f"target_{cat}")
        if value < MIN_TARGETS[cat]:
            raise ValueError(
                f"target_below_a02_floor:{cat}:{value}<{MIN_TARGETS[cat]}")
        if value > MAX_TARGET:
            raise ValueError(f"target_above_cap:{cat}:{value}>{MAX_TARGET}")
        out[cat] = value
    return {c: out[c] for c in CATEGORIES if c in out}


def _candidates(db: Session) -> tuple[list[dict], dict]:
    """Candidate subjects from the archive snapshot (read-only)."""
    funds = db.scalars(select(Quant2Fund).order_by(Quant2Fund.code)).all()
    versions = {v.fund_code: v for v in db.scalars(
        select(Quant2FundProfileVersion).where(
            Quant2FundProfileVersion.valid_to.is_(None))).all()}
    nav_counts = dict(db.execute(
        select(Quant2FundNav.fund_code, func.count())
        .group_by(Quant2FundNav.fund_code)).all())
    subjects: dict[str, dict] = {}
    for fund in funds:
        if not _CODE.fullmatch(fund.code or ""):
            continue  # non-6-digit archive rows are not fund subjects
        version = versions.get(fund.code)
        category = (version.canonical_category if version else
                    canonicalize_fund_type(fund.fund_type, fund.name)
                    ["canonical_category"])
        detail = (version.detail or {}) if version is not None else {}
        key = _subject_key(fund, version)
        subj = subjects.setdefault(key, {
            "subject_key": key, "codes": [], "categories": set(),
            "verified_independent": bool(detail.get("subject_id")),
            "funds": {}})
        subj["codes"].append(fund.code)
        subj["categories"].add(category)
        subj["funds"][fund.code] = (fund, version)
    out, census = [], Counter()
    for key in sorted(subjects):
        subj = subjects[key]
        codes = sorted(subj["codes"])
        rep_code = codes[0]
        fund, version = subj["funds"][rep_code]
        if len(subj["categories"]) != 1:
            census["CATEGORY_CONFLICT"] += 1
            continue  # conflicting category evidence: never silently pick
        category = next(iter(subj["categories"]))
        census[category] += 1
        if category not in CATEGORIES:
            continue  # UNKNOWN/other-unclassified never fills a target
        fees = []
        for field in _FEE_FIELDS:
            value = getattr(version, field, None) if version else None
            if value is None:
                value = getattr(fund, field, None)
            fees.append(value)
        fee_status = ("COMPLETE" if all(v is not None for v in fees)
                      else "UNKNOWN" if all(v is None for v in fees)
                      else "INCOMPLETE")
        lifecycle = _lifecycle(
            (version.status if version else None) or fund.status)
        out.append({
            "subject_key": key, "fund_code": rep_code, "codes": codes,
            "category": category, "lifecycle_status": lifecycle,
            "verified_independent": subj["verified_independent"],
            "fee_status": fee_status,
            "legacy_nav_points": int(nav_counts.get(rep_code, 0)),
            "company": (fund.company or "").strip() or None,
        })
    snapshot = _hash([[c["subject_key"], c["fund_code"], c["category"],
                       c["lifecycle_status"], c["verified_independent"]]
                      for c in out])
    return out, {"census": dict(census), "snapshot_hash": snapshot,
                 "archive_funds": len(funds)}


def _allocate(target: int, strata_sizes: dict) -> dict:
    """Proportional largest-remainder allocation, capped per stratum,
    leftover redistributed to strata with remaining capacity."""
    total = sum(strata_sizes.values())
    take = min(target, total)
    if take <= 0 or total <= 0:
        return {k: 0 for k in strata_sizes}
    exact = {k: take * n / total for k, n in strata_sizes.items()}
    alloc = {k: min(strata_sizes[k], math.floor(exact[k]))
             for k in strata_sizes}
    leftover = take - sum(alloc.values())
    order = sorted(strata_sizes,
                   key=lambda k: (-(exact[k] - math.floor(exact[k])), k))
    while leftover > 0:
        progressed = False
        for key in order:
            if leftover <= 0:
                break
            if alloc[key] < strata_sizes[key]:
                alloc[key] += 1
                leftover -= 1
                progressed = True
        if not progressed:
            break
    # A non-empty stratum (e.g. the only liquidated subjects) must
    # not be rounded out of existence: move one slot from the
    # largest stratum. Deliberate rare-stratum coverage, recorded
    # in the gap report; proportional allocation otherwise stands.
    for key, size in strata_sizes.items():
        if size > 0 and alloc[key] == 0 and take >= len(
                [k for k, v in strata_sizes.items() if v > 0]):
            donor = max(alloc, key=lambda k: alloc[k])
            if alloc[donor] > 1:
                alloc[donor] -= 1
                alloc[key] = 1
    return alloc


def _select(candidates: list[dict], targets: dict, seed: str) -> dict:
    by_category: dict[str, list[dict]] = defaultdict(list)
    for cand in candidates:
        if cand["category"] in targets:
            by_category[cand["category"]].append(cand)
    selected: dict[str, list[dict]] = {}
    for category in CATEGORIES:
        if category not in targets:
            continue
        pool = by_category.get(category, [])
        strata: dict[str, list[dict]] = defaultdict(list)
        for cand in pool:
            strata[cand["lifecycle_status"]].append(cand)
        alloc = _allocate(targets[category],
                          {k: len(v) for k, v in strata.items()})
        picked = []
        for lifecycle in _LIFECYCLES:
            group = sorted(
                strata.get(lifecycle, []),
                key=lambda c: hashlib.sha256(
                    f"{seed}|{category}|{lifecycle}|{c['subject_key']}"
                    .encode("utf-8")).hexdigest())
            picked.extend(group[:alloc.get(lifecycle, 0)])
        picked.sort(key=lambda c: hashlib.sha256(
            f"{seed}|{category}|{c['lifecycle_status']}|{c['subject_key']}"
            .encode("utf-8")).hexdigest())
        for rank, cand in enumerate(picked):
            cand = dict(cand, category_rank=rank)
            picked[rank] = cand
        selected[category] = picked
    return selected


def _gap_report(targets: dict, candidates: list[dict],
                selected: dict, min_nav_points: int) -> dict:
    universe = Counter(c["category"] for c in candidates)
    gap = {}
    for category, target in targets.items():
        picked = selected.get(category, [])
        companies = Counter(c["company"] for c in picked if c["company"])
        gap[category] = {
            "target": target,
            "archive_candidate_subjects": universe.get(category, 0),
            "selected_candidate_subjects": len(picked),
            "shortfall": max(0, target - len(picked)),
            "selected_verified_independent": sum(
                1 for c in picked if c["verified_independent"]),
            "verified_shortfall": max(0, target - sum(
                1 for c in picked if c["verified_independent"])),
            "selected_by_lifecycle": dict(Counter(
                c["lifecycle_status"] for c in picked)),
            "fee_complete_selected": sum(
                1 for c in picked if c["fee_status"] == "COMPLETE"),
            "legacy_nav_ge_min_selected": sum(
                1 for c in picked
                if c["legacy_nav_points"] >= min_nav_points),
            "max_company_share": (
                round(max(companies.values()) / len(picked), 4)
                if picked and companies else None),
            "denominator_status": "UNKNOWN",
        }
    return gap


def _plan_out(db: Session, plan: Quant2CoverageExpansionPlan,
              created: bool | None = None) -> dict:
    members = db.scalars(select(Quant2CoverageSampleMember).where(
        Quant2CoverageSampleMember.plan_id == plan.id).order_by(
            Quant2CoverageSampleMember.selection_rank)).all()
    integrity = _verify_integrity(plan, members)
    out = {
        "id": plan.id, "name": plan.name,
        "version_seq": plan.version_seq,
        "revision_of_id": plan.revision_of_id,
        "source": plan.source,
        "selection_rule_version": plan.selection_rule_version,
        "seed": plan.seed, "targets": plan.targets,
        "scope_complete": set(plan.targets or {}) == set(CATEGORIES),
        "batch_size": plan.batch_size,
        "daily_quota_subjects": plan.daily_quota_subjects,
        "min_interval_seconds": str(plan.min_interval_seconds),
        "min_nav_points": plan.min_nav_points,
        "status": plan.status,
        "coverage_status": "PARTIAL",
        "denominator_status": plan.denominator_status,
        "survivorship_status": plan.survivorship_status,
        "archive_snapshot_hash": plan.archive_snapshot_hash,
        "member_count": plan.member_count,
        "estimated_days": (math.ceil(plan.member_count
                                     / plan.daily_quota_subjects)
                           if plan.member_count else 0),
        "estimated_request_units": (plan.member_count
                                    * REQUEST_UNITS_PER_SUBJECT),
        "request_units_per_subject": REQUEST_UNITS_PER_SUBJECT,
        "collection_authorized": False,
        "formal_research_eligible": False,
        "formal_research_status": "BLOCKED",
        "model_weight": 0,
        "created_by": plan.created_by,
        "first_observed_at": (
            (plan.first_observed_at if plan.first_observed_at.tzinfo
             else plan.first_observed_at.replace(tzinfo=UTC))
            .isoformat() if plan.first_observed_at else None),
        "payload_hash": plan.payload_hash,
        "integrity_status": integrity,
        "gap": (plan.detail or {}).get("gap", {}),
        "members": [{
            "subject_key": m.subject_key, "fund_code": m.fund_code,
            "category": m.category,
            "lifecycle_status": m.lifecycle_status,
            "verified_independent": m.verified_independent,
            "fee_status": m.fee_status,
            "legacy_nav_points": m.legacy_nav_points,
            "legacy_nav_basis": "LEGACY_UNVERIFIED",
            "selection_rank": m.selection_rank,
            "category_rank": m.category_rank,
            "batch_no": m.batch_no, "day_offset": m.day_offset,
            "status": m.status,
        } for m in members],
    }
    if created is not None:
        out["created"] = created
    return out


def _member_hash(plan_payload_seed: str, member: dict) -> str:
    return _hash([plan_payload_seed, member["subject_key"],
                  member["fund_code"], member["category"],
                  member["lifecycle_status"],
                  member["verified_independent"], member["fee_status"],
                  member["legacy_nav_points"], member["selection_rank"],
                  member["category_rank"], member["batch_no"],
                  member["day_offset"]])


def _verify_integrity(plan, members) -> str:
    """Read-back revalidation: direct-SQL tampering must not read
    back as a valid plan (it stays usable for nothing anyway --
    collection is never authorised at this layer)."""
    try:
        targets = _validate_targets(plan.targets)
    except ValueError:
        return "INVALID"
    if plan.collection_authorized or plan.formal_research_eligible:
        return "INVALID"
    if plan.denominator_status != "UNKNOWN":
        return "INVALID"
    if len(members) != plan.member_count:
        return "INVALID"
    per_day = Counter(m.day_offset for m in members)
    per_batch = Counter(m.batch_no for m in members)
    if per_day and max(per_day.values()) > plan.daily_quota_subjects:
        return "INVALID"
    if per_batch and max(per_batch.values()) > plan.batch_size:
        return "INVALID"
    ranks = [m.selection_rank for m in members]
    if sorted(ranks) != list(range(len(members))):
        return "INVALID"
    gap = (plan.detail or {}).get("gap") or {}
    if set(gap) != set(targets):
        return "INVALID"
    per_category = Counter(m.category for m in members)
    for category, target in targets.items():
        entry = gap.get(category) or {}
        if entry.get("target") != target:
            return "INVALID"
        if entry.get("selected_candidate_subjects") != \
                per_category.get(category, 0):
            return "INVALID"
        if entry.get("shortfall") != max(
                0, target - per_category.get(category, 0)):
            return "INVALID"
        if entry.get("denominator_status") != "UNKNOWN":
            return "INVALID"
    for m in members:
        if m.category not in targets or m.status != "PLANNED_NOT_AUTHORIZED":
            return "INVALID"
        expect = _member_hash(plan.payload_hash, {
            "subject_key": m.subject_key, "fund_code": m.fund_code,
            "category": m.category,
            "lifecycle_status": m.lifecycle_status,
            "verified_independent": m.verified_independent,
            "fee_status": m.fee_status,
            "legacy_nav_points": m.legacy_nav_points,
            "selection_rank": m.selection_rank,
            "category_rank": m.category_rank,
            "batch_no": m.batch_no, "day_offset": m.day_offset})
        if expect != m.member_hash:
            return "INVALID"
    return "VALID"


def status(db: Session) -> dict:
    candidates, meta = _candidates(db)
    universe = Counter(c["category"] for c in candidates)
    plans = db.scalar(select(func.count()).select_from(
        Quant2CoverageExpansionPlan)) or 0
    return {
        "rule_version": RULE_VERSION,
        "enabled": _enabled(None),
        "status": "PARTIAL",
        "coverage_status": "PARTIAL",
        "denominator_status": "UNKNOWN",
        "survivorship_status": SURVIVORSHIP_MARKER,
        "formal_research_status": "BLOCKED",
        "model_weight": 0,
        "collection_authorized": False,
        "min_targets": dict(MIN_TARGETS),
        "caps": {"max_batch_size": MAX_BATCH_SIZE,
                 "max_daily_quota_subjects": MAX_DAILY_QUOTA,
                 "min_interval_seconds": str(MIN_INTERVAL_SECONDS),
                 "allowed_sources": list(ALLOWED_SOURCES)},
        "archive_candidate_subjects": {
            c: universe.get(c, 0) for c in CATEGORIES},
        "archive_census": meta["census"],
        "archive_snapshot_hash": meta["snapshot_hash"],
        "plans": plans,
        "note": "planning only; first real NAV sync scope needs "
                "separate owner approval; candidate subjects are "
                "not verified independent subjects without "
                "subject_id evidence",
    }


def create_plan(db: Session, *, name: str, seed: str,
                targets: dict | None = None, source: str = "akshare",
                batch_size: int = MAX_BATCH_SIZE,
                daily_quota_subjects: int = MAX_DAILY_QUOTA,
                min_interval_seconds=MIN_INTERVAL_SECONDS,
                min_nav_points: int = MIN_NAV_POINTS_FLOOR,
                revision_of_id: str | None = None,
                principal: AuthenticatedPrincipal,
                enabled: bool | None = None, _clock=None) -> dict:
    _require_enabled(enabled)
    if not isinstance(principal, AuthenticatedPrincipal):
        raise ValueError("principal_must_be_authenticated_principal")
    principal.require_authenticated()
    name = _clean_text(name, "name", 200)
    seed = _clean_text(seed, "seed", 120)
    if source not in ALLOWED_SOURCES:
        raise ValueError(f"source_not_authorised:{source}")
    targets = _validate_targets(targets)
    batch_size = _strict_int(batch_size, "batch_size")
    daily_quota_subjects = _strict_int(daily_quota_subjects,
                                       "daily_quota_subjects")
    min_nav_points = _strict_int(min_nav_points, "min_nav_points")
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError("batch_size_above_conservative_cap")
    if not 1 <= daily_quota_subjects <= MAX_DAILY_QUOTA:
        raise ValueError("daily_quota_above_conservative_cap")
    if batch_size > daily_quota_subjects:
        raise ValueError("batch_size_exceeds_daily_quota")
    if isinstance(min_interval_seconds, bool) or not isinstance(
            min_interval_seconds, (int, float, Decimal)):
        raise ValueError("min_interval_seconds_must_be_number")
    interval = Decimal(str(min_interval_seconds))
    if interval < MIN_INTERVAL_SECONDS or interval > Decimal("3600"):
        raise ValueError("min_interval_seconds_out_of_bounds")
    if min_nav_points < MIN_NAV_POINTS_FLOOR:
        raise ValueError("min_nav_points_below_floor")

    candidates, meta = _candidates(db)
    selected = _select(candidates, targets, seed)
    gap = _gap_report(targets, candidates, selected, min_nav_points)
    # Interleave categories round-robin by category_rank so early
    # batches already span every category.
    ordered = []
    max_rank = max((len(v) for v in selected.values()), default=0)
    for rank in range(max_rank):
        for category in CATEGORIES:
            picked = selected.get(category, [])
            if rank < len(picked):
                ordered.append(picked[rank])
    members = []
    for index, cand in enumerate(ordered):
        members.append(dict(
            cand, selection_rank=index,
            batch_no=index // batch_size,
            day_offset=index // daily_quota_subjects))
    plan_status = ("INSUFFICIENT_UNIVERSE"
                   if any(g["shortfall"] > 0 for g in gap.values())
                   else "TARGET_SELECTED_CANDIDATE")
    payload = {
        "name": name, "seed": seed, "source": source,
        "selection_rule_version": SELECTION_RULE_VERSION,
        "targets": targets, "batch_size": batch_size,
        "daily_quota_subjects": daily_quota_subjects,
        "min_interval_seconds": str(interval),
        "min_nav_points": min_nav_points,
        "archive_snapshot_hash": meta["snapshot_hash"],
        "members": [[m["subject_key"], m["fund_code"], m["category"]]
                    for m in members],
    }
    payload_hash = _hash(payload)
    plan_key = _hash(["c09-plan", name.casefold()])
    latest = db.scalar(select(Quant2CoverageExpansionPlan).where(
        Quant2CoverageExpansionPlan.plan_key == plan_key).order_by(
            Quant2CoverageExpansionPlan.version_seq.desc()))
    if latest is not None and latest.payload_hash == payload_hash \
            and revision_of_id in (None, latest.id):
        return _plan_out(db, latest, created=False)
    if latest is not None and revision_of_id != latest.id:
        raise ValueError("revision_of_must_point_at_latest_plan")
    if latest is None and revision_of_id is not None:
        raise ValueError("revision_of_unknown_plan")
    now = _server_now(_clock)
    plan = Quant2CoverageExpansionPlan(
        plan_key=plan_key,
        version_seq=(latest.version_seq + 1) if latest else 1,
        revision_of_id=latest.id if latest else None,
        name=name, source=source,
        selection_rule_version=SELECTION_RULE_VERSION, seed=seed,
        targets=targets, batch_size=batch_size,
        daily_quota_subjects=daily_quota_subjects,
        min_interval_seconds=interval, min_nav_points=min_nav_points,
        status=plan_status, denominator_status="UNKNOWN",
        survivorship_status=SURVIVORSHIP_MARKER,
        archive_snapshot_hash=meta["snapshot_hash"],
        member_count=len(members), collection_authorized=False,
        formal_research_eligible=False,
        created_by=principal.principal_id, first_observed_at=now,
        payload_hash=payload_hash,
        detail={"gap": gap, "archive_census": meta["census"],
                "archive_funds": meta["archive_funds"]})
    try:
        db.add(plan)
        db.flush()
        for m in members:
            db.add(Quant2CoverageSampleMember(
                plan_id=plan.id, subject_key=m["subject_key"],
                fund_code=m["fund_code"], category=m["category"],
                lifecycle_status=m["lifecycle_status"],
                verified_independent=m["verified_independent"],
                fee_status=m["fee_status"],
                legacy_nav_points=m["legacy_nav_points"],
                selection_rank=m["selection_rank"],
                category_rank=m["category_rank"],
                batch_no=m["batch_no"], day_offset=m["day_offset"],
                status="PLANNED_NOT_AUTHORIZED",
                member_hash=_member_hash(payload_hash, m),
                detail={"codes": m["codes"], "company": m["company"]}))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("plan_concurrent_conflict_retry") from exc
    db.refresh(plan)
    return _plan_out(db, plan, created=True)


def get_plan(db: Session, plan_id: str, *,
             enabled: bool | None = None) -> dict:
    _require_enabled(enabled)
    plan = db.get(Quant2CoverageExpansionPlan, plan_id)
    if plan is None:
        raise ValueError("plan_not_found")
    return _plan_out(db, plan)


def assert_collection_authorized(db: Session, plan_id: str) -> None:
    """Always raises at this layer: a C09 plan never authorises
    collection. Owner approval of the first real NAV sync scope
    (source path, budget, categories) is a separate decision that
    this framework deliberately cannot grant itself."""
    plan = db.get(Quant2CoverageExpansionPlan, plan_id)
    if plan is None:
        raise ValueError("plan_not_found")
    raise CollectionNotAuthorized(
        "collection_not_authorized: C09 plan is planning only; "
        "owner approval of collection scope/budget required; "
        "formal research BLOCKED, weight 0")
