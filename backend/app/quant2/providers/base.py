from __future__ import annotations
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

class UnsupportedCapability(Exception):
    """Provider explicitly does not support this capability (never silent empty)."""
class ProviderUnavailable(Exception):
    """Upstream unavailable. status_code/retry_after_seconds carry HTTP
    evidence (e.g. 429 + Retry-After) for the fetch queue; outcome is
    attached by the queue with attempt/retry/failure records."""
    def __init__(self, message="", *, status_code=None, retry_after_seconds=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.outcome = None

@dataclass
class FundRecord:
    code: str; name: str; fund_type: str | None = None; company: str | None = None
    manager: str | None = None; established_on: date | None = None
    scale_cny: Decimal | None = None; status: str = "unknown"
    share_class: str | None = None
    management_fee_pct: Decimal | None = None; custody_fee_pct: Decimal | None = None
    subscription_fee_pct: Decimal | None = None; redemption_fee_pct: Decimal | None = None
    benchmark_name: str | None = None; scale_as_of: date | None = None

@dataclass
class NavRecord:
    fund_code: str; nav_date: date; unit_nav: Decimal
    accumulated_nav: Decimal | None = None; daily_growth_pct: Decimal | None = None
    dividend: Decimal | None = None

@dataclass
class EtfRecord:
    code: str; name: str; latest_price: Decimal | None = None
    tracking_index: str | None = None; trading_status: str = "unknown"

@dataclass
class DailyBar:
    code: str; trade_date: date; open: Decimal | None = None; high: Decimal | None = None
    low: Decimal | None = None; close: Decimal | None = None
    volume: Decimal | None = None; amount_cny: Decimal | None = None
    change_pct: Decimal | None = None

@dataclass
class HoldingRecord:
    fund_code: str; report_period: str; asset_type: str = "stock"
    security_code: str | None = None; security_name: str | None = None
    weight_pct: Decimal | None = None; shares: Decimal | None = None
    market_value_cny: Decimal | None = None; disclosed_on: date | None = None
    # S02.3-D identity: raw upstream code + standardized market identity
    raw_security_code: str | None = None; market: str = "UNKNOWN"
    exchange: str = "UNKNOWN"; security_id: str | None = None

def infer_share_class(name: str) -> str | None:
    m = re.search(r"([A-Za-z])\s*$", name.strip())
    if m and m.group(1).upper() in "ABCDE":
        return m.group(1).upper()
    m = re.search(r"([A-Za-z])类", name)
    return m.group(1).upper() if m else None

def valid_fund_code(code: str) -> bool:
    return isinstance(code, str) and bool(re.fullmatch(r"[0-9]{6}", code))

class DataProvider:
    name = "base"
    def health(self) -> dict: return {"provider": self.name, "status": "unknown"}
    def get_fund_list(self) -> list[FundRecord]: raise UnsupportedCapability(f"{self.name}: get_fund_list UNSUPPORTED")
    def get_fund_info(self, code: str) -> FundRecord: raise UnsupportedCapability(f"{self.name}: get_fund_info UNSUPPORTED")
    def get_fund_nav(self, code: str, start: date | None = None) -> list[NavRecord]: raise UnsupportedCapability(f"{self.name}: get_fund_nav UNSUPPORTED")
    def get_etf_list(self) -> list[EtfRecord]: raise UnsupportedCapability(f"{self.name}: get_etf_list UNSUPPORTED")
    def get_etf_daily(self, code: str, start: date, end: date) -> list[DailyBar]: raise UnsupportedCapability(f"{self.name}: get_etf_daily UNSUPPORTED")
    def get_index_daily(self, code: str, start: date, end: date) -> list[DailyBar]: raise UnsupportedCapability(f"{self.name}: get_index_daily UNSUPPORTED")
    def get_fund_holdings(self, code: str, year: str) -> list[HoldingRecord]: raise UnsupportedCapability(f"{self.name}: get_fund_holdings UNSUPPORTED")
