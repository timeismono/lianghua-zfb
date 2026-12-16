"""AKShare provider (owner-authorized personal research, S01 primary source).

Verified against akshare==1.20.81 on 2026-12-16:
- fund_name_em() -> 30838 funds (code/name/type)
- fund_open_fund_info_em(symbol, indicator='单位净值走势'|'累计净值走势')
- fund_portfolio_hold_em(symbol, date='2025')
- fund_etf_spot_em() / fund_etf_hist_em(...) / index_zh_hist_em(...)
  (eastmoney push2; rate-limited from this VM during verification)
Real disclosure time is not provided: available_at stays NULL downstream.
"""
from __future__ import annotations
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from app.config import settings
from .base import (DailyBar, DataProvider, EtfRecord, FundRecord, HoldingRecord,
                   NavRecord, ProviderUnavailable, infer_share_class)

def _dec(v) -> Decimal | None:
    try:
        if v is None or str(v).strip() in ("", "--", "nan", "NaN"): return None
        return Decimal(str(v).replace(",", "").replace("%", ""))
    except (InvalidOperation, ValueError):
        return None

def _date(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None

class AkshareProvider(DataProvider):
    name = "akshare"
    def __init__(self, ak_module=None, interval: float | None = None, retries: int | None = None, sleep=time.sleep):
        self._ak = ak_module
        self.interval = settings.quant2_request_interval_seconds if interval is None else interval
        self.retries = settings.quant2_max_retries if retries is None else retries
        self._sleep = sleep
        self._last_call = 0.0
    @property
    def ak(self):
        if self._ak is None:
            try:
                import akshare as ak
            except ImportError as e:
                raise ProviderUnavailable("akshare not installed (pin akshare==1.20.81)") from e
            self._ak = ak
        return self._ak
    def health(self) -> dict:
        try:
            v = getattr(self.ak, "__version__", "unknown")
            return {"provider": self.name, "status": "configured", "version": v,
                    "enabled": settings.akshare_enabled}
        except ProviderUnavailable as e:
            return {"provider": self.name, "status": "unavailable", "error": str(e),
                    "enabled": settings.akshare_enabled}
    def _call(self, fn_name: str, **kwargs):
        last = None
        for attempt in range(max(1, self.retries)):
            wait = self.interval - (time.monotonic() - self._last_call)
            if wait > 0: self._sleep(wait)
            try:
                result = getattr(self.ak, fn_name)(**kwargs)
                self._last_call = time.monotonic()
                return result
            except Exception as e:  # upstream failure: retry with backoff, then surface
                self._last_call = time.monotonic()
                last = e
                if attempt + 1 < self.retries: self._sleep(min(2 ** attempt, 8))
        raise ProviderUnavailable(f"akshare.{fn_name} failed after {self.retries} tries: {last}") from last
    def get_fund_list(self) -> list[FundRecord]:
        df = self._call("fund_name_em")
        out = []
        for _, r in df.iterrows():
            code = str(r["基金代码"]).zfill(6); name = str(r["基金简称"])
            out.append(FundRecord(code=code, name=name, fund_type=str(r.get("基金类型") or "") or None,
                                  share_class=infer_share_class(name)))
        return out
    def get_fund_info(self, code: str) -> FundRecord:
        # xueqiu basic info; fields vary, only map what is actually returned.
        df = self._call("fund_individual_basic_info_xq", symbol=code)
        items = {str(r["item"]): str(r["value"]) for _, r in df.iterrows()}
        name = items.get("基金名称") or items.get("基金简称") or code
        # Xueqiu actually returns 成立时间 / 最新规模 (verified 2026-12-16).
        scale = None
        raw_scale = items.get("最新规模") or items.get("基金规模") or ""
        m = __import__("re").search(r"([\d,.]+)\s*(亿|万)?", raw_scale)
        if m:
            mult = {"亿": Decimal(10) ** 8, "万": Decimal(10) ** 4}.get(m.group(2), Decimal(1))
            scale = (_dec(m.group(1)) or Decimal(0)) * mult or None
        return FundRecord(code=code, name=name, fund_type=items.get("基金类型"),
                          company=items.get("基金公司"), manager=items.get("基金经理"),
                          established_on=_date(items.get("成立时间") or items.get("成立日期") or ""),
                          scale_cny=scale,
                          share_class=infer_share_class(name))
    def get_fund_nav(self, code: str, start: date | None = None) -> list[NavRecord]:
        unit = self._call("fund_open_fund_info_em", symbol=code, indicator="单位净值走势")
        accum = {}
        try:
            adf = self._call("fund_open_fund_info_em", symbol=code, indicator="累计净值走势")
            accum = {str(r["净值日期"])[:10]: _dec(r["累计净值"]) for _, r in adf.iterrows()}
        except ProviderUnavailable:
            accum = {}
        out = []
        for _, r in unit.iterrows():
            d = _date(r["净值日期"]); u = _dec(r["单位净值"])
            if d is None or u is None: continue
            if start and d < start: continue
            out.append(NavRecord(fund_code=code, nav_date=d, unit_nav=u,
                                 accumulated_nav=accum.get(d.isoformat()),
                                 daily_growth_pct=_dec(r.get("日增长率"))))
        return sorted(out, key=lambda x: x.nav_date)
    def get_etf_list(self) -> list[EtfRecord]:
        df = self._call("fund_etf_spot_em")
        out = []
        for _, r in df.iterrows():
            out.append(EtfRecord(code=str(r["代码"]).zfill(6), name=str(r["名称"]),
                                 latest_price=_dec(r.get("最新价"))))
        return out
    def get_etf_daily(self, code: str, start: date, end: date) -> list[DailyBar]:
        df = self._call("fund_etf_hist_em", symbol=code, period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"), adjust="")
        return [DailyBar(code=code, trade_date=_date(r["日期"]), open=_dec(r.get("开盘")),
                         high=_dec(r.get("最高")), low=_dec(r.get("最低")), close=_dec(r.get("收盘")),
                         volume=_dec(r.get("成交量")), amount_cny=_dec(r.get("成交额")),
                         change_pct=_dec(r.get("涨跌幅")))
                for _, r in df.iterrows() if _date(r["日期"])]
    def get_index_daily(self, code: str, start: date, end: date) -> list[DailyBar]:
        df = self._call("index_zh_hist_em", symbol=code, period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
        return [DailyBar(code=code, trade_date=_date(r["日期"]), open=_dec(r.get("开盘")),
                         high=_dec(r.get("最高")), low=_dec(r.get("最低")), close=_dec(r.get("收盘")),
                         volume=_dec(r.get("成交量")), amount_cny=_dec(r.get("成交额")),
                         change_pct=_dec(r.get("涨跌幅")))
                for _, r in df.iterrows() if _date(r["日期"])]
    def get_fund_holdings(self, code: str, year: str) -> list[HoldingRecord]:
        df = self._call("fund_portfolio_hold_em", symbol=code, date=year)
        return [HoldingRecord(fund_code=code, report_period=str(r.get("季度") or year),
                              security_code=str(r["股票代码"]).zfill(6), security_name=str(r["股票名称"]),
                              weight_pct=_dec(r.get("占净值比例")), shares=_dec(r.get("持股数")),
                              market_value_cny=_dec(r.get("持仓市值")))
                for _, r in df.iterrows()]
