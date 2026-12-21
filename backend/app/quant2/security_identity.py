"""Unified security identity (S02.3-C, standardized in S02.3-D).

A bare code is NOT a unique security identifier. Identity =
(market, code), rendered as security_id "MARKET:CODE":

- CN_SH  Shanghai A-shares/STAR/SH B-shares/SH ETFs+LOFs: 6 digits
         (prefix 6/9/5, except 920xxx which is Beijing).
- CN_SZ  Shenzhen A-shares/ChiNext/SZ B-shares/SZ ETFs+LOFs: 6 digits
         (prefix 0/2/3/1).
- CN_BJ  Beijing Stock Exchange: 6 digits (920xxx current; legacy
         43/83/87/88 and other 4/8 prefixes).
- HK     HKEX: 1-5 digits, canonical zero-padded to 5 (00175).
- US     US-listed ticker: 1-6 letters, optional class suffix (BRK.B).
- UNKNOWN market cannot be confirmed; never guessed from a name.

Raw upstream codes are preserved by callers (raw_security_code); the
canonical code + market + raw value make normalization reversible.
Eastmoney fund-holding rows (AKShare fund_portfolio_hold_em, probed
2026-12-17, fund 012650/2025) return HK codes as 5-digit strings
('00981'/'00175'/'00425') and A-shares as 6-digit strings, so raw code
LENGTH is real market metadata: 5 digits = HK, 6 digits = mainland.
Legacy rows written before S02.3-C were zfill(6)-polluted (HK 00175 ->
'000175'), which is indistinguishable from a Shenzhen code; those rows
are migrated to market=UNKNOWN and only repaired in place when a fresh
upstream row (raw code + same name/period) proves the identity. They
are never silently reinterpreted.

Company entity != security entity: A+H dual listings are two
securities and are never merged. Historical names/aliases come from
holding-disclosure evidence, never from guessing.

News text: qualified forms (688041.SH / SH688041 / CN_SH:688041 /
00700.HK / HK:00175 / 港股00175 / AAPL.US) carry an explicit market;
bare 6-digit numbers get prefix-inferred market and must still be
validated downstream. Bare <=5-digit numbers and bare US tickers are
never extracted from text (too ambiguous).
"""
from __future__ import annotations
import re
from dataclasses import dataclass

MARKETS = ("CN_SH", "CN_SZ", "CN_BJ", "HK", "US", "UNKNOWN")

_MARKET_ALIASES = {
    "SH": "CN_SH", "SS": "CN_SH", "SSE": "CN_SH", "CN_SH": "CN_SH",
    "SZ": "CN_SZ", "SZSE": "CN_SZ", "CN_SZ": "CN_SZ",
    "BJ": "CN_BJ", "BSE": "CN_BJ", "CN_BJ": "CN_BJ",
    "HK": "HK", "HKEX": "HK", "HKG": "HK",
    "US": "US", "NASDAQ": "US", "NYSE": "US", "AMEX": "US",
}

EXCHANGES = {"CN_SH": "SSE", "CN_SZ": "SZSE", "CN_BJ": "BSE",
             "HK": "HKEX", "US": "UNKNOWN", "UNKNOWN": "UNKNOWN"}

# Pre-S02.3-D qualified ids stored in news entity links (SH:688041 ...).
_LEGACY_MARKET = {"CN_SH": "SH", "CN_SZ": "SZ", "CN_BJ": "BJ", "HK": "HK"}


@dataclass(frozen=True)
class SecurityIdentity:
    market: str          # CN_SH / CN_SZ / CN_BJ / HK / US / UNKNOWN
    code: str            # canonical: mainland 6, HK 5 zero-padded, US ticker

    @property
    def security_id(self) -> str:
        return f"{self.market}:{self.code}"

    @property
    def qualified_id(self) -> str:  # back-compat alias
        return self.security_id

    @property
    def exchange(self) -> str:
        return EXCHANGES.get(self.market, "UNKNOWN")

    def legacy_ids(self) -> list[str]:
        """Older entity_id spellings for the same security (link lookup)."""
        out = [self.security_id, self.code]
        legacy = _LEGACY_MARKET.get(self.market)
        if legacy:
            out.append(f"{legacy}:{self.code}")
        return out


def _mainland_market(code6: str) -> str:
    if code6.startswith("920") or code6[:2] in ("43", "83", "87", "88"):
        return "CN_BJ"
    head = code6[0]
    if head in "695":
        return "CN_SH"
    if head in "0231":
        return "CN_SZ"
    if head in "48":
        return "CN_BJ"
    return "UNKNOWN"  # e.g. 7xxxxx: no current mainland board; do not guess


_US_TICKER = re.compile(r"[A-Z]{1,6}(?:[./-][A-Z]{1,2})?")


