"""D02-B02-R1.1-P1: compute_premium final gate.

Only price_visible AND nav_visible AND no blockers may compute
premium / return OK. HISTORICAL_NAV future observation or
available-before-observed previously flipped *_time_ok without a
blocker on some paths and still computed."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from app.quant2.services import etf_foundation_service as svc

UTC = timezone.utc
D = date(2026, 12, 17)
CUTOFF = datetime(2026, 12, 18, tzinfo=UTC)


def _hist(**kw):
    args = dict(premium_kind="HISTORICAL_NAV", cutoff=CUTOFF,
                price=Decimal("8.765432"), price_currency="CNY",
                price_date=D,
                price_available_at=datetime(2026, 12, 17, 8, tzinfo=UTC),
                price_adjustment="NONE", nav=Decimal("9.876543"),
                nav_kind="UNIT_NAV", nav_currency="CNY", nav_date=D,
                nav_available_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
    args.update(kw)
    return args


def _assert_blocked_cleared(out, side, secret):
    assert out["premium"] is None and out["status"] == "BLOCKED"
    assert out[side] is None and out["blockers"]
    assert secret not in json.dumps(out, default=str)


def test_p1_historical_future_observation_blocked_not_computed():
    assert svc.compute_premium(**_hist())["status"] == "OK"
    # explicit future nav observation, availability before cutoff
    out = svc.compute_premium(**_hist(
        nav_at=datetime(2026, 12, 19, tzinfo=UTC)))
    _assert_blocked_cleared(out, "comparable_nav", "9.876543")
    assert "FUTURE_NAV_LEAKAGE" in out["blockers"]
    out = svc.compute_premium(**_hist(
        price_at=datetime(2026, 12, 19, tzinfo=UTC)))
    _assert_blocked_cleared(out, "price", "8.765432")
    assert "FUTURE_PRICE_LEAKAGE" in out["blockers"]


def test_p1_historical_available_before_observed_blocked():
    out = svc.compute_premium(**_hist(
        nav_at=datetime(2026, 12, 17, 13, tzinfo=UTC)))
    _assert_blocked_cleared(out, "comparable_nav", "9.876543")
    assert "NAV_TIME_IMPOSSIBLE" in out["blockers"]
    out = svc.compute_premium(**_hist(
        price_at=datetime(2026, 12, 17, 9, tzinfo=UTC)))
    _assert_blocked_cleared(out, "price", "8.765432")
    assert "PRICE_TIME_IMPOSSIBLE" in out["blockers"]


def test_p1_historical_observation_equal_cutoff_blocked():
    out = svc.compute_premium(**_hist(nav_at=CUTOFF))
    _assert_blocked_cleared(out, "comparable_nav", "9.876543")
    out = svc.compute_premium(**_hist(price_at=CUTOFF))
    _assert_blocked_cleared(out, "price", "8.765432")
    # available exactly at cutoff also blocked (strict <)
    out = svc.compute_premium(**_hist(nav_available_at=CUTOFF))
    _assert_blocked_cleared(out, "comparable_nav", "9.876543")


def test_p1_iopv_and_normal_historical_not_regressed():
    out = svc.compute_premium(**_hist())
    assert out["status"] == "OK" and out["premium"] is not None
    assert out["price"] == Decimal("8.765432")
    assert out["comparable_nav"] == Decimal("9.876543")
    at = datetime(2026, 12, 17, 2, tzinfo=UTC)
    iopv = dict(premium_kind="IOPV",
                cutoff=datetime(2026, 12, 17, 3, tzinfo=UTC),
                price=Decimal("4.04"), price_currency="CNY", price_date=D,
                price_available_at=at, price_at=at,
                price_adjustment="NONE", nav=Decimal("4.00"),
                nav_kind="IOPV", nav_currency="CNY", nav_date=D,
                nav_available_at=at + timedelta(minutes=5),
                nav_at=at + timedelta(minutes=5),
                price_session="AM", nav_session="AM")
    assert svc.compute_premium(**iopv)["status"] == "OK"
    out = svc.compute_premium(**{**iopv, "nav_at":
                                 datetime(2026, 12, 17, 3, tzinfo=UTC)})
    assert out["status"] == "BLOCKED" and out["premium"] is None
    assert out["comparable_nav"] is None


def test_p1_script_nodes_and_head():
    env_path = os.environ.get("D02B02_R11P1_ACCEPTANCE_SCRIPT")
    if env_path:
        s = Path(env_path).read_text(encoding="ascii")
    else:
        s = (Path(__file__).resolve().parents[2] / "docs" / "quant"
             / "d02" / "D02-B02-R1.1-P1-Docker-PG-Acceptance.ps1").read_text(
                 encoding="ascii")
    assert s.isascii()
    assert '[string]$ExpectedHead = "0021_quant2_d02b02_r1"' in s
    assert s.count("D02B02_R11P1_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B02_R11P1_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1
    nodes = re.findall(r'"tests/test_quant2_d02b02_(?:etf|r1|r11|r11p1)\.py::', s)
    assert len(nodes) >= 49
    assert "test_p1_historical_future_observation_blocked_not_computed" in s
    for token in ("??", "?.", "&&", "||", "-AsHashtable"):
        assert token not in s
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
