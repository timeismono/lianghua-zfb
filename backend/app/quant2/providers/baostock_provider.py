"""Baostock provider (P1 independent cross-check source for A-share daily).
Anonymous login per protocol; no key. adjustflag: 3=none, 2=forward, 1=backward.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal, InvalidOperation
from .base import DailyBar, ProviderUnavailable

def _dec(v):
    try:
        return Decimal(str(v)) if str(v).strip() not in ("", "nan") else None
    except (InvalidOperation, ValueError):
        return None

def bs_code(symbol: str) -> str:
    s = symbol.zfill(6)
    return ("sh." if s[0] in "69" else "sz.") + s

class BaostockProvider:
    name = "baostock"
    def __init__(self, bs_module=None):
        self._bs = bs_module
    @property
    def bs(self):
        if self._bs is None:
            try:
                import baostock as bs
            except ImportError as e:
                raise ProviderUnavailable("baostock not installed") from e
            self._bs = bs
        return self._bs
    def health(self) -> dict:
        try:
            _ = self.bs
            return {"provider": self.name, "status": "configured"}
        except ProviderUnavailable as e:
            return {"provider": self.name, "status": "unavailable", "error": str(e)}
    def get_stock_daily(self, symbol: str, start: date, end: date, adjust: str = "none") -> list[DailyBar]:
        flag = {"none": "3", "qfq": "2", "hfq": "1"}.get(adjust, "3")
        lg = self.bs.login()
        if getattr(lg, "error_code", "0") != "0":
            raise ProviderUnavailable(f"baostock login failed: {lg.error_code} {lg.error_msg}")
        try:
            rs = self.bs.query_history_k_data_plus(
                bs_code(symbol), "date,open,high,low,close,volume,amount",
                start_date=start.isoformat(), end_date=end.isoformat(),
                frequency="d", adjustflag=flag)
            if rs.error_code != "0":
                raise ProviderUnavailable(f"baostock query failed: {rs.error_code} {rs.error_msg}")
            out = []
            while rs.next():
                r = rs.get_row_data()
                try:
                    d = date.fromisoformat(r[0])
                except (ValueError, IndexError):
                    continue
                out.append(DailyBar(code=symbol.zfill(6), trade_date=d, open=_dec(r[1]),
                                    high=_dec(r[2]), low=_dec(r[3]), close=_dec(r[4]),
                                    volume=_dec(r[5]), amount_cny=_dec(r[6])))
            return out
        finally:
            self.bs.logout()