def normalize_security(raw: str | None) -> SecurityIdentity | None:
    """Canonical identity for a raw upstream/stored security code, or None
    if the value cannot be a security code at all. Accepts qualified
    forms (688041.SH / SH688041 / CN_SH:688041 / HK:00175 / AAPL.US),
    bare mainland 6-digit, bare HK 1-5 digit and bare US tickers.
    Market is derived from code form/prefix metadata only, never name."""
    if raw is None:
        return None
    s = str(raw).strip().upper().replace(" ", "")
    if not s or s in ("NAN", "NONE", "-"):
        return None
    m = re.fullmatch(
        r"(?:(CN_SH|CN_SZ|CN_BJ|SH|SS|SSE|SZ|SZSE|BJ|BSE|HK|HKEX|HKG|US|NASDAQ|NYSE)[:.]?)?"
        r"(\d{1,6})"
        r"(?:\.(CN_SH|CN_SZ|CN_BJ|SH|SS|SSE|SZ|SZSE|BJ|BSE|HK|HKEX|HKG|US))?", s)
    if m:
        prefix, digits, suffix = m.group(1), m.group(2), m.group(3)
        explicit = _MARKET_ALIASES.get(prefix or suffix or "")
        if explicit == "US":
            return None  # numeric code is not a US ticker
        if explicit == "HK" or (explicit is None and len(digits) <= 5):
            if len(digits) > 5:
                return None
            return SecurityIdentity("HK", digits.zfill(5))
        if len(digits) != 6:
            return None
        return SecurityIdentity(explicit or _mainland_market(digits), digits)
    # US ticker, optionally qualified (AAPL / BRK.B / US:AAPL / AAPL.US);
    # strip market suffix first so AAPL.US is not read as a class suffix
    s2 = re.sub(r"\.(US|NASDAQ|NYSE)$", "", s)
    m = re.fullmatch(r"(?:(US|NASDAQ|NYSE)[:.])?([A-Z]{1,6}(?:[./-][A-Z]{1,2})?)", s2)
    if m and _US_TICKER.fullmatch(m.group(2)):
        return SecurityIdentity("US", m.group(2).replace("/", ".").replace("-", "."))
    return None


def canonical_storage_code(raw: str | None) -> str | None:
    """Canonical security_code column value. Never zfill(6) an HK code:
    HK stays 5 digits, mainland 6, US ticker as-is."""
    ident = normalize_security(raw)
    return ident.code if ident else None


def identity_from_stored(market: str | None, code: str | None,
                         security_id: str | None = None) -> SecurityIdentity | None:
    """Identity of a stored holding row. Stored market/security_id win;
    UNKNOWN stays UNKNOWN (legacy possibly-polluted rows are not
    reinterpreted). Rows predating the market column (market None) fall
    back to code-form inference only where it is unambiguous."""
    if security_id:
        ident = normalize_security(security_id)
        if ident is not None:
            return ident
    if not code:
        return None
    mkt = _MARKET_ALIASES.get(str(market).strip().upper()) if market else None
    if mkt and mkt != "UNKNOWN":
        return SecurityIdentity(mkt, str(code).strip().upper())
    # UNKNOWN (or pre-column) rows: infer only where the stored form is
    # unambiguous (5-digit HK; 6-digit not starting with 0 cannot be a
    # polluted HK code). Ambiguous 0xxxxx stays UNKNOWN, never guessed.
    return classify_legacy_stored_code(code)


def classify_legacy_stored_code(code: str | None) -> SecurityIdentity | None:
    """Market for a pre-S02.3-D stored code, only where unambiguous:
    5-digit = HK (post-C storage), 6-digit not starting with 0 cannot be
    a zfill(6)-polluted HK code so prefix rules apply, 0xxxxx 6-digit is
    ambiguous (Shenzhen vs polluted HK) -> UNKNOWN, ticker = US."""
    if not code:
        return None
    s = str(code).strip().upper()
    if re.fullmatch(r"[0-9]{5}", s):
        return SecurityIdentity("HK", s)
    if re.fullmatch(r"[0-9]{6}", s):
        if s[0] == "0":
            return SecurityIdentity("UNKNOWN", s)
        return SecurityIdentity(_mainland_market(s), s)
    return normalize_security(s)


_QUALIFIED_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:"
    r"(CN_SH|CN_SZ|CN_BJ|SH|SS|SZ|BJ|HK|US)[:.]?(\d{6}|\d{1,5})(?!\d)"
    r"|(\d{6}|\d{1,5})\.(CN_SH|CN_SZ|CN_BJ|SH|SS|SZ|BJ|HK)(?![0-9A-Za-z])"
    r"|港股\s*(\d{1,5})(?!\d)"
    r"|([A-Z]{1,6}(?:\.[A-Z]{1,2})?)\.US(?![0-9A-Za-z])"
    r"|US[:.]([A-Z]{1,6}(?:\.[A-Z]{1,2})?)(?![0-9A-Za-z]))", re.I)
_BARE6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


@dataclass(frozen=True)
class CodeMention:
    identity: SecurityIdentity
    matched_text: str
    explicit_market: bool


def extract_code_mentions(text: str) -> list[CodeMention]:
    """Security-code mentions in news text (see module docstring)."""
    out: list[CodeMention] = []
    seen: set[str] = set()
    covered: list[tuple[int, int]] = []
    for m in _QUALIFIED_RE.finditer(text):
        if m.group(1):
            ident = normalize_security(f"{m.group(1)}:{m.group(2)}")
        elif m.group(3):
            ident = normalize_security(f"{m.group(3)}.{m.group(4)}")
        elif m.group(5):
            ident = normalize_security(f"HK{m.group(5)}")
        elif m.group(6):
            ident = normalize_security(f"{m.group(6)}.US")
        else:
            ident = normalize_security(f"US:{m.group(7)}")
        covered.append(m.span())
        if ident and ident.security_id not in seen:
            seen.add(ident.security_id)
            out.append(CodeMention(ident, m.group(0), True))
    for m in _BARE6_RE.finditer(text):
        if any(a <= m.start() < b for a, b in covered):
            continue
        ident = normalize_security(m.group(1))
        if ident and ident.security_id not in seen:
            seen.add(ident.security_id)
            out.append(CodeMention(ident, m.group(0), False))
    return out
