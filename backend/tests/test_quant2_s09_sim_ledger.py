"""S09 simulated ledger counterexamples (T+1, isolation, default off)."""
import subprocess
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from app.models import User
from app.quant2.services import sim_ledger_service as sim
from app.trading_rules import SHANGHAI

ON = dict(enabled=True)
THU = date(2026, 12, 24)
FRI = date(2026, 12, 25)
MON = date(2026, 12, 28)


def at(d, h=10, m=0):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=SHANGHAI)


OWNER = None
OTHER = None


def _users(db):
    global OWNER, OTHER
    OWNER = db.query(User.id).filter(User.username == "owner").one()[0]
    OTHER = db.query(User.id).filter(User.username == "other").one()[0]
    return OWNER


def acct(db, cash="100000"):
    a = sim.create_account(db, owner_user_id=_users(db), name="sim",
                           initial_cash_cny=Decimal(cash), **ON)
    db.commit()
    return a


def test_s09_default_off_rejects(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(sim.SimDisabledError):
            sim.create_account(db, owner_user_id=_users(db), name="x",
                               initial_cash_cny=Decimal("1"))


def test_s09_cutoff_before_after_and_weekend(db_session_factory):
    with db_session_factory() as db:
        a = acct(db)
        o1 = sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                  amount_cny=Decimal("1000"),
                                  submitted_at=at(THU, 14, 59), **ON)
        assert (o1.trade_date, o1.nav_date, o1.confirm_date) == (THU, THU, FRI)
        o2 = sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                  amount_cny=Decimal("1000"),
                                  submitted_at=at(THU, 15, 0), **ON)
        assert (o2.trade_date, o2.confirm_date) == (FRI, MON)
        o3 = sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                  amount_cny=Decimal("1000"),
                                  submitted_at=at(date(2026, 12, 26)), **ON)
        assert (o3.trade_date, o3.confirm_date) == (MON, date(2026, 12, 29))


def test_s09_unconfirmed_not_in_positions_and_cash_reserved(db_session_factory):
    with db_session_factory() as db:
        a = acct(db, "10000")
        sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                             amount_cny=Decimal("6000"),
                             submitted_at=at(THU), **ON)
        db.commit()
        assert sim.positions(db, a.id, owner_user_id=OWNER) == {}
        state = sim.cash_state(db, a.id, owner_user_id=OWNER)
        assert state["reserved_cny"] == Decimal("6000")
        assert state["available_cny"] == Decimal("4000")
        # double-use of reserved cash rejected
        with pytest.raises(ValueError):
            sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                 amount_cny=Decimal("4001"),
                                 submitted_at=at(THU), **ON)


def test_s09_confirm_t1_fee_and_missing_nav_stays_pending(db_session_factory):
    with db_session_factory() as db:
        a = acct(db)
        o = sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                 amount_cny=Decimal("10000"),
                                 submitted_at=at(THU),
                                 fee_rate=Decimal("0.001"), **ON)
        db.commit()
        # not yet T+1
        assert sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=THU,
                               nav_by_fund_date={("110011", THU): Decimal("2")},
                               **ON) == []
        # missing nav_date NAV: stays pending, later NAV never used
        assert sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=FRI,
                               nav_by_fund_date={("110011", FRI): Decimal("2")},
                               **ON) == []
        done = sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=FRI,
                               nav_by_fund_date={("110011", THU): Decimal("2")},
                               **ON)
        db.commit()
        assert len(done) == 1 and o.status == "confirmed"
        assert o.fee_cny == Decimal("10.00")
        assert o.shares == Decimal("4995.00")  # (10000-10)/2
        assert sim.positions(db, a.id, owner_user_id=OWNER) == {"110011": Decimal("4995.00")}
        assert sim.cash_state(db, a.id, owner_user_id=OWNER)["cash_cny"] == Decimal("90000")


