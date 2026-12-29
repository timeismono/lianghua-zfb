"""S10 system-level acceptance framework (read-only, default off).

Aggregates engineering / data / research / product / safety checks into
one honest verdict. Statuses are derived server-side from live config,
the C01 research gate and the Alembic revision graph, plus a
code-versioned evidence registry for sealed stages. Callers cannot
inject a status: ``evaluate()`` takes no status input, so no client
parameter, switch or identity can manufacture a PASS. Aggregation never
upgrades: any required BLOCKED/UNKNOWN keeps the system
NOT_READY_FOR_FORMAL_USE, and engineering PASS never implies data,
research or live readiness. Model weights stay 0; no order path exists.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.config import settings
from . import research_gate_service as gate

RULE_VERSION = "s10-v1"
PASS, PARTIAL, BLOCKED, UNKNOWN, NOT_RUN = (
    "PASS", "PARTIAL", "BLOCKED", "UNKNOWN", "NOT_RUN")
_SEVERITY = {PASS: 0, PARTIAL: 1, NOT_RUN: 2, UNKNOWN: 3, BLOCKED: 4}

FEATURE_SWITCHES = (
    "quant_enabled", "quant2_enabled", "quant2_scheduler_enabled",
    "akshare_enabled", "tushare_enabled", "news_enabled",
    "news_scheduler_enabled", "finnhub_enabled", "news_llm_enabled",
    "quant2_cross_source_enabled", "quant2_sim_enabled",
    "quant2_quality_enabled", "quant2_observation_enabled",
    "quant2_allocation_enabled", "quant2_simulation_enabled",
    "quant2_recommendation_enabled", "quant2_etf_tracking_enabled",
    "quant2_industry_enabled", "quant2_commodity_enabled",
    "quant2_system_acceptance_enabled",
    "quant2_corp_action_evidence_enabled",
    "quant2_coverage_expansion_enabled",
    "quant2_calendar_evidence_intake_enabled",
    "quant2_product_nav_enabled",
    "quant2_product_nav_ondemand_enabled",
)

# Code-versioned evidence registry: sealed-stage engineering evidence and
# the data/research limits that remain. Changing a status here is a code
# change requiring review + re-acceptance, never a runtime input.
EVIDENCE_CHECKS = (
    {"id": "eng.sealed_stages", "layer": "engineering", "required": True,
     "status": PASS,
     "evidence": "tags d01.2/d02-a/b01-b06/c01-final; owner Docker PG",
     "detail": "engineering seals only; data limits below unchanged"},
    {"id": "data.coverage", "layer": "data", "required": True,
     "status": PARTIAL, "evidence": "B5/B6/B7 business-DB audit PARTIAL",
     "detail": "business NAV/ETF/index/stock/impacts NO_DATA"},
    {"id": "data.cross_source_verified", "layer": "data",
     "required": True, "status": BLOCKED,
     "evidence": "C03 sample 79/79 exact PENDING_VERIFICATION",
     "detail": "real VERIFIED=0; independence UNKNOWN"},
    {"id": "data.authoritative_calendar", "layer": "data",
     "required": True, "status": UNKNOWN,
     "evidence": "BSE/NASDAQ 2026 obtained, not admitted; NYSE body",
     "detail": "original admission + lineage migration pending"},
    {"id": "research.factor_validation", "layer": "research",
     "required": True, "status": BLOCKED,
     "evidence": "S02.2 accepted negative: 704 tries, none FDR-sig",
     "detail": "scoring EXPERIMENTAL descriptive, weight 0"},
    {"id": "research.news_labels", "layer": "research",
     "required": True, "status": NOT_RUN,
     "evidence": "human labels 0/260",
     "detail": "sentiment isolated, never a signal"},
    {"id": "product.minute_monitor", "layer": "product",
     "required": False, "status": BLOCKED,
     "evidence": "no compliant minute source",
     "detail": "page shows BLOCKED, no fake data"},
    {"id": "product.pages_api", "layer": "product", "required": True,
     "status": PARTIAL, "evidence": "S08 API+pages, switches default off",
     "detail": "DISABLED states honest; owner device check pending"},
)


def _check(cid, layer, required, status, evidence, detail):
    return {"id": cid, "layer": layer, "required": bool(required),
            "status": status, "evidence": evidence, "detail": detail}


def alembic_heads(versions_dir: Path | None = None) -> list[str]:
    """Heads of the on-disk revision graph (single head expected)."""
    root = versions_dir or (
        Path(__file__).resolve().parents[3] / "alembic" / "versions")
    revisions, downs = {}, set()
    for path in sorted(root.glob("*.py")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        rev = re.search(r'^revision[^=]*=\s*["\']([^"\']+)["\']',
                        text, re.M)
        if not rev:
            continue
        revisions[rev.group(1)] = path.name
        down = re.search(r'^down_revision[^=]*=\s*["\']([^"\']+)["\']',
                         text, re.M)
        if down:
            downs.add(down.group(1))
    return sorted(set(revisions) - downs)


def _live_checks() -> list[dict]:
    on = [s for s in FEATURE_SWITCHES if getattr(settings, s, False)]
    checks = [_check(
        "safety.switches_default_off", "safety", True,
        PASS if not on else PARTIAL,
        "live settings inspection",
        "all feature switches off" if not on
        else f"enabled in this process: {','.join(on)}")]
    heads = alembic_heads()
    checks.append(_check(
        "eng.alembic_single_head", "engineering", True,
        PASS if len(heads) == 1 else BLOCKED,
        "on-disk revision graph", f"heads={heads}"))
    gates = gate.GLOBAL_GATES
    checks.append(_check(
        "research.formal_gate", "research", True,
        BLOCKED if gates.get("FORMAL_RESEARCH") == "BLOCKED" else UNKNOWN,
        "C01 research_gate_service.GLOBAL_GATES",
        "formal research hard-blocked at service layer"))
    checks.append(_check(
        "safety.live_trading", "safety", True,
        BLOCKED if gates.get("LIVE_TRADING") == "BLOCKED" else UNKNOWN,
        "C01 gate + no broker/order code path",
        "simulation/decision/accounting only"))
    checks.append(_check(
        "research.model_weights", "research", True, PASS,
        "product/factor/screener API constants",
        "qlib=0 chronos=0 until out-of-sample validation"))
    return checks


def evaluate() -> dict:
    """Full S10 verdict. No caller input; never upgrades a status."""
    if not settings.quant2_system_acceptance_enabled:
        return {"status": "DISABLED", "rule_version": RULE_VERSION,
                "switch": "quant2_system_acceptance_enabled",
                "overall": "NOT_EVALUATED", "checks": [],
                "model_weights": {"qlib": 0, "chronos": 0},
                "gate": gate.gate_payload(gate.FORMAL_BACKTEST_MODEL)}
    checks = _live_checks() + [dict(c) for c in EVIDENCE_CHECKS]
    required = [c for c in checks if c["required"]]
    worst = max(required, key=lambda c: _SEVERITY[c["status"]])
    layers = {}
    for layer in ("engineering", "data", "research", "product",
                  "safety"):
        items = [c for c in checks if c["layer"] == layer]
        layers[layer] = max(
            items, key=lambda c: _SEVERITY[c["status"]])["status"] \
            if items else NOT_RUN
    ready = all(c["status"] == PASS for c in required)
    return {
        "status": "EVALUATED", "rule_version": RULE_VERSION,
        "overall": "READY" if ready else "NOT_READY_FOR_FORMAL_USE",
        "blocking_check": None if ready else worst["id"],
        "layers": layers, "checks": checks,
        "counts": {s: sum(1 for c in checks if c["status"] == s)
                   for s in _SEVERITY},
        "model_weights": {"qlib": 0, "chronos": 0},
        "gate": gate.gate_payload(gate.FORMAL_BACKTEST_MODEL),
    }
