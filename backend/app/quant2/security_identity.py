"""S02.3-C security identity: a bare 6-digit number is NOT a unique
security identifier. Identity = (market, code):

- A-shares (SH/SZ/BJ): 6 digits; market inferred from the exchange prefix
  rules (6/9/5 -> SH incl. STAR/B-shares/SH ETFs, 0/2/3/1 -> SZ incl.
  ChiNext/SZ B-shares/SZ ETFs+LOFs, 4/8 -> BJ).
- HKEX: 1-5 digits, canonical storage zero-padded to 5 (00700). A bare
  <=5-digit number in news text is too ambiguous (dates, amounts) and is
  only recognised in qualified form (00700.HK / HK00700 / 港股00700).
- Explicit forms win over inference: 688041.SH, SH688041, sh.688041,
  00700.HK, HK:00700.

Company entity != security entity: the same issuer listed in two markets
(A+H) is two securities; they are never merged here. Historical names /
aliases come from holding-disclosure evidence (same identity, name changed
across report periods), never from guessing.
"""
from __future__ import annotations
import re
from dataclasses import dataclass

_MARKET_ALIASES = {"SH": "SH", "SS": "SH", "SSE": "SH", "SZ": "SZ", "SZSE": "SZ",
                   "BJ": "BJ", "BSE": "BJ", "HK": "HK", "HKEX": "HK", "HKG": "HK"}


@dataclass(frozen=True)
class SecurityIdentity:
    market: str          # SH / SZ / BJ / HK / UNKNOWN
    code: str            # canonical: A-share 6 digits, HK 5 digits zero-padded

    @property
    def qualified_id(self) -> str:
        return f"{self.market}:{self.code}"


def _a_share_market(code6: str) -> str:
    head = code6[0]
    if head in "695":
        return "SH"
    if head in "0231":
        return "SZ"
    if head in "48":
        return "BJ"
    return "UNKNOWN"  # e.g. 7xxxxx: no current A-share board; do not guess


def normalize_security(raw: str | None) -> SecurityIdentity | None:
    """Canonical identity for a stored/upstream security code, or None if
    the value cannot be a security code at all. Accepts qualified forms
    (688041.SH / SH688041 / HK:00700) and bare codes (688041 / 00700 / 700).
    Bare 1-5 digits are HK (zero-padded); bare 6 digits are A-share/BJ by
    prefix. NOTE: legacy rows corrupted by zfill(6) (HK 00700 -> 000700)
    are indistinguishable from SZ 000700 and are NOT silently reinterpreted.
    """
    if raw is None:
        return None
    s = str(raw).strip().upper().replace(" ", "")
    if not s or s in ("NAN", "NONE", "-"):
        return None
    m = re.fullmatch(r"(?:(SH|SS|SSE|SZ|SZSE|BJ|BSE|HK|HKEX|HKG)[:.]?)?(\d{1,6})"
                     r"(?:\.(SH|SS|SSE|SZ|SZSE|BJ|BSE|HK|HKEX|HKG))?", s)
    if not m:
        return None
    prefix, digits, suffix = m.group(1), m.group(2), m.group(3)
    explicit = _MARKET_ALIASES.get(prefix or suffix or "")
    if explicit == "HK" or (explicit is None and len(digits) <= 5):
        if len(digits) > 5:
            return None
        return SecurityIdentity("HK", digits.zfill(5))
    if len(digits) != 6:
        return None
    market = explicit or _a_share_market(digits)
    return SecurityIdentity(market, digits)


def canonical_storage_code(raw: str | None) -> str | None:
    """Code as stored in quant2_fund_holdings.security_code: A-share/BJ
    6 digits, HK 5 digits zero-padded. Never zfill(6) an HK code."""
    ident = normalize_security(raw)
    return ident.code if ident else None


_QUALIFIED_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:"
    r"(SH|SS|SZ|BJ|HK)[:.]?(\d{6}|\d{1,5})(?!\d)"          # SH688041 / HK00700
    r"|(\d{6}|\d{1,5})\.(SH|SS|SZ|BJ|HK)(?![0-9A-Za-z])"  # 688041.SH / 00700.HK
    r"|港股\s*(\d{1,5})(?!\d))", re.I)
_BARE6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


@dataclass(frozen=True)
class CodeMention:
    identity: SecurityIdentity
    matched_text: str
    explicit_market: bool


def extract_code_mentions(text: str) -> list[CodeMention]:
    """Security-code mentions in news text. Qualified forms carry an
    explicit market; bare 6-digit numbers get prefix-inferred market and
    must still be validated against a real profile/holding downstream.
    Bare <=5-digit numbers are never extracted (too ambiguous)."""
    out: list[CodeMention] = []
    seen: set[str] = set()
    covered: list[tuple[int, int]] = []
    for m in _QUALIFIED_RE.finditer(text):
        if m.group(1):
            ident = normalize_security(f"{m.group(1)}{m.group(2)}")
        elif m.group(3):
            ident = normalize_security(f"{m.group(3)}.{m.group(4)}")
        else:
            ident = normalize_security(f"HK{m.group(5)}")
        covered.append(m.span())
        if ident and ident.qualified_id not in seen:
            seen.add(ident.qualified_id)
            out.append(CodeMention(ident, m.group(0), True))
    for m in _BARE6_RE.finditer(text):
        if any(a <= m.start() < b for a, b in covered):
            continue
        ident = normalize_security(m.group(1))
        if ident and ident.qualified_id not in seen:
            seen.add(ident.qualified_id)
            out.append(CodeMention(ident, m.group(0), False))
    return out
