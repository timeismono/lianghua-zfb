"""C33: NAV refill (enqueue) order change, owner-approved 2026-12-28.

Money-market funds (fund_type contains 货币) and back-end-load funds
(name contains 后端) refill LAST instead of burning early daily slots
on their known no-NAV-page failures (C25). Deferred is ordering only,
never exclusion: a sufficient refill limit still selects them, the
exhausted/pause-latch/daily-200/switch semantics are untouched, and
P1 (holdings) priority stays first even for a deferred P1 fund.
CI-safe, no network."""
import argparse
import importlib.util
from pathlib import Path

from app.models import Quant2Fund, Quant2FundHolding
from app.quant2.services import nav_batch_service as batch


def _runner():
    path = (Path(__file__).resolve().parents[1]
            / "scripts" / "nav_batch_controlled.py")
    spec = importlib.util.spec_from_file_location(
        "nav_batch_controlled_c33", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ROWS = [
    ("000001", "普通股票A", "股票型"),
    ("000002", "货币宝A", "货币型"),
    ("000003", "普通混合B后端", "混合型"),
    ("000004", "普通债券C", "债券型"),
    ("000005", "货币宝B", "货币型-普通货币基金"),
    ("000006", "普通指数D", None),
]


def _codes(items):
    return [i["code"] for i in items]


def test_c33_money_fund_type_deferred_last():
    runner = _runner()
    assert runner.is_deferred_enqueue("货币宝A", "货币型") is True
    assert runner.is_deferred_enqueue("某基金", "货币型-普通货币基金") is True
    ordered = runner.order_enqueue_candidates(ROWS, set())
    # Both money funds after every ordinary fund.
    assert _codes(ordered).index("000002") > _codes(ordered).index("000006")
    assert _codes(ordered).index("000005") > _codes(ordered).index("000004")


def test_c33_backend_name_deferred_and_null_fields_ordinary():
    runner = _runner()
    assert runner.is_deferred_enqueue("普通混合B后端", "混合型") is True
    assert runner.is_deferred_enqueue("后端收费份额", None) is True
    # NULL/empty profile fields are ordinary, never deferred by absence.
    assert runner.is_deferred_enqueue("普通指数D", None) is False
    assert runner.is_deferred_enqueue(None, None) is False
    assert runner.is_deferred_enqueue("", "") is False
    # Substring rule is exact: 货币 only counts in fund_type, 后端 only
    # in name (a name merely mentioning 货币 is not reclassified).
    assert runner.is_deferred_enqueue("货币主题股票", "股票型") is False
    assert runner.is_deferred_enqueue("普通混合", "后端型") is False


def test_c33_ordinary_code_order_deferred_group_code_order():
    runner = _runner()
    shuffled = [ROWS[i] for i in (5, 4, 3, 2, 1, 0)]
    ordered = runner.order_enqueue_candidates(shuffled, set())
    assert _codes(ordered) == ["000001", "000004", "000006",
                               "000002", "000003", "000005"]
    assert [i["deferred"] for i in ordered] == \
        [False, False, False, True, True, True]
    assert all(i["priority"] == "P3" for i in ordered)


def test_c33_p1_holdings_first_even_if_deferred_or_late_code():
    runner = _runner()
    rows = ROWS + [("999999", "持仓货币", "货币型"),
                   ("888888", "持仓普通", "股票型")]
    ordered = runner.order_enqueue_candidates(rows, {"999999", "888888"})
    # P1 group first (code order inside), deferred P1 not demoted.
    assert _codes(ordered)[:2] == ["888888", "999999"]
    assert [i["priority"] for i in ordered[:2]] == ["P1", "P1"]
    assert ordered[1]["deferred"] is True
    assert _codes(ordered)[2:] == ["000001", "000004", "000006",
                                   "000002", "000003", "000005"]


def test_c33_deferred_not_excluded_when_limit_sufficient():
    runner = _runner()
    ordered = runner.order_enqueue_candidates(ROWS, set())
    # Tight limit prefers ordinary funds...
    assert _codes(ordered[:3]) == ["000001", "000004", "000006"]
    # ...but a sufficient limit selects every deferred fund too.
    assert set(_codes(ordered[:500])) == {r[0] for r in ROWS}
    assert _codes(ordered[:4])[-1] == "000002"


def _seed(db):
    for code, name, ftype in ROWS:
        db.add(Quant2Fund(code=code, name=name, fund_type=ftype,
                          source="test"))
    db.add(Quant2FundHolding(fund_code="000005",
                             report_period="2026Q3", source="test"))
    db.commit()


def test_c33_cmd_enqueue_composition_and_remaining(db_session_factory,
                                                    monkeypatch):
    runner = _runner()
    monkeypatch.setattr(runner, "_guard_collect", lambda: None)
    with db_session_factory() as db:
        _seed(db)
        # 000005 is money-type but P1 (holding): first. Ordinary next,
        # deferred (000002 money, 000003 backend) last.
        res = runner.cmd_enqueue(db, argparse.Namespace(
            limit=4, include_failed=False))
        assert res["selected"] == 4 and res["added"] == 4
        assert res["selected_p1"] == 1
        assert res["selected_deferred"] == 1  # only the P1 money fund
        assert res["deferred_candidates"] == 3
        # remaining_unqueued = all unselected candidates (both groups).
        assert res["remaining_unqueued"] == 2
        head = [q["code"] for q in batch.status(db)["queue_head"]]
        assert head == ["000005", "000001", "000004", "000006"]
        # Next refill reaches the deferred tail: not excluded.
        res = runner.cmd_enqueue(db, argparse.Namespace(
            limit=500, include_failed=False))
        assert res["selected"] == 2 and res["selected_deferred"] == 2
        assert res["remaining_unqueued"] == 0
        head = [q["code"] for q in batch.status(db)["queue_head"]]
        assert head == ["000005", "000001", "000004", "000006",
                        "000002", "000003"]


def test_c33_exhausted_skip_unchanged_by_ordering(db_session_factory,
                                                   monkeypatch):
    # Ordering must not resurrect exhausted funds: default refill still
    # skips them (deferred or not); only --include-failed re-queues.
    runner = _runner()
    monkeypatch.setattr(runner, "_guard_collect", lambda: None)
    with db_session_factory() as db:
        _seed(db)
        batch.enqueue(db, [{"code": "000002", "priority": "P3"}])
        run = batch._active(db)
        state = batch._state(run)
        state["queue"] = []
        state["failed"] = {"000002": {"attempts": 1, "exhausted": True,
                                      "error": "Data_netWorthTrend"}}
        batch._save(db, run, state)
        res = runner.cmd_enqueue(db, argparse.Namespace(
            limit=500, include_failed=False))
        assert "000002" not in [q["code"] for q in
                                batch.status(db)["queue_head"]]
        assert res["deferred_candidates"] == 2  # 000003 + P1 000005
        res = runner.cmd_enqueue(db, argparse.Namespace(
            limit=500, include_failed=True))
        assert res["added"] == 1
        head = [q["code"] for q in batch.status(db)["queue_head"]]
        assert head[-1] == "000002"  # re-queued at the deferred tail
