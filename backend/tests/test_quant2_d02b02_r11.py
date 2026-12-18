"""D02-B02-R1.1 negative tests: consecutive mapping-revision
cancellation, IOPV observation-time value clearing, NAV identity
category/evidence boundaries."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Quant2EtfNavIdentityLink, Quant2Fund
from app.quant2.services import etf_foundation_service as svc
from app.quant2.services import index_foundation_service as idx_svc

UTC = timezone.utc
ETF = "CN_SH:510300"
D = date(2026, 12, 17)


def _fund(db, code="510300", name="沪深300ETF", fund_type="指数型-股票"):
    db.add(Quant2Fund(code=code, name=name, fund_type=fund_type,
                      source="test"))
    db.commit()


def _mapping(db, vf, obs):
    return svc.register_mapping(
        db, ETF, index_id="CSI:000300", relation_type="FULL_REPLICATION",
        evidence_source="prospectus", source="evidence_a",
        observed_at=obs, valid_from=vf, evidence_on=date(2026, 1, 1))


def _link(db, vf=date(2026, 12, 17),
          obs=datetime(2026, 12, 17, tzinfo=UTC), **kw):
    args = dict(fund_code="510300", nav_currency="CNY",
                nav_currency_source="prospectus_currency",
                evidence_source="fund_prospectus", source="evidence_a",
                observed_at=obs, valid_from=vf,
                evidence_on=date(2026, 1, 1))
    args.update(kw)
    return svc.register_nav_identity_link(db, ETF, **args)


# P0-01 consecutive revisions --------------------------------------------------
def test_r11_mapping_aba_correction_not_cancelled(db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(
            db, observed_at=datetime(2026, 1, 1, tzinfo=UTC))
        _mapping(db, date(2026, 1, 1), datetime(2026, 1, 2, tzinfo=UTC))
        pit = svc.mapping_pit(db, ETF, date(2026, 1, 15),
                              datetime(2026, 1, 10, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["valid_from"] == "2026-01-01"
        _mapping(db, date(2026, 2, 1), datetime(2026, 3, 1, tzinfo=UTC))
        pit = svc.mapping_pit(db, ETF, date(2026, 1, 15),
                              datetime(2026, 3, 10, tzinfo=UTC))
        assert pit["status"] == "MISSING"
        pit = svc.mapping_pit(db, ETF, date(2026, 2, 15),
                              datetime(2026, 3, 10, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["valid_from"] == "2026-02-01"
        # re-correction back to the original date: newest version wins,
        # the two supersessions must not cancel each other out
        out = _mapping(db, date(2026, 1, 1),
                       datetime(2026, 4, 1, tzinfo=UTC))
        assert out["version"] == "v3"
        for qd in (date(2026, 1, 15), date(2026, 2, 15)):
            pit = svc.mapping_pit(db, ETF, qd,
                                  datetime(2026, 4, 10, tzinfo=UTC))
            assert pit["status"] == "KNOWN", qd
            assert pit["valid_from"] == "2026-01-01"
            assert pit["version"] == "v3"
        # prior-stage beliefs still reproducible at their cutoffs
        pit = svc.mapping_pit(db, ETF, date(2026, 2, 15),
                              datetime(2026, 3, 10, tzinfo=UTC))
        assert pit["valid_from"] == "2026-02-01"


def test_r11_mapping_abca_and_termination_no_resurrection(
        db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(
            db, observed_at=datetime(2026, 1, 1, tzinfo=UTC))
        for vf, obs in ((date(2026, 1, 1), datetime(2026, 1, 2, tzinfo=UTC)),
                        (date(2026, 2, 1), datetime(2026, 2, 2, tzinfo=UTC)),
                        (date(2026, 3, 1), datetime(2026, 3, 2, tzinfo=UTC)),
                        (date(2026, 1, 1), datetime(2026, 4, 2, tzinfo=UTC))):
            _mapping(db, vf, obs)
        pit = svc.mapping_pit(db, ETF, date(2026, 3, 15),
                              datetime(2026, 4, 10, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["version"] == "v4"
        assert pit["valid_from"] == "2026-01-01"
        # termination revision of the winning slot: no resurrection
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="prospectus", source="evidence_a",
            observed_at=datetime(2026, 5, 2, tzinfo=UTC),
            valid_from=date(2026, 1, 1), valid_to=date(2026, 6, 1),
            evidence_on=date(2026, 1, 1))
        pit = svc.mapping_pit(db, ETF, date(2026, 7, 1),
                              datetime(2026, 7, 10, tzinfo=UTC))
        assert pit["status"] == "MISSING"
        pit = svc.mapping_pit(db, ETF, date(2026, 2, 15),
                              datetime(2026, 7, 10, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["valid_to"] == "2026-06-01"
        # legitimate different-period mapping retained
        svc.register_mapping(
            db, ETF, index_id="SSE:000016", relation_type="SAMPLING",
            evidence_source="new_prospectus", source="evidence_a",
            observed_at=datetime(2026, 6, 2, tzinfo=UTC),
            valid_from=date(2026, 6, 1), evidence_on=date(2026, 6, 1))
        pit = svc.mapping_pit(db, ETF, date(2026, 7, 1),
                              datetime(2026, 7, 10, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["index_id"] == "SSE:000016"
        pit = svc.mapping_pit(db, ETF, date(2026, 2, 15),
                              datetime(2026, 7, 10, tzinfo=UTC))
        assert pit["index_id"] == "CSI:000300"


def test_r11_nav_link_aba_correction_not_cancelled(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        _link(db, date(2026, 1, 1), datetime(2026, 1, 2, tzinfo=UTC))
        _link(db, date(2026, 2, 1), datetime(2026, 3, 1, tzinfo=UTC))
        ident = svc.nav_identity_pit(db, ETF, date(2026, 1, 15),
                                     datetime(2026, 3, 10, tzinfo=UTC))
        assert ident["status"] == "UNKNOWN"
        out = _link(db, date(2026, 1, 1), datetime(2026, 4, 1, tzinfo=UTC))
        assert out["version"] == "v3"
        for qd in (date(2026, 1, 15), date(2026, 2, 15)):
            ident = svc.nav_identity_pit(
                db, ETF, qd, datetime(2026, 4, 10, tzinfo=UTC))
            assert ident["status"] == "KNOWN", qd
            assert ident["valid_from"] == "2026-01-01"
            assert ident["version"] == "v3"


# P0-02 IOPV observation-time clearing ------------------------------------------
def _iopv_args(**kw):
    at = datetime(2026, 12, 17, 2, 0, tzinfo=UTC)
    args = dict(premium_kind="IOPV", cutoff=datetime(2026, 12, 17, 3,
                                                     tzinfo=UTC),
                price=Decimal("8.765432"), price_currency="CNY",
                price_date=D, price_available_at=at, price_at=at,
                price_adjustment="NONE", nav=Decimal("9.876543"),
                nav_kind="IOPV", nav_currency="CNY", nav_date=D,
                nav_available_at=at + timedelta(minutes=5),
                nav_at=at + timedelta(minutes=5),
                price_session="AM", nav_session="AM")
    args.update(kw)
    return args


def test_r11_iopv_future_observation_value_cleared():
    assert svc.compute_premium(**_iopv_args())["status"] == "OK"
    # observed at/after cutoff but available before it: still cleared
    out = svc.compute_premium(**_iopv_args(
        nav_at=datetime(2026, 12, 17, 3, tzinfo=UTC)))
    assert out["status"] == "BLOCKED"
    assert out["comparable_nav"] is None and out["premium"] is None
    assert "9.876543" not in json.dumps(out, default=str)
    out = svc.compute_premium(**_iopv_args(
        price_at=datetime(2026, 12, 17, 5, tzinfo=UTC)))
    assert out["price"] is None
    assert "8.765432" not in json.dumps(out, default=str)
    # available before observed: impossible, cleared
    out = svc.compute_premium(**_iopv_args(
        nav_available_at=datetime(2026, 12, 17, 2, 0, tzinfo=UTC)))
    assert out["comparable_nav"] is None
    assert "IOPV_TIME_MISMATCH" in out["blockers"]
    # observation unknown: cleared
    out = svc.compute_premium(**_iopv_args(nav_at=None))
    assert out["comparable_nav"] is None
    out = svc.compute_premium(**_iopv_args(price_at=None))
    assert out["price"] is None


def test_r11_iopv_date_session_contradiction_cleared():
    # observation date contradicts the declared trade date
    out = svc.compute_premium(**_iopv_args(nav_date=date(2026, 12, 16),
                                           price_date=date(2026, 12, 16)))
    assert out["status"] == "BLOCKED"
    assert out["comparable_nav"] is None and out["price"] is None
    # session contradiction clears both numeric values
    out = svc.compute_premium(**_iopv_args(nav_session="PM"))
    assert "IOPV_SESSION_MISMATCH" in out["blockers"]
    assert out["comparable_nav"] is None and out["price"] is None
    out = svc.compute_premium(**_iopv_args(price_session=None))
    assert out["comparable_nav"] is None and out["price"] is None


def test_r11_historical_impossible_date_available_blocked():
    base = dict(premium_kind="HISTORICAL_NAV",
                cutoff=datetime(2026, 12, 18, tzinfo=UTC),
                price=Decimal("4.04"), price_currency="CNY", price_date=D,
                price_available_at=datetime(2026, 12, 17, 8, tzinfo=UTC),
                price_adjustment="NONE", nav=Decimal("4.00"),
                nav_kind="UNIT_NAV", nav_currency="CNY", nav_date=D,
                nav_available_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
    assert svc.compute_premium(**base)["status"] == "OK"
    # future trade date with past availability: impossible combination
    out = svc.compute_premium(**{**base, "price_date": date(2026, 12, 20),
                                 "nav_date": date(2026, 12, 20)})
    assert out["status"] == "BLOCKED"
    assert out["price"] is None and out["comparable_nav"] is None
    # NAV available before its own date begins: impossible
    out = svc.compute_premium(**{**base, "nav_available_at":
                                 datetime(2026, 12, 15, tzinfo=UTC)})
    assert "NAV_TIME_IMPOSSIBLE" in out["blockers"]
    assert out["comparable_nav"] is None


# P0-03 identity boundaries -------------------------------------------------------
def test_r11_nav_link_category_boundaries(db_session_factory):
    with db_session_factory() as db:
        # known non-ETF category, no versioned profile: still refused
        _fund(db, code="110011", name="易方达中小盘", fund_type="股票型")
        with pytest.raises(ValueError, match="not a listed-ETF"):
            _link(db, fund_code="110011")
        _fund(db, code="110012", name="债券基金甲", fund_type="债券型")
        with pytest.raises(ValueError, match="not a listed-ETF"):
            _link(db, fund_code="110012")
        # UNKNOWN category never auto-verifies
        _fund(db, code="110013", name="神秘产品", fund_type="")
        with pytest.raises(ValueError, match="UNKNOWN"):
            _link(db, fund_code="110013")
        # feeder always refused
        _fund(db, code="006131", name="沪深300ETF联接A",
              fund_type="指数型-股票")
        with pytest.raises(ValueError, match="feeder"):
            _link(db, fund_code="006131")
        assert db.scalars(select(Quant2EtfNavIdentityLink)).all() == []


def test_r11_nav_link_blank_evidence_refused(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        for kw in ({"evidence_source": "   "}, {"evidence_source": ""},
                   {"nav_currency_source": "  "}, {"source": " "}):
            with pytest.raises(ValueError):
                _link(db, date(2026, 12, 17),
                      datetime(2026, 12, 17, tzinfo=UTC),
                      evidence_on=D, **kw)
        assert db.scalars(select(Quant2EtfNavIdentityLink)).all() == []
        # valid registration is manual evidence, distinctly not verified
        out = _link(db, date(2026, 12, 17),
                    datetime(2026, 12, 17, tzinfo=UTC), evidence_on=D)
        assert out["evidence_class"] == "MANUAL_REGISTRATION"
        assert out["independently_verified"] is False
        row = db.scalar(select(Quant2EtfNavIdentityLink))
        assert row.detail["evidence_class"] == "MANUAL_REGISTRATION"
        assert row.detail["independently_verified"] is False


def test_r11_script_nodes_and_head():
    env_path = os.environ.get("D02B02_R11_ACCEPTANCE_SCRIPT")
    if env_path:
        s = Path(env_path).read_text(encoding="ascii")
    else:
        s = (Path(__file__).resolve().parents[2] / "docs" / "quant"
             / "d02" / "D02-B02-R1.1-Docker-PG-Acceptance.ps1").read_text(
                 encoding="ascii")
    assert s.isascii()
    assert '[string]$ExpectedHead = "0021_quant2_d02b02_r1"' in s
    assert "Business database: never connected" in s
    assert s.count("D02B02_R11_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B02_R11_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1
    nodes = re.findall(
        r'"tests/test_quant2_d02b02_(?:etf|r1|r11)\.py::', s)
    assert len(nodes) >= 44
    for token in ("??", "?.", "&&", "||", "-AsHashtable"):
        assert token not in s
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