def test_s09_redeem_freeze_confirm_cash_arrival_separate(db_session_factory):
    with db_session_factory() as db:
        a = acct(db)
        sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                             amount_cny=Decimal("10000"),
                             submitted_at=at(THU), **ON)
        sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=FRI,
                        nav_by_fund_date={("110011", THU): Decimal("2")}, **ON)
        db.commit()
        r = sim.submit_redeem(db, a.id, owner_user_id=OWNER, fund_code="110011",
                              shares=Decimal("5000"), submitted_at=at(FRI),
                              fee_rate=Decimal("0.005"),
                              cash_lag_trading_days=2, **ON)
        db.commit()
        assert (r.trade_date, r.confirm_date) == (FRI, MON)
        assert r.cash_arrival_date == date(2026, 12, 30)
        # frozen: cannot redeem the same shares twice
        with pytest.raises(ValueError):
            sim.submit_redeem(db, a.id, owner_user_id=OWNER, fund_code="110011",
                              shares=Decimal("1"), submitted_at=at(FRI), **ON)
        sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=MON,
                        nav_by_fund_date={("110011", FRI): Decimal("2.2")}, **ON)
        db.commit()
        assert sim.positions(db, a.id, owner_user_id=OWNER) == {}
        state = sim.cash_state(db, a.id, owner_user_id=OWNER)
        assert state["cash_cny"] == Decimal("90000")  # not yet arrived
        assert state["receivable_cny"] == Decimal("10945.00")  # 11000-55
        assert sim.settle_cash_due(db, a.id, owner_user_id=OWNER, as_of=MON, **ON) == 0
        assert sim.settle_cash_due(db, a.id, owner_user_id=OWNER, as_of=date(2026, 12, 30),
                                   **ON) == Decimal("10945.00")
        db.commit()
        assert sim.cash_state(db, a.id, owner_user_id=OWNER)["cash_cny"] == Decimal("100945.00")


def test_s09_insufficient_and_unknown_cash_lag_never_settles(db_session_factory):
    with db_session_factory() as db:
        a = acct(db, "5000")
        with pytest.raises(ValueError):
            sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                                 amount_cny=Decimal("5001"),
                                 submitted_at=at(THU), **ON)
        sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                             amount_cny=Decimal("5000"),
                             submitted_at=at(THU), **ON)
        sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=FRI,
                        nav_by_fund_date={("110011", THU): Decimal("1")}, **ON)
        r = sim.submit_redeem(db, a.id, owner_user_id=OWNER, fund_code="110011",
                              shares=Decimal("5000"), submitted_at=at(FRI),
                              **ON)  # cash lag unknown -> None, never assumed
        assert r.cash_arrival_date is None
        sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=MON,
                        nav_by_fund_date={("110011", FRI): Decimal("1")}, **ON)
        db.commit()
        assert sim.settle_cash_due(db, a.id, owner_user_id=OWNER, as_of=date(2027, 1, 31),
                                   **ON) == 0
        assert sim.cash_state(db, a.id, owner_user_id=OWNER)["receivable_cny"] == Decimal("5000")


def test_s09_curve_drawdown_benchmark_and_isolation(db_session_factory):
    with db_session_factory() as db:
        # isolation: sim tables exist, service writes touch no real tables
        tables = set(inspect(db.get_bind()).get_table_names())
        assert {"sim_accounts", "sim_orders"} <= tables
        real_before = {t: db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                       for t in tables if not t.startswith("sim_")
                       and t != "alembic_version"}
        a = acct(db)
        sim.submit_subscribe(db, a.id, owner_user_id=OWNER, fund_code="110011",
                             amount_cny=Decimal("10000"),
                             submitted_at=at(THU), **ON)
        sim.confirm_due(db, a.id, owner_user_id=OWNER, as_of=FRI,
                        nav_by_fund_date={("110011", THU): Decimal("2")}, **ON)
        db.commit()
        real_after = {t: db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                      for t in real_before}
        assert real_before == real_after
        navs = {"110011": {FRI: Decimal("2"), MON: Decimal("1.8"),
                           date(2026, 12, 29): Decimal("2.2")}}
        curve = sim.equity_curve(db, a.id, owner_user_id=OWNER, nav_series=navs,
                                 dates=[FRI, MON, date(2026, 12, 29),
                                        date(2026, 12, 30)])
        assert [c["value_cny"] for c in curve] == [
            Decimal("100000"), Decimal("99000"), Decimal("101000"), None]
        assert sim.max_drawdown(curve) == Decimal("0.01")
        cmp_ = sim.benchmark_comparison(
            curve, {FRI: Decimal("100"), date(2026, 12, 29): Decimal("105")})
        assert cmp_["status"] == "OK"
        assert cmp_["sim_return"] == Decimal("0.01")
        assert cmp_["excess_return"] == Decimal("-0.04")
        assert len(sim.history(db, a.id, owner_user_id=OWNER)) == 1


