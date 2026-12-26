"""C18 csindex/cni terms check + INDEX_DAILY lineage seed scope.

Terms findings (2026-12-26, evidence/c18-lineage-seed): no official
site terms grant systematic collection / personal-research use;
CSIC and SZSE/Shenzhen Securities Information publications require
prior written permission for copying/redistribution/tracking/
benchmark use; sina is a licensed redistributor of publisher index
values (SSE vendor list). Authorization therefore stays UNVERIFIED
and independence UNKNOWN -- the terms check must never upgrade
either. Seed scope is exactly the 3 C18 INDEX_DAILY records, not the
full catalog (16 at C18; C22 added a 4th INDEX_DAILY record,
akshare_sw_industry_index, catalog-only -- scope here stays the
named C18 three). Business DB is never touched here.
"""
from datetime import datetime, timedelta, timezone

from app.models import Quant2SourceLineageVersion
from app.quant2.services import cross_source_service as xs
from sqlalchemy import select

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 10, 40, tzinfo=UTC)
C18_IDS = ("akshare_sina_index", "akshare_csindex", "akshare_cni")


def _c18():
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
            if r["provider_id"] in C18_IDS}


def test_c18_terms_check_recorded_no_upgrade():
    recs = _c18()
    assert set(recs) == set(C18_IDS)
    for pid, rec in recs.items():
        # Terms check never upgrades authorization/independence.
        assert rec["authorization_status"] == "UNVERIFIED", pid
        assert rec["independence_status"] == "UNKNOWN", pid
        assert not rec.get("independence_evidence_ref"), pid
        detail = rec["detail"]
        assert "terms_check" in detail, pid
        assert "C18 2026-12-26" in detail["terms_check"], pid
        assert "sha256" in detail["terms_check"], pid
        assert "UNVERIFIED" in detail["gaps"] or \
            "not held" in detail["gaps"], pid
    # Publisher records cite the written-permission requirement.
    assert "written consent" in \
        recs["akshare_csindex"]["detail"]["terms_check"]
    assert "written permission" in \
        recs["akshare_cni"]["detail"]["terms_check"]
    # Sina record carries the licensed-redistribution negative
    # evidence, not an independence claim.
    sina_terms = recs["akshare_sina_index"]["detail"]["terms_check"]
    assert "licensed" in sina_terms
    assert "not independent production" in sina_terms


def test_c18_seed_scope_exactly_three_index_daily(db_session_factory):
    catalog = [r for r in xs.SOURCE_LINEAGE
               if r["provider_id"] in C18_IDS]
    assert len(catalog) == 3
    assert all(r["data_domain"] == "INDEX_DAILY" for r in catalog)
    assert len(xs.SOURCE_LINEAGE) == 26  # 16+2 C19 ETF+3 C20 commodity +4 C21 +1 C22 sw
    with db_session_factory() as db:
        outcomes = [xs.register_source_lineage(db, rec, observed_at=T0)
                    for rec in catalog]
        assert [o["status"] for o in outcomes] == ["INSERTED"] * 3
        rows = db.scalars(select(Quant2SourceLineageVersion)).all()
        assert len(rows) == 3
        assert {r.provider_id for r in rows} == set(C18_IDS)
        assert all(r.data_domain == "INDEX_DAILY" for r in rows)
        assert all(r.authorization_status == "UNVERIFIED"
                   for r in rows)
        assert all(r.independence_status == "UNKNOWN" for r in rows)
        assert all(r.basis_level == "B" for r in rows)
        assert all(r.available_at_basis == "FIRST_OBSERVED"
                   for r in rows)
        # Idempotent re-run: all DUPLICATE, still exactly 3 rows.
        again = [xs.register_source_lineage(
                     db, rec, observed_at=T0 + timedelta(hours=1))
                 for rec in catalog]
        assert [o["status"] for o in again] == ["DUPLICATE"] * 3
        assert len(db.scalars(
            select(Quant2SourceLineageVersion)).all()) == 3


def test_c18_pairs_unknown_after_seed_no_verified(db_session_factory):
    catalog = [r for r in xs.SOURCE_LINEAGE
               if r["provider_id"] in C18_IDS]
    with db_session_factory() as db:
        for rec in catalog:
            xs.register_source_lineage(db, rec, observed_at=T0)
        cutoff = T0 + timedelta(hours=1)
        for left, right in (("akshare_sina_index",
                             "akshare_csindex"),
                            ("akshare_sina_index", "akshare_cni"),
                            ("akshare_csindex", "akshare_cni")):
            a = xs.independence_assessment(
                db, left, right, "INDEX_DAILY", cutoff)
            assert a["status"] == "UNKNOWN", (left, right)
            assert a["independent_source_count"] is None
        listed = xs.list_source_lineage(db, cutoff)
        assert {r.provider_id for r in listed["items"]} == set(C18_IDS)
        # Remaining 23 catalog records are not visible (not seeded;
        # 13 at C18 + 2 C19 ETF + 3 C20 + 4 C21 COMMODITY
        # + 1 C22 Shenwan industry index).
        assert len(listed["catalog_not_visible_at_cutoff"]) == 23
