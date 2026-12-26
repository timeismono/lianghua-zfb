"""C21 remaining exchange-official commodity lineage + sample.

DCE/CZCE/INE/GFEX official daily lineage registered in catalog
only (21 -> 25): authorization UNVERIFIED, independence UNKNOWN,
units UNKNOWN, SINGLE_CONTRACT. DCE probe was BLOCKED both
egress (VM timeout, PC HTTP 412 anti-bot, never bypassed) and
carries no numeric sample. CZCE SR705 / INE SC2702 / GFEX
SI2702 max-open-interest contracts matched sina main-continuous
OHLC/settle exactly over 2026-12-24/25 (INE volume off by 2
and 5, retained). Agreement never grants VERIFIED; the new 4
records are NOT seeded into the business DB this round (only
the C20 commodity 3 are, per owner approval).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.quant2.services import cross_source_service as xs

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 15, 30, tzinfo=UTC)
C21_IDS = ("akshare_dce_daily", "akshare_czce_daily",
           "akshare_ine_daily", "akshare_gfex_daily")
C20_IDS = ("akshare_sina_futures_main", "akshare_em_futures",
           "akshare_shfe_daily")


def _c21():
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
            if r["provider_id"] in C21_IDS}


def _rows(*specs):
    return [{"trade_date": d, "open": o, "high": h, "low": lo,
             "close": c, "volume": v, "amount": a,
             "open_interest": oi}
            for d, o, h, lo, c, v, a, oi in specs]


def test_c21_catalog_exchange_official_unknowns():
    assert len(xs.SOURCE_LINEAGE) == 26  # 21 prior + 4 C21 +1 C22 sw
    recs = _c21()
    assert set(recs) == set(C21_IDS)
    assert {r["provider_id"] for r in xs.SOURCE_LINEAGE
            if r["data_domain"] == "COMMODITY"} == \
        set(C20_IDS) | set(C21_IDS)
    expect = {"akshare_dce_daily": ("dce", "futures_daily_dce",
                                    "CN_DCE"),
              "akshare_czce_daily": ("czce", "futures_daily_czce",
                                     "CN_CZCE"),
              "akshare_ine_daily": ("ine", "futures_daily_ine",
                                    "CN_INE"),
              "akshare_gfex_daily": ("gfex", "futures_daily_gfex",
                                     "CN_GFEX")}
    for pid, rec in recs.items():
        upstream, interface, market = expect[pid]
        assert rec["upstream_source_id"] == upstream
        assert rec["interface"] == interface
        assert rec["supported_markets"] == [market]
        assert rec["source_role"] == "OFFICIAL"
        assert rec["semantic_basis"] == "SINGLE_CONTRACT"
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert rec["revision_policy"] == "UNKNOWN"
        for unit in ("price", "volume", "amount",
                     "open_interest"):
            assert rec["units"][unit] == "UNKNOWN", (pid, unit)
        assert "formal admission needs owner" in \
            rec["detail"]["gaps"]
        assert not rec.get("independence_evidence_ref")


def test_c21_dce_blocked_record_honest_no_sample():
    rec = _c21()["akshare_dce_daily"]
    assert "BLOCKED" in rec["source_ref"]
    assert "412" in rec["source_ref"]
    assert "never bypassed" in rec["detail"]["gaps"]
    assert "no numeric sample" in rec["detail"]["gaps"]
    # The other three carry real probe row counts, DCE none.
    for pid in ("akshare_czce_daily", "akshare_ine_daily",
                "akshare_gfex_daily"):
        assert "OK" in _c21()[pid]["source_ref"]


def test_c21_seed_idempotent_pairs_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for official in C21_IDS:
            pair = xs.independence_assessment(
                db, "akshare_sina_futures_main", official,
                "COMMODITY", cutoff)
            assert pair["status"] == "UNKNOWN", official
            assert pair["independent_source_count"] is None
        # Official-vs-official is likewise UNKNOWN, never an
        # independent-source count by label alone.
        pair = xs.independence_assessment(
            db, "akshare_czce_daily", "akshare_ine_daily",
            "COMMODITY", cutoff)
        assert pair["status"] == "UNKNOWN"
        assert pair["independent_source_count"] is None


def test_c21_compare_sr_si_exact_sample_pending():
    # Probe values 2026-12-24/25: sina SR0 vs CZCE SR705.
    sina = _rows(
        ("2026-12-24", "5169", "5183", "5130", "5131",
         "315579", None, "578524"),
        ("2026-12-25", "5123", "5123", "5090", "5101",
         "344779", None, "613119"))
    czce = _rows(
        ("2026-12-24", "5169", "5183", "5130", "5131",
         "315579", "1627629.31", "578524"),
        ("2026-12-25", "5123", "5123", "5090", "5101",
         "344779", "1760179.47", "613119"))
    out = xs.compare_commodity_daily_sample(
        sina, czce, left_source="akshare_sina_futures_main",
        right_source="akshare_czce_daily",
        price_tolerance=Decimal("1"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="SINGLE_CONTRACT")
    for field in ("open", "high", "low", "close"):
        assert out["fields"][field]["counts"]["EXACT"] == 2
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert "BASIS_MISMATCH" in out["blockers"]
    assert "ROLLOVER_EVIDENCE_MISSING" in out["blockers"]
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]


def test_c21_compare_sc_volume_diff_retained_unresolved():
    # Probe values: sina SC0 volume 93285/56461 vs INE SC2702
    # 93287/56466 (off by 2 and 5); OHLC exact at tick 0.1.
    sina = _rows(
        ("2026-12-24", "578.2", "580.6", "564.2", "568.0",
         "93285", None, "30304"),
        ("2026-12-25", "568.0", "570.4", "563.6", "568.0",
         "56461", None, "30776"))
    ine = _rows(
        ("2026-12-24", "578.2", "580.6", "564.2", "568",
         "93287", "5342930.16", "30304"),
        ("2026-12-25", "568", "570.4", "563.6", "568",
         "56466", "3202199.78", "30776"))
    out = xs.compare_commodity_daily_sample(
        sina, ine, left_source="akshare_sina_futures_main",
        right_source="akshare_ine_daily",
        price_tolerance=Decimal("0.1"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="SINGLE_CONTRACT")
    for field in ("open", "high", "low", "close"):
        assert out["fields"][field]["counts"]["EXACT"] == 2
    # Volume unit unverified: diff retained in evidence, never
    # compared away and never EXACT by tolerance.
    assert out["volume_amount"]["volume"]["status"] == \
        "UNRESOLVED"
    assert out["volume_amount"]["open_interest"]["status"] == \
        "UNRESOLVED"
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c21_business_seed_scope_is_c20_three_only():
    # Owner approval this round seeds exactly the C20 commodity
    # 3 into the business DB; the C21 official 4 stay catalog
    # only pending a separate decision.
    commodity = {r["provider_id"] for r in xs.SOURCE_LINEAGE
                 if r["data_domain"] == "COMMODITY"}
    assert commodity - set(C20_IDS) == set(C21_IDS)
    assert not (set(C20_IDS) & set(C21_IDS))
    for pid in C21_IDS:
        assert "formal admission needs owner" in \
            _c21()[pid]["detail"]["gaps"]
