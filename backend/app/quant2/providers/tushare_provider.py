"""Tushare placeholder: not purchased in S01. No token -> unconfigured,
never fabricates data, never triggers paid calls."""
from app.config import settings
from .base import DataProvider, ProviderUnavailable

class TushareProvider(DataProvider):
    name = "tushare"
    def health(self) -> dict:
        configured = bool(settings.tushare_token)
        return {"provider": self.name, "enabled": settings.tushare_enabled,
                "configured": configured,
                "status": "configured" if configured else "not_configured",
                "detail": "S01 does not purchase Tushare points" if not configured else "token present"}
    def _require(self):
        if not settings.tushare_token:
            raise ProviderUnavailable("tushare not configured (no token; S01 does not purchase)")
        raise ProviderUnavailable("tushare provider not implemented in S01")
    def get_fund_list(self): self._require()
    def get_fund_info(self, code): self._require()
    def get_fund_nav(self, code, start=None): self._require()
    def get_etf_list(self): self._require()
    def get_etf_daily(self, code, start, end): self._require()
    def get_index_daily(self, code, start, end): self._require()
    def get_fund_holdings(self, code, year): self._require()
