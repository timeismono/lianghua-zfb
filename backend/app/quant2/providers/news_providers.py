"""S02.3 news providers: GDELT / Google News RSS / RSSHub (generic RSS) /
Finnhub stub. Stdlib HTTP only; SSRF guard on fetched URLs; news text is
untrusted input (never executed, HTML stripped downstream).
Only title/summary/source/url/timestamps are stored - no full-text copy.
"""
from __future__ import annotations
import json, re, socket, urllib.error, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from app.config import settings
from .base import ProviderUnavailable, UnsupportedCapability

@dataclass
class NewsRecord:
    source_id: str
    title: str
    url: str
    summary: str | None = None
    external_id: str | None = None
    language: str = "unknown"
    author: str | None = None
    published_at: datetime | None = None
    gdelt_tone: float | None = None
    raw: dict = field(default_factory=dict)

_ALLOWED_HOSTS = ("api.gdeltproject.org", "news.google.com", "rsshub.app",
                  "finnhub.io", "newsapi.org", "newsdata.io")

def _check_url(url: str):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ProviderUnavailable(f"blocked scheme {p.scheme}")
    host = (p.hostname or "").lower()
    rsshub_host = (urllib.parse.urlparse(settings.rsshub_base_url).hostname or "").lower()
    if host not in _ALLOWED_HOSTS and host != rsshub_host:
        raise ProviderUnavailable(f"SSRF guard: host {host} not allowlisted")
    # resolve and reject private/loopback targets (except explicit rsshub host config)
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ProviderUnavailable(f"dns failed {host}: {e}") from e
    for info in infos:
        ip = info[4][0]
        if ip.startswith(("127.", "10.", "192.168.", "169.254.", "::1")) or \
           re.match(r"172\.(1[6-9]|2\d|3[01])\.", ip):
            raise ProviderUnavailable(f"SSRF guard: {host} resolves to private {ip}")

def _get(url: str, timeout: int = 30) -> bytes:
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "QuantLab2-NewsCenter/1.0 (personal research)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(2_000_000)
    except urllib.error.HTTPError as e:
        # Preserve status + Retry-After so the fetch queue can cool down
        # on 429 instead of retrying blindly (S02.3-E01).
        from ..services.news_fetch_queue import parse_retry_after
        retry_after = parse_retry_after(
            e.headers.get("Retry-After") if e.headers else None)
        raise ProviderUnavailable(
            f"GET {url[:120]} failed: HTTP {e.code} {e.reason}",
            status_code=e.code, retry_after_seconds=retry_after) from e
    except Exception as e:
        raise ProviderUnavailable(f"GET {url[:120]} failed: {e}") from e

def _parse_dt(v) -> datetime | None:
    if not v:
        return None
    s = str(v).strip()
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%d%H%M%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        d = parsedate_to_datetime(s)
        return d.astimezone(timezone.utc) if d else None
    except (TypeError, ValueError):
        return None

class GdeltProvider:
    name = "gdelt"
    def fetch(self, query: str, maxrecords: int = 50) -> list[NewsRecord]:
        q = urllib.parse.urlencode({"query": query, "mode": "artlist",
                                    "maxrecords": max(1, min(maxrecords, 250)), "format": "json",
                                    "sort": "datedesc"})
        body = _get(f"https://api.gdeltproject.org/api/v2/doc/doc?{q}")
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except json.JSONDecodeError as e:
            raise ProviderUnavailable(f"gdelt non-json response: {body[:200]!r}") from e
        out = []
        for a in data.get("articles", []) or []:
            if not a.get("title") or not a.get("url"):
                continue
            tone = a.get("tone")
            out.append(NewsRecord(
                source_id="gdelt", title=str(a["title"])[:600], url=str(a["url"]),
                summary=None, external_id=str(a["url"]),
                language=str(a.get("language") or "unknown").lower(),
                author=a.get("domain"), published_at=_parse_dt(a.get("seendate")),
                gdelt_tone=float(tone) if tone is not None else None,
                raw={"domain": a.get("domain"), "sourcecountry": a.get("sourcecountry"),
                     "seendate": a.get("seendate"), "socialimage": bool(a.get("socialimage"))}))
        return out

def parse_rss(body: bytes, source_id: str, language: str = "zh") -> list[NewsRecord]:
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ProviderUnavailable(f"rss parse failed: {e}") from e
    out = []
    for item in root.iter("item"):
        def txt(tag):
            el = item.find(tag)
            return el.text.strip() if el is not None and el.text else None
        title, link = txt("title"), txt("link")
        if not title or not link:
            continue
        src_el = item.find("source")
        out.append(NewsRecord(
            source_id=source_id, title=title[:600], url=link,
            summary=(txt("description") or "")[:2000] or None,
            external_id=txt("guid") or link, language=language,
            author=(src_el.text.strip() if src_el is not None and src_el.text else txt("author")),
            published_at=_parse_dt(txt("pubDate")),
            raw={"source_name": src_el.text.strip() if src_el is not None and src_el.text else None}))
    # Atom fallback
    if not out:
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for e in root.findall("a:entry", ns):
            t = e.findtext("a:title", default="", namespaces=ns).strip()
            link_el = e.find("a:link", ns)
            link = link_el.get("href") if link_el is not None else None
            if not t or not link:
                continue
            out.append(NewsRecord(source_id=source_id, title=t[:600], url=link,
                                  summary=(e.findtext("a:summary", default="", namespaces=ns) or "")[:2000] or None,
                                  external_id=e.findtext("a:id", default=link, namespaces=ns),
                                  language=language,
                                  published_at=_parse_dt(e.findtext("a:updated", default="", namespaces=ns))))
    return out

class GoogleNewsRssProvider:
    name = "google_news_rss"
    def fetch(self, query: str, maxrecords: int = 50) -> list[NewsRecord]:
        q = urllib.parse.urlencode({"q": query, "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"})
        body = _get(f"https://news.google.com/rss/search?{q}")
        return parse_rss(body, "google_news_rss")[:maxrecords]

class RssHubProvider:
    name = "rsshub"
    def fetch_route(self, route: str, maxrecords: int = 50) -> list[NewsRecord]:
        if not route.startswith("/") or ".." in route:
            raise ProviderUnavailable("invalid rsshub route")
        body = _get(settings.rsshub_base_url.rstrip("/") + route)
        return parse_rss(body, "rsshub")[:maxrecords]

class FinnhubNewsProvider:
    name = "finnhub"
    def fetch(self, category: str = "general") -> list[NewsRecord]:
        if not settings.finnhub_api_key:
            raise UnsupportedCapability("finnhub: KEY_REQUIRED (FINNHUB_API_KEY unset)")
        if not settings.finnhub_enabled:
            raise UnsupportedCapability("finnhub: FINNHUB_ENABLED=false")
        q = urllib.parse.urlencode({"category": category, "token": settings.finnhub_api_key})
        body = _get(f"https://finnhub.io/api/v1/news?{q}")
        data = json.loads(body.decode("utf-8", "replace"))
        out = []
        for a in data if isinstance(data, list) else []:
            if not a.get("headline") or not a.get("url"):
                continue
            ts = a.get("datetime")
            out.append(NewsRecord(source_id="finnhub", title=str(a["headline"])[:600],
                                  url=str(a["url"]), summary=(a.get("summary") or "")[:2000] or None,
                                  external_id=str(a.get("id") or a["url"]), language="en",
                                  author=a.get("source"),
                                  published_at=datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None,
                                  raw={"related": a.get("related"), "category": a.get("category")}))
        return out
