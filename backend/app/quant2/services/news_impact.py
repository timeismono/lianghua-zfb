"""S02.3-E03/E04 event direction + fund-holding impact propagation.

Research layer ONLY: impact_score is an explainable research quantity,
isolated from formal fund scoring and never a buy/sell signal. Mention
count is never equated with return impact; the score is

  weight_fraction * direction_score * event_intensity
  * news_credibility * identity_confidence * disclosure_factor

with every component recorded. UNKNOWN-market or AMBIGUOUS same-name
identity caps confidence and makes the row signal-ineligible; an
undisclosed holding (disclosed_on NULL) keeps available_at NULL and is
likewise ineligible for backtest/high-confidence use.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2NewsEntityLink, Quant2NewsEvent,
                        Quant2NewsFundImpact, Quant2NewsItem,
                        Quant2NewsSentiment)
from . import time_engine

MODEL_NAME, MODEL_VERSION = "rule_baseline", "impact-v1"
CONFIDENCE_CAP_UNCERTAIN_IDENTITY = 0.4


def direction_of(score: float) -> str:
    return "positive" if score > 0.1 else "negative" if score < -0.1 else "neutral"


def news_credibility(item: Quant2NewsItem) -> tuple[float, dict]:
    """Source/content credibility in (0,1]; metadata-only and unknown
    publication time reduce it. Never fabricated upward."""
    basis = (item.raw or {}).get("content_basis", "metadata_only")
    cred = 0.7 if basis == "metadata_only" else 0.85
    parts = {"content_basis": basis, "base": cred}
    if item.published_at is None:
        cred *= 0.8
        parts["published_unknown_factor"] = 0.8
    if item.duplicate_of:
        cred *= 0.5
        parts["duplicate_factor"] = 0.5
    return round(cred, 4), parts


def compute_fund_impacts(db: Session, item: Quant2NewsItem) -> list[Quant2NewsFundImpact]:
    """Propagate one news item through holding links to funds.
    Idempotent per (news, fund, security, model_version); event-cluster
    duplicates produce no new impact (event dedup)."""
    if item.duplicate_of:
        return []  # duplicate news: same event, counted once at origin
    sentiment = db.scalar(select(Quant2NewsSentiment).where(
        Quant2NewsSentiment.news_id == item.id,
        Quant2NewsSentiment.scope == "overall"))
    score = float(sentiment.sentiment_score) if sentiment else 0.0
    sent_conf = float(sentiment.confidence) if sentiment else 0.3
    events = list(db.scalars(select(Quant2NewsEvent).where(
        Quant2NewsEvent.news_id == item.id)))
    intensity = max((float(e.intensity) for e in events), default=abs(score))
    event_types = sorted({e.event_type for e in events})
    industries = [l.entity_id for l in db.scalars(select(Quant2NewsEntityLink).where(
        Quant2NewsEntityLink.news_id == item.id,
        Quant2NewsEntityLink.entity_type == "industry"))]
    cred, cred_parts = news_credibility(item)
    avail = time_engine.classify_availability(item.published_at, item.fetched_at)
    # Prefer stored availability (first observation at ingest).
    news_available = item.available_at or avail.available_at
    news_basis = item.available_at_basis if item.available_at else avail.basis

    fund_links = list(db.scalars(select(Quant2NewsEntityLink).where(
        Quant2NewsEntityLink.news_id == item.id,
        Quant2NewsEntityLink.entity_type == "fund",
        Quant2NewsEntityLink.relation_type == "holds_mentioned_company")))
    out: list[Quant2NewsFundImpact] = []
    for link in fund_links:
        evidence = link.evidence or ""
        ambiguous = "AMBIGUOUS" in evidence
        unknown_market = ("market UNKNOWN" in evidence
                          or "UNKNOWN (legacy" in evidence
                          or "(UNKNOWN:" in evidence)
        weight_pct = float(link.exposure_weight) if link.exposure_weight is not None else 0.0
        disclosed_known = link.available_at_basis == time_engine.BASIS_DISCLOSED_ON
        disclosure_factor = 1.0 if disclosed_known else 0.5
        if "holding_freshness=expired" in evidence:
            disclosure_factor *= 0.6
        identity_conf = float(link.confidence)
        impact = ((weight_pct / 100.0) * score * max(intensity, 0.0)
                  * cred * identity_conf * disclosure_factor)
        confidence = min(identity_conf, sent_conf, cred)
        eligible = disclosed_known and not ambiguous and not unknown_market
        if ambiguous or unknown_market:
            confidence = min(confidence, CONFIDENCE_CAP_UNCERTAIN_IDENTITY)
        # Holding-link available_at already encodes disclosed_on gating.
        link_available = link.available_at
        timing = time_engine.signal_timing(
            link_available, link.available_at_basis)
        if not eligible:
            # No execution claim for ineligible rows.
            execution_date = confirm_date = None
            signal_created = None
        else:
            execution_date = timing.execution_date
            confirm_date = timing.confirm_date
            signal_created = timing.signal_created_at
        # security_id is embedded in evidence by the linker; recover it
        # for the unique key (format holds Name(MARKET:CODE)).
        security_id = None
        if "(" in evidence and ")" in evidence:
            cand = evidence.split("(", 1)[1].split(")", 1)[0]
            if ":" in cand and len(cand) <= 48:
                security_id = cand
        existing = db.scalar(select(Quant2NewsFundImpact).where(
            Quant2NewsFundImpact.news_id == item.id,
            Quant2NewsFundImpact.fund_code == link.entity_id,
            Quant2NewsFundImpact.security_id == security_id,
            Quant2NewsFundImpact.model_version == MODEL_VERSION))
        if existing is not None:
            out.append(existing)
            continue
        row = Quant2NewsFundImpact(
            news_id=item.id, fund_code=link.entity_id, security_id=security_id,
            industry=industries[0] if industries else None,
            direction=direction_of(score),
            impact_score=Decimal(str(round(impact, 8))),
            confidence=Decimal(str(round(confidence, 4))),
            signal_eligible=eligible,
            components={
                "weight_pct": weight_pct, "direction_score": score,
                "event_intensity": intensity, "event_types": event_types,
                "news_credibility": cred, "credibility_parts": cred_parts,
                "identity_confidence": identity_conf,
                "disclosure_factor": disclosure_factor,
                "disclosed_known": disclosed_known,
                "ambiguous_identity": ambiguous,
                "unknown_market": unknown_market,
                "industries": industries,
                "news_available_at_basis": news_basis,
                "ingestion_mode": item.ingestion_mode,
                "formula": "weight/100*direction*intensity*credibility"
                           "*identity_conf*disclosure_factor",
                "research_only": True,
                "calendar_status": timing.calendar_status,
                "calendar_basis": timing.calendar_basis,
                # R1: execution_date safety marking, persisted with row.
                "execution_date_research_only": timing.research_only,
                "execution_date_verified": timing.execution_date_verified,
                "formal_use_allowed": timing.formal_use_allowed,
                "note": "not formal scoring, not a trading signal; "
                        "mention count != return impact",
            },
            signal_created_at=signal_created,
            available_at=link_available,
            available_at_basis=link.available_at_basis,
            execution_date=execution_date, confirm_date=confirm_date,
            calendar_basis=timing.calendar_basis,
            model_name=MODEL_NAME, model_version=MODEL_VERSION)
        db.add(row)
        db.flush()
        out.append(row)
    return out
