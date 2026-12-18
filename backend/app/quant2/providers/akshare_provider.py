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
from ..security_identity import normalize_security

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
        name = items.get("基金名称") or items.get("基金简称")
        if not name or name.strip() == code:
            raise ProviderUnavailable(f"fund {code}: upstream returned no real fund name")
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
    def get_etf_daily(self, code: str, start: date, end: date,
                      adjust: str = "") -> list[DailyBar]:
        # adjust: "" = unadjusted (NONE), "qfq" = forward, "hfq" =
        # backward; callers must record which basis they requested --
        # bases are separate series downstream (D02-B02).
        if adjust not in ("", "qfq", "hfq"):
            raise ValueError(f"adjust must be '', 'qfq' or 'hfq': {adjust!r}")
        df = self._call("fund_etf_hist_em", symbol=code, period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"), adjust=adjust)
        return [DailyBar(code=code, trade_date=_date(r["日期"]), open=_dec(r.get("开盘")),
                         high=_dec(r.get("最高")), low=_dec(r.get("最低")), close=_dec(r.get("收盘")),
                         volume=_dec(r.get("成交量")), amount_cny=_dec(r.get("成交额")),
                         change_pct=_dec(r.get("涨跌幅")))
                for _, r in df.iterrows() if _date(r["日期"])]
    def get_etf_daily_sina(self, provider_code: str) -> list[dict]:
        """D02-B02 sina candidate (fund_etf_hist_sina, symbol sh510050 /
        sz159919). Fields date/open/high/low/close/volume; no amount,
        no change_pct -- missing stays None, never zero-filled. The
        adjustment basis of the sina klc series is unverified, so
        downstream records UNKNOWN, never NONE. Volume unit unverified."""
        df = self._call("fund_etf_hist_sina", symbol=provider_code)
        out = []
        for _, r in df.iterrows():
            d = _date(r.get("date"))
            if d is None:
                continue
            out.append({"trade_date": d, "open": _dec(r.get("open")),
                        "high": _dec(r.get("high")), "low": _dec(r.get("low")),
                        "close": _dec(r.get("close")),
                        "volume": _dec(r.get("volume")), "amount": None,
                        "change_pct": None})
        return sorted(out, key=lambda x: x["trade_date"])
    def get_etf_spot_raw(self) -> list[dict]:
        """fund_etf_spot_em raw rows (all upstream columns as strings)
        for field evidence only; spot values are intraday snapshots,
        never ingested as daily bars or NAV/IOPV without verification."""
        df = self._call("fund_etf_spot_em")
        return [{str(k): (None if v is None else str(v))
                 for k, v in r.items()} for _, r in df.iterrows()]
    def get_index_daily(self, code: str, start: date, end: date) -> list[DailyBar]:
        df = self._call("index_zh_hist_em", symbol=code, period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
        return [DailyBar(code=code, trade_date=_date(r["日期"]), open=_dec(r.get("开盘")),
                         high=_dec(r.get("最高")), low=_dec(r.get("最低")), close=_dec(r.get("收盘")),
                         volume=_dec(r.get("成交量")), amount_cny=_dec(r.get("成交额")),
                         change_pct=_dec(r.get("涨跌幅")))
                for _, r in df.iterrows() if _date(r["日期"])]
    def get_index_daily_sina(self, provider_code: str) -> list[dict]:
        """D02-B01 primary candidate (probe OK 2026-12-18, 8 broad indices).
        Fields date/open/high/low/close/volume; no amount, no change_pct --
        missing stays None, never zero-filled. Volume unit unverified."""
        df = self._call("index_zh_daily_sina", symbol=provider_code)
        out = []
        for _, r in df.iterrows():
            d = _date(r.get("date"))
            if d is None:
                continue
            out.append({"trade_date": d, "open": _dec(r.get("open")),
                        "high": _dec(r.get("high")), "low": _dec(r.get("low")),
                        "close": _dec(r.get("close")),
                        "volume": _dec(r.get("volume")), "amount": None,
                        "change_pct": None})
        return sorted(out, key=lambda x: x["trade_date"])
    # --- S02.3 market data extensions (each verified separately; upstream
    # eastmoney push2 may rate-limit -> ProviderUnavailable, never faked) ---
    def get_stock_daily(self, symbol: str, start: date, end: date, adjust: str = "") -> list[DailyBar]:
        df = self._call("stock_zh_a_hist_em", symbol=symbol.zfill(6), period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"),
                        adjust=adjust)
        return [DailyBar(code=symbol.zfill(6), trade_date=_date(r["日期"]), open=_dec(r.get("开盘")),
                         high=_dec(r.get("最高")), low=_dec(r.get("最低")), close=_dec(r.get("收盘")),
                         volume=_dec(r.get("成交量")), amount_cny=_dec(r.get("成交额")),
                         change_pct=_dec(r.get("涨跌幅")))
                for _, r in df.iterrows() if _date(r["日期"])]
    def get_industry_boards(self) -> list[dict]:
        df = self._call("stock_board_industry_name_em")
        return [{"board_code": str(r.get("板块代码") or ""), "board_name": str(r.get("板块名称") or ""),
                 "change_pct": str(_dec(r.get("涨跌幅")) or ""), "source": "akshare"}
                for _, r in df.iterrows()]
    def get_concept_boards(self) -> list[dict]:
        df = self._call("stock_board_concept_name_em")
        return [{"board_code": str(r.get("板块代码") or ""), "board_name": str(r.get("板块名称") or ""),
                 "change_pct": str(_dec(r.get("涨跌幅")) or ""), "source": "akshare"}
                for _, r in df.iterrows()]
    def get_capital_flow(self, symbol: str) -> list[dict]:
        market = "sh" if symbol.zfill(6)[0] in "69" else "sz"
        df = self._call("stock_fund_flow_individual_hist_em", symbol=symbol.zfill(6), market=market)
        return [{str(k): (None if v is None else str(v)) for k, v in r.items()}
                for _, r in df.tail(30).iterrows()]
    def get_macro(self, indicator: str = "gdp") -> list[dict]:
        fn = {"gdp": "macro_china_gdp", "cpi": "macro_china_cpi",
              "pmi": "macro_china_pmi"}.get(indicator)
        if fn is None:
            from .base import UnsupportedCapability
            raise UnsupportedCapability(f"akshare macro indicator {indicator} UNSUPPORTED")
        df = self._call(fn)
        return [{str(k): (None if v is None else str(v)) for k, v in r.items()}
                for _, r in df.tail(40).iterrows()]
    def get_bond_yield(self) -> list[dict]:
        df = self._call("bond_zh_us_yield_em")
        return [{str(k): (None if v is None else str(v)) for k, v in r.items()}
                for _, r in df.tail(30).iterrows()]
    def get_stock_daily_alt(self, symbol: str, start: date, end: date,
                            source: str = "sina", adjust: str = "qfq") -> list[DailyBar]:
        """Non-push2 fallback (probe PASS 2026-12-17): sina/tx, volume in shares."""
        prefix = "sh" if symbol.zfill(6)[0] in "69" else "sz"
        fn = "stock_zh_a_hist_sina" if source == "sina" else "stock_zh_a_hist_tx"
        df = self._call(fn, symbol=prefix + symbol.zfill(6), period="daily",
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"),
                        adjust=adjust) if source == "sina" else self._call(
                        fn, symbol=prefix + symbol.zfill(6),
                        start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"),
                        adjust=adjust)
        out = []
        for _, r in df.iterrows():
            d = _date(r.get("date"))
            if d:
                out.append(DailyBar(code=symbol.zfill(6), trade_date=d, open=_dec(r.get("open")),
                                    high=_dec(r.get("high")), low=_dec(r.get("low")),
                                    close=_dec(r.get("close")), volume=_dec(r.get("volume")),
                                    amount_cny=_dec(r.get("amount"))))
        return out
    def get_stock_adjust_factor_sina(self, provider_code: str) -> list[dict]:
        """D02-B03 independent factor table (probe 2026-12-18):
        stock_zh_a_hist_sina adjust='hfq-factor' returns change points
        date/hfq_factor (factor as str) from sina hfq.js, separate from
        the price interface. Backward price = raw * hfq_factor per
        akshare source; anchored 1.0 at listing. Ex-date semantics not
        independently verified downstream (UNVERIFIED)."""
        df = self._call("stock_zh_a_hist_sina", symbol=provider_code,
                        period="daily", start_date="19900101",
                        end_date="20991231", adjust="hfq-factor")
        out = []
        for _, r in df.iterrows():
            d = _date(r.get("date"))
            if d is None:
                continue
            raw = r.get("hfq_factor")
            out.append({"effective_date": d, "factor": _dec(raw),
                        "raw_factor_text": None if raw is None else str(raw)})
        return sorted(out, key=lambda x: x["effective_date"])
    def get_stock_dividend_cninfo(self, code: str) -> list[dict]:
        """D02-B04 probe 2026-12-18: stock_dividend_cninfo fields
        实施方案公告日期/分红类型/送股比例/转增比例/派息比例(per 10
        shares)/股权登记日/除权日/派息日/实施方案分红说明/报告时间.
        Date precision only; secondary aggregator view, not the
        official announcement original. NaN 送股/转增 becomes explicit
        zero ONLY when the description text evidences a pure-cash
        plan (contains 派 and no 送/转); otherwise stays unknown."""
        df = self._call("stock_dividend_cninfo", symbol=code.zfill(6))
        out = []
        for _, r in df.iterrows():
            desc = str(r.get("实施方案分红说明") or "")
            bonus, cap = _dec(r.get("送股比例")), _dec(r.get("转增比例"))
            detail = {}
            if bonus is None and cap is None and "派" in desc \
                    and "送" not in desc and "转" not in desc:
                bonus, cap = Decimal(0), Decimal(0)
                detail["zero_share_components_basis"] = \
                    "pure_cash_description_text"
            ex = _date(r.get("除权日"))
            subtype = "|".join(x for x in (
                str(r.get("分红类型") or ""), str(r.get("报告时间") or ""))
                if x and x != "nan") or None
            out.append({
                "announcement_date": _date(r.get("实施方案公告日期")),
                "event_subtype": subtype,
                "event_status": "IMPLEMENTED" if ex and ex <= date.today()
                else "ANNOUNCED",
                "record_date": _date(r.get("股权登记日")), "ex_date": ex,
                "implementation_date": ex,
                "payment_date": _date(r.get("派息日")),
                "cash_amount": _dec(r.get("派息比例")),
                "bonus_ratio": bonus, "capitalization_ratio": cap,
                "split_ratio": Decimal(0), "rights_ratio": None,
                "rights_price": None,
                "detail": {**detail, "description": desc[:200]}})
        return out
    def get_stock_dividend_sina(self, code: str) -> list[dict]:
        """D02-B04 probe 2026-12-18: stock_history_dividend_detail
        (indicator=分红) fields 公告日期/送股/转增/派息(per 10
        shares, explicit 0)/进度/除权除息日/股权登记日/红股上市日.
        Announcement stage unspecified; 1900-01-01 sentinel -> None.
        Rights issues are a separate indicator (配股), not merged."""
        df = self._call("stock_history_dividend_detail",
                        symbol=code.zfill(6), indicator="分红")
        out = []
        for _, r in df.iterrows():
            ann = _date(r.get("公告日期"))
            if ann is not None and ann.year < 1990:
                ann = None
            progress = str(r.get("进度") or "")
            status = ("IMPLEMENTED" if "实施" in progress else
                      "PLANNED" if "预案" in progress else "UNKNOWN")
            out.append({
                "announcement_date": ann, "event_subtype": None,
                "event_status": status,
                "record_date": _date(r.get("股权登记日")),
                "ex_date": _date(r.get("除权除息日")),
                "implementation_date": _date(r.get("除权除息日")),
                "payment_date": None,
                "cash_amount": _dec(r.get("派息")),
                "bonus_ratio": _dec(r.get("送股")),
                "capitalization_ratio": _dec(r.get("转增")),
                "split_ratio": Decimal(0), "rights_ratio": None,
                "rights_price": None,
                "detail": {"progress": progress}})
        return out
    def get_stock_news(self, symbol: str) -> list[dict]:
        df = self._call("stock_news_em", symbol=symbol.zfill(6))
        return [{str(k): (None if v is None else str(v)) for k, v in r.items()}
                for _, r in df.iterrows()]
    def get_global_news(self) -> list[dict]:
        df = self._call("stock_news_global_em")
        return [{str(k): (None if v is None else str(v)) for k, v in r.items()}
                for _, r in df.head(100).iterrows()]
    def get_fund_holdings(self, code: str, year: str) -> list[HoldingRecord]:
        # fund_portfolio_hold_em columns (verified S01): 序号/股票代码/股票名称/
        # 占净值比例/持股数/持仓市值/季度. It carries NO disclosure-date column,
        # so disclosed_on stays None (never report_period/fetched_at) unless a
        # future upstream version actually returns one of the columns below.
        df = self._call("fund_portfolio_hold_em", symbol=code, date=year)
        out = []
        for _, r in df.iterrows():
            disclosed = None
            for col in ("披露日期", "公告日期", "披露时间"):
                if col in df.columns:
                    disclosed = _date(r.get(col))
                    if disclosed: break
            # S02.3-D: preserve the RAW upstream code verbatim. Probed
            # 2026-12-17 (012650/2025, 183 rows): eastmoney returns HK
            # codes as 5-digit strings ('00981'/'00175'/'00425') and
            # mainland codes as 6-digit strings, so raw length is market
            # metadata. Never zfill across markets (pre-S02.3-C bug:
            # HK 00175 -> '000175', indistinguishable from Shenzhen).
            raw_code = str(r["股票代码"]).strip()
            ident = normalize_security(raw_code)
            out.append(HoldingRecord(
                fund_code=code, report_period=str(r.get("季度") or year),
                raw_security_code=raw_code or None,
                security_code=ident.code if ident else None,
                market=ident.market if ident else "UNKNOWN",
                exchange=ident.exchange if ident else "UNKNOWN",
                security_id=ident.security_id if ident else None,
                security_name=str(r["股票名称"]),
                weight_pct=_dec(r.get("占净值比例")), shares=_dec(r.get("持股数")),
                market_value_cny=_dec(r.get("持仓市值")), disclosed_on=disclosed))
        return out
    # --- D02-A probed interfaces (2026-12-18 live probe, akshare 1.20.81) ---
    def get_fund_overview(self, code: str) -> FundRecord:
        """fund_overview_em: 1x18 (name/type/scale+as_of/manager/fees/benchmark)."""
        import re as _re
        df = self._call("fund_overview_em", symbol=code)
        if df is None or len(df) == 0:
            raise ProviderUnavailable(f"fund {code}: overview empty")
        r = df.iloc[0]
        name = str(r.get("基金简称") or "").strip()
        if not name or name == code:
            raise ProviderUnavailable(f"fund {code}: overview no real name")
        scale, scale_as_of = None, None
        m = _re.search(r"([\d,.]+)\s*(亿|万)?元?.*?截止至：(\d{4})年(\d{2})月(\d{2})日",
                       str(r.get("净资产规模") or ""))
        if m:
            mult = {"亿": Decimal(10) ** 8, "万": Decimal(10) ** 4}.get(m.group(2), Decimal(1))
            scale = (_dec(m.group(1)) or Decimal(0)) * mult or None
            scale_as_of = date(int(m.group(3)), int(m.group(4)), int(m.group(5)))
        def _pct(col):
            mm = _re.search(r"([\d.]+)\s*%", str(r.get(col) or ""))
            return Decimal(mm.group(1)) if mm else None
        est = _re.search(r"(\d{4})年(\d{2})月(\d{2})日", str(r.get("成立日期/规模") or ""))
        return FundRecord(
            code=code, name=name, fund_type=str(r.get("基金类型") or "") or None,
            company=str(r.get("基金管理人") or "") or None,
            manager=str(r.get("基金经理人") or "") or None,
            established_on=date(int(est.group(1)), int(est.group(2)), int(est.group(3))) if est else None,
            scale_cny=scale, scale_as_of=scale_as_of,
            share_class=infer_share_class(name),
            management_fee_pct=_pct("管理费率"), custody_fee_pct=_pct("托管费率"),
            benchmark_name=str(r.get("业绩比较基准") or "") or None)
    def get_fund_dividends(self, code: str) -> list[dict]:
        """fund_open_fund_info_em 分红送配详情: 每10份派现金X元 (raw kept)."""
        import re as _re
        df = self._call("fund_open_fund_info_em", symbol=code, indicator="分红送配详情")
        out = []
        for _, r in df.iterrows():
            raw_text = str(r.get("每10份分红") or "")
            m = _re.search(r"每10份派现金\s*([\d.]+)\s*元", raw_text)
            out.append({"record_date": _date(r.get("权益登记日")),
                        "ex_date": _date(r.get("除息日")),
                        "pay_date": _date(r.get("分红发放日")),
                        "raw_amount": Decimal(m.group(1)) if m else None,
                        "raw_unit": "PER_10_SHARES", "raw_text": raw_text})
        return out
    def get_fund_fee_tiers_raw(self, code: str) -> list[tuple[str, str, str]]:
        """fund_fee_em 申购/赎回费率 raw (fee_type, scope, rate) rows."""
        out = []
        for fee_type, indicators, scope_col, rate_col in (
                ("SUBSCRIPTION", ("申购费率", "申购费率（前端）"),
                 "适用金额", "原费率|天天基金优惠费率"),
                ("REDEMPTION", ("赎回费率",), "适用期限", "赎回费率")):
            df, last_err = None, None
            for indicator in indicators:
                try:
                    df = self._call("fund_fee_em", symbol=code, indicator=indicator)
                    break
                except ProviderUnavailable as e:
                    last_err = e
            if df is None:
                raise last_err
            for _, r in df.iterrows():
                out.append((fee_type, str(r.get(scope_col) or ""),
                            str(r.get(rate_col) or "")))
        return out
