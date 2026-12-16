"""Fund-company official disclosure provider: reserved, UNSUPPORTED in S01
(owner-submitted import remains the existing path; nothing fabricated)."""
from .base import DataProvider
class OfficialProvider(DataProvider):
    name = "official"
    def health(self): return {"provider": self.name, "status": "unsupported_in_s01"}
