from datetime import datetime, timedelta, timezone
import pytest
from app.models import Fund, DailyQuote
from app.quant_data import series, adapt


def fixture(db, monkeypatch):
    monkeypatch.setenv("QUANT_FUNDS", "A,C")
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    end = datetime(2024, 5, 10, 12, tzinfo=timezone.utc)
    for share in "AC":
        db.add(Fund(id=share, market="CN", code="000001", share_class=share, name="fixture"))
        for i in range(40):
            t = end - timedelta(days=i)
            key = dict(market="CN", code="000001", share_class=share, kind="nav")
            db.add(DailyQuote(**key, day=t.date(), payload=dict(
                **key, source="fixture", date=t.date().isoformat(),
                available_at=t.isoformat(), value="1" if share=="A" else "2")))
    db.commit()
    return end


def test_cutoff(db_session_factory, monkeypatch):
    with db_session_factory() as db:
        end = fixture(db, monkeypatch)
        assert len(series(db,"A",end-timedelta(seconds=1),"daily")) == 39
        assert series(db,"C",end,"daily")[0]["unit_nav"] == "2"
        with pytest.raises(ValueError):
            series(db,"C",end,"monthly")
        monkeypatch.delenv("QUANT_SOURCES")
        with pytest.raises(ValueError):
            series(db,"A",end,"daily")


def test_invalid(db_session_factory, monkeypatch):
    with db_session_factory() as db:
        end = fixture(db, monkeypatch)
        rows = db.query(DailyQuote).filter_by(share_class="A").order_by(DailyQuote.day).all()
        for data in [rows+rows, rows[::-1], rows[:5]+rows[20:]]:
            with pytest.raises(ValueError):
                adapt(db.get(Fund,"A"),data,end,"daily")
        rows[-1].payload.pop("available_at")
        with pytest.raises(ValueError):
            adapt(db.get(Fund,"A"),rows,end,"daily")