def test_s09_migration_head_and_nonempty_downgrade_blocked(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    import os
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path}/s09.db")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend, env=env, capture_output=True, text=True)

    assert run("upgrade", "head").returncode == 0
    assert "0030_quant2_c07_c08_industry_commodity" in run("current").stdout
    assert run("heads").stdout.count("(head)") == 1
    import sqlite3
    con = sqlite3.connect(tmp_path / "s09.db")
    con.execute(
        "INSERT INTO users (id,username,password_hash,is_active,created_at)"
        " VALUES ('u1','mig','x',1,'2026-12-24 12:00:00')")
    con.execute(
        "INSERT INTO sim_accounts"
        " (id,owner_user_id,name,initial_cash_cny,created_at)"
        " VALUES ('a1','u1','sim',1000,'2026-12-24 12:00:00')")
    con.commit(); con.close()
    assert run("downgrade", "0028_quant2_s09_sim_ledger").returncode != 0


def test_s09_owner_isolation_cross_user_rejected(db_session_factory):
    with db_session_factory() as db:
        a = acct(db)
        assert a.owner_user_id == OWNER
        # every account-scoped operation rejects the other user with
        # the same not-found error as a nonexistent account
        for fn in (
            lambda: sim.cash_state(db, a.id, owner_user_id=OTHER),
            lambda: sim.positions(db, a.id, owner_user_id=OTHER),
            lambda: sim.history(db, a.id, owner_user_id=OTHER),
            lambda: sim.submit_subscribe(
                db, a.id, owner_user_id=OTHER, fund_code="110011",
                amount_cny=Decimal("1"), submitted_at=at(THU), **ON),
            lambda: sim.submit_redeem(
                db, a.id, owner_user_id=OTHER, fund_code="110011",
                shares=Decimal("1"), submitted_at=at(THU), **ON),
            lambda: sim.confirm_due(
                db, a.id, owner_user_id=OTHER, as_of=FRI,
                nav_by_fund_date={}, **ON),
            lambda: sim.settle_cash_due(
                db, a.id, owner_user_id=OTHER, as_of=FRI, **ON),
            lambda: sim.equity_curve(
                db, a.id, owner_user_id=OTHER, nav_series={}, dates=[FRI]),
            lambda: sim.cash_state(db, "nonexistent", owner_user_id=OWNER),
        ):
            with pytest.raises(sim.SimAccountNotFoundError):
                fn()
        db.rollback()
        # owner flow unaffected
        assert sim.cash_state(db, a.id, owner_user_id=OWNER)[
            "available_cny"] == Decimal("100000")


def test_s09_migration_0029_owner_column_and_existing_rows_refused(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    import os
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path}/s09o.db")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend, env=env, capture_output=True, text=True)

    assert run("upgrade", "0028_quant2_s09_sim_ledger").returncode == 0
    import sqlite3
    con = sqlite3.connect(tmp_path / "s09o.db")
    con.execute(
        "INSERT INTO sim_accounts (id,name,initial_cash_cny,created_at)"
        " VALUES ('a1','sim',1000,'2026-12-24 12:00:00')")
    con.commit(); con.close()
    # existing ownerless rows: upgrade refuses, never fabricates owner
    assert run("upgrade", "head").returncode != 0
    con = sqlite3.connect(tmp_path / "s09o.db")
    con.execute("DELETE FROM sim_accounts")
    con.commit(); con.close()
    assert run("upgrade", "head").returncode == 0
    assert "0030_quant2_c07_c08_industry_commodity" in run("current").stdout
    assert run("heads").stdout.count("(head)") == 1
    con = sqlite3.connect(tmp_path / "s09o.db")
    cols = {r[1]: r for r in con.execute("PRAGMA table_info(sim_accounts)")}
    assert cols["owner_user_id"][3] == 1  # NOT NULL
    idx = {r[1] for r in con.execute("PRAGMA index_list(sim_accounts)")}
    assert "ix_sim_accounts_owner" in idx
    con.close()
    # empty table downgrades cleanly back to 0028
    assert run("downgrade", "0028_quant2_s09_sim_ledger").returncode == 0
