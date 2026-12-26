"""C24 corp-action/NAV/factor lineage seed + NAV second-source probe.

Owner approval (2026-12-27): corporate-action (cninfo/sina/em_fhps
dividend), fund-NAV (eastmoney/efunds/foresight) and adjust-factor
(akshare_sina_factor) lineage records seed into the business DB
(prior 16 -> 23) -- UNVERIFIED/UNKNOWN unchanged, no VERIFIED, no
formal use, no collection admission. nffund_official_nav stays
catalog-only (C03 BLOCKED, no successful observation -- evidence
not prepared), as do akshare_em (push2 rate-limited, no sample)
and tushare (BLOCKED, no registration decision): catalog-only 3
of 26. C24 NAV probe (PC egress 2026-12-27): efunds official CDN
vs eastmoney pingzhongdata, 110011 continuity + 005827/110022
expansion, 60 common dates each -- unit NAV 179 EXACT + 1
WITHIN_PRECISION (eastmoney float repr 3.9878999999999998) + 0
CONFLICT, accumulated NAV 180/180 EXACT. Agreement stays
PENDING_VERIFICATION; formal_use_allowed False.
"""
from datetime import datetime, timedelta, timezone

from app.quant2.services import cross_source_service as xs

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
C24_SEED_IDS = ("akshare_cninfo_dividend", "akshare_sina_dividend",
                "akshare_em_fhps", "eastmoney_fund_nav",
                "efunds_official_nav", "foresightfund_official_nav",
                "akshare_sina_factor")
PRIOR_SEEDED = ("akshare_sina_index", "akshare_csindex",
                "akshare_cni", "akshare_em_etf",
                "akshare_sina_etf",
                "akshare_sina_futures_main",
                "akshare_em_futures", "akshare_shfe_daily",
                "akshare_dce_daily", "akshare_czce_daily",
                "akshare_ine_daily", "akshare_gfex_daily",
                "akshare_sw_industry_index", "akshare_sina",
                "akshare_tx", "baostock")
CATALOG_ONLY = ("akshare_em", "tushare", "nffund_official_nav")


def _rec(pid):
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}[pid]


def test_c24_catalog_unchanged_26():
    assert len(xs.SOURCE_LINEAGE) == 26
    ids = {r["provider_id"] for r in xs.SOURCE_LINEAGE}
    assert ids == (set(PRIOR_SEEDED) | set(C24_SEED_IDS)
                   | set(CATALOG_ONLY))
    assert len(PRIOR_SEEDED) + len(C24_SEED_IDS) == 23
    assert len(CATALOG_ONLY) == 3


def test_c24_seed_records_unknowns():
    for pid in C24_SEED_IDS:
        rec = _rec(pid)
        assert rec["authorization_status"] == "UNVERIFIED", pid
        assert rec["independence_status"] == "UNKNOWN", pid
        assert rec["revision_policy"] == "UNKNOWN", pid
        assert not rec.get("independence_evidence_ref"), pid
    for pid in ("akshare_cninfo_dividend", "akshare_sina_dividend",
                "akshare_em_fhps"):
        assert _rec(pid)["data_domain"] == "CORPORATE_ACTION", pid
        assert _rec(pid)["units"]["cash"] == \
            "CNY_PER_10_SHARES", pid
    for pid in ("eastmoney_fund_nav", "efunds_official_nav",
                "foresightfund_official_nav"):
        assert _rec(pid)["data_domain"] == "FUND_NAV", pid
        assert _rec(pid)["units"]["unit_nav"] == \
            "CNY_PER_SHARE", pid
    assert _rec("akshare_sina_factor")["data_domain"] == \
        "ADJUST_FACTOR"
    assert _rec("akshare_sina_factor")["units"] == \
        {"factor": "RATIO"}


def test_c24_excluded_records_stay_catalog_only():
    # nffund: no successful observation (C03 BLOCKED) -- evidence
    # not prepared, skipped honestly, never seeded on approval
    # alone. Eastmoney stock rate-limited/no sample; tushare
    # BLOCKED without registration decision.
    assert "no successful observation" in \
        _rec("nffund_official_nav")["detail"]["gaps"]
    assert "BLOCKED" in _rec("nffund_official_nav")["source_ref"]
    assert "rate-limited" in _rec("akshare_em")["detail"]["probe"]
    assert _rec("tushare")["authorization_status"] == "BLOCKED"
    for pid in CATALOG_ONLY:
        assert pid not in C24_SEED_IDS
        assert pid not in PRIOR_SEEDED


def test_c24_seed_idempotent_pairs_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for left, right, domain in (
                ("akshare_cninfo_dividend",
                 "akshare_sina_dividend", "CORPORATE_ACTION"),
                ("akshare_cninfo_dividend", "akshare_em_fhps",
                 "CORPORATE_ACTION"),
                ("akshare_sina_dividend", "akshare_em_fhps",
                 "CORPORATE_ACTION"),
                ("eastmoney_fund_nav", "efunds_official_nav",
                 "FUND_NAV"),
                ("eastmoney_fund_nav",
                 "foresightfund_official_nav", "FUND_NAV"),
                ("efunds_official_nav",
                 "foresightfund_official_nav", "FUND_NAV")):
            pair = xs.independence_assessment(
                db, left, right, domain, cutoff)
            assert pair["status"] == "UNKNOWN", (left, right)
            assert pair["independent_source_count"] is None


def test_c24_probe_honesty_secondary_and_republication():
    # Catalog claims must not overstate probe facts: cninfo
    # dividend is a secondary view, sina dividend stage
    # unspecified, eastmoney NAV is a republication whose
    # production chain vs manager disclosure is not evidenced.
    assert "not official announcement original" in \
        _rec("akshare_cninfo_dividend")["source_ref"]
    assert _rec("akshare_sina_dividend")["semantic_basis"] == \
        "ANNOUNCEMENT_DATE_UNSPECIFIED_STAGE"
    assert _rec("eastmoney_fund_nav")["semantic_basis"] == \
        "MANAGER_DISCLOSED_NAV_REPUBLISHED"
    assert "not evidenced" in \
        _rec("eastmoney_fund_nav")["detail"]["gaps"]
    # Same-upstream factor record can never be independent of
    # akshare_sina stock bars.
    assert "never independent" in \
        _rec("akshare_sina_factor")["detail"]["note"]


def test_c24_business_seed_scope_is_twenty_three():
    # 16 prior + 7 C24 = 23 business-DB lineage rows after the
    # seed; the remaining 3 catalog records need evidence or
    # separate owner decisions.
    assert not (set(PRIOR_SEEDED) & set(C24_SEED_IDS))
    assert not (set(CATALOG_ONLY) & set(C24_SEED_IDS))
    assert len(PRIOR_SEEDED) + len(C24_SEED_IDS) \
        + len(CATALOG_ONLY) == len(xs.SOURCE_LINEAGE)
