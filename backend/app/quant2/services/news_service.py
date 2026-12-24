"""S02.3 news intelligence: normalize -> dedup -> sentiment(rule baseline)
-> event classify -> entity/industry/fund linking with evidence.

Research layer only: sentiment/events never feed formal scoring or signals.
News text is untrusted: HTML stripped, length capped, never executed.
"""
from __future__ import annotations
import hashlib, html, re, urllib.parse
from datetime import date, datetime, timezone
from decimal import Decimal
from difflib import SequenceMatcher
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import (Quant2Etf, Quant2Fund, Quant2FundHolding, Quant2NewsEntityLink,
                        Quant2NewsEvent, Quant2NewsFetchRun, Quant2NewsItem,
                        Quant2NewsSentiment, Quant2NewsSource)
from ..providers.news_providers import NewsRecord
from ..security_identity import (extract_code_mentions, identity_from_stored,
                                 normalize_security)
from . import time_engine
from .observation_service import observe_collected

MODEL_NAME, MODEL_VERSION = "rule_baseline", "rule-v1"

# Industry taxonomy (single system; aliases for evidence-based matching).
INDUSTRIES: dict[str, list[str]] = {
    "半导体": ["半导体", "芯片", "晶圆", "光刻", "semiconductor", "chip"],
    "人工智能": ["人工智能", "大模型", "AI算力", "算力", "artificial intelligence"],
    "新能源": ["新能源", "锂电池", "动力电池", "锂矿", "充电桩"],
    "光伏": ["光伏", "太阳能", "硅片", "photovoltaic", "solar"],
    "储能": ["储能", "energy storage"],
    "电力设备": ["电力设备", "特高压", "电网", "变压器"],
    "有色金属": ["有色金属", "铜价", "铝价", "稀土"],
    "黄金": ["黄金", "金价", "gold"],
    "石油": ["石油", "原油", "油价", "oil", "crude"],
    "化工": ["化工", "化肥", "石化"],
    "医药": ["医药", "创新药", "疫苗", "医疗器械", "pharma", "biotech"],
    "消费": ["消费", "白酒", "零售", "餐饮"],
    "军工": ["军工", "国防", "导弹", "航空发动机"],
    "银行": ["银行", "息差", "存款", "贷款"],
    "券商": ["券商", "证券公司", "投行"],
    "房地产": ["房地产", "楼市", "房价", "地产"],
    "汽车": ["汽车", "新能源车", "整车", "电动车", "燃油车"],
}

POS_WORDS = ["利好", "增长", "突破", "创新高", "超预期", "获批", "中标", "扩产", "回购",
             "分红", "盈利", "上调", "合作", "订单", "surge", "growth", "beat", "rally",
             "record", "approve", "profit", "upgrade"]
NEG_WORDS = ["利空", "下滑", "亏损", "处罚", "暴跌", "下调", "风险", "减持", "停产",
             "调查", "违约", "裁员", "禁令", "制裁", "plunge", "loss", "cut", "ban",
             "sanction", "probe", "downgrade", "decline"]
EVENT_RULES: dict[str, list[str]] = {
    "policy_change": ["政策", "国务院", "发改委", "补贴", "规划"],
    "industry_positive": ["行业利好", "景气", "需求增长"],
    "industry_negative": ["行业利空", "产能过剩", "价格战"],
    "earnings": ["业绩", "净利润", "营收", "财报", "earnings"],
    "major_contract": ["中标", "合同", "订单"],
    "product_launch": ["发布", "上市", "新品", "launch"],
    "tech_breakthrough": ["突破", "首发", "量产"],
    "supply_chain": ["产业链", "供应链", "上游", "下游"],
    "commodity_price": ["涨价", "降价", "原材料", "锂价", "铜价", "油价"],
    "trade": ["关税", "贸易", "出口管制", "tariff"],
    "macro": ["GDP", "CPI", "PMI", "宏观", "通胀"],
    "interest_rate": ["降息", "加息", "利率", "LPR"],
    "central_bank": ["央行", "降准", "逆回购", "美联储", "Federal Reserve"],
    "major_risk": ["暴雷", "违约", "退市", "破产"],
    "regulation_penalty": ["处罚", "监管", "立案", "罚款"],
    "mna": ["并购", "收购", "重组", "merger", "acquisition"],
    "capacity": ["扩产", "产能", "投产"],
    "geopolitics": ["地缘", "战争", "冲突", "制裁"],
    "natural_disaster": ["地震", "洪水", "台风", "灾害"],
    "breaking": ["突发", "紧急", "breaking"],
    # S02.3-E03 additions (reuse rule baseline; no second classifier)
    "company_announcement": ["公告", "披露", "announcement"],
    "earnings_change": ["业绩预增", "业绩预减", "扭亏", "预盈", "预亏",
                        "净利润增长", "净利润下降"],
}
# Opposite-impact pairs for multi-entity sentiment (evidence: keyword co-occur)
OPPOSITE = [("新能源", "汽车")]

def clean_text(s: str | None, cap: int = 2000) -> str | None:
    if not s:
        return None
    s = re.sub(r"<[^>]+>", " ", html.unescape(str(s)))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:cap] or None

def canonicalize_url(url: str) -> str:
    p = urllib.parse.urlparse(url.strip())
    qs = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
          if not k.lower().startswith(("utm_", "spm", "from", "ref"))]
    return urllib.parse.urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/",
                                    "", urllib.parse.urlencode(sorted(qs)), ""))

def content_basis(title: str, summary: str | None) -> str:
    """S02.3-C: Google News RSS (and GDELT) provide NO article body; the
    RSS description is an HTML anchor repeating title+source. Classify
    honestly so title-level analysis is never presented as full-text:
    - 'metadata_only': no summary, or summary merely repeats the title;
    - 'summary': summary carries text beyond the title (still not body).
    No provider currently fetches full text (license/SSRF review pending);
    see docs/quant/s02-3/ENTITY-LINKING-C-REPORT.md."""
    if not summary or not summary.strip():
        return "metadata_only"
    norm = lambda s: re.sub(r"\W+", "", s.lower())
    t, s = norm(title), norm(summary)
    if not s or s == t or t in s and len(s) <= len(t) * 1.6:
        return "metadata_only"
    if SequenceMatcher(None, t, s).ratio() >= 0.85:
        return "metadata_only"
    return "summary"

def content_hash(title: str, summary: str | None) -> str:
    norm = re.sub(r"\W+", "", (title + (summary or "")).lower())
    return hashlib.sha256(norm.encode()).hexdigest()

def sentiment_of(text: str) -> tuple[float, float, list[str], list[str]]:
    low = text.lower()
    pos = [w for w in POS_WORDS if w.lower() in low]
    neg = [w for w in NEG_WORDS if w.lower() in low]
    if not pos and not neg:
        return 0.0, 0.30, pos, neg
    score = (len(pos) - len(neg)) / (len(pos) + len(neg))
    conf = min(0.85, 0.45 + 0.1 * (len(pos) + len(neg)))
    return round(score, 4), round(conf, 4), pos, neg

def label_of(score: float) -> str:
    return ("strong_positive" if score >= 0.5 else "positive" if score > 0.1 else
            "strong_negative" if score <= -0.5 else "negative" if score < -0.1 else "neutral")

def classify_events(text: str) -> list[tuple[str, float, str]]:
    out = []
    for etype, kws in EVENT_RULES.items():
        hits = [k for k in kws if k.lower() in text.lower()]
        if hits:
            out.append((etype, round(min(0.9, 0.5 + 0.15 * len(hits)), 4), ",".join(hits)))
    return out

def event_direction_intensity(score: float, event_conf: float) -> tuple[str, float]:
    """E03 direction from the existing sentiment rule baseline (not a
    second classifier); intensity scales with |score| and evidence."""
    direction = ("positive" if score > 0.1 else
                 "negative" if score < -0.1 else "neutral")
    intensity = round(min(1.0, abs(score) * 0.7 + event_conf * 0.3), 4)
    return direction, intensity

def match_industries(text: str) -> list[tuple[str, str]]:
    low = text.lower()
    out, seen = [], set()
    for ind, aliases in INDUSTRIES.items():
        for alias in aliases:
            if alias.lower() in low and ind not in seen:
                out.append((ind, alias)); seen.add(ind); break
    return out[:8]

def ensure_source(db: Session, source_id: str, name: str, provider_id: str,
                  kind: str, url: str | None = None, priority: int = 50,
                  license_note: str | None = None) -> Quant2NewsSource:
    row = db.get(Quant2NewsSource, source_id)
    if row is None:
        row = Quant2NewsSource(source_id=source_id, name=name, provider_id=provider_id,
                               kind=kind, url=url, priority=priority, enabled=True,
                               status="ACTIVE", license_note=license_note)
        db.add(row); db.commit()
    return row

def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, re.sub(r"\W+", "", a.lower()),
                           re.sub(r"\W+", "", b.lower())).ratio()

def ingest(db: Session, records: list[NewsRecord], run: Quant2NewsFetchRun) -> dict:
    """Idempotent ingest with 4-level dedup; originals never deleted."""
    inserted = duplicates = invalid = 0
    observed_entries = []
    now = datetime.now(timezone.utc)
    recent = list(db.scalars(select(Quant2NewsItem).order_by(
        Quant2NewsItem.fetched_at.desc()).limit(500)))
    by_canon = {r.canonical_url: r for r in recent}
    by_hash = {r.content_hash: r for r in recent}
    for rec in records:
        title = clean_text(rec.title, 600)
        if not title or not rec.url:
            invalid += 1; continue
        canon = canonicalize_url(rec.url)
        summary = clean_text(rec.summary)
        chash = content_hash(title, summary)
        dup, method, sim = None, None, None
        if canon in by_canon:
            dup, method, sim = by_canon[canon], "canonical_url", 1.0
        elif chash in by_hash:
            dup, method, sim = by_hash[chash], "content_hash", 1.0
        else:
            for r in recent[:200]:
                s = _similar(title, r.title)
                if s >= 0.92:
                    dup, method, sim = r, "title_similarity", round(s, 4); break
                if summary and r.summary and _similar(summary, r.summary) >= 0.90:
                    dup, method, sim = r, "summary_similarity", round(_similar(summary, r.summary), 4); break
        existing = db.scalar(select(Quant2NewsItem).where(
            Quant2NewsItem.source_id == rec.source_id,
            Quant2NewsItem.canonical_url == canon))
        if existing is not None:
            duplicates += 1; continue
        # E02: available_at = first system observation (fetched_at),
        # realtime vs backfill distinguished; never claimed at
        # published_at, backfill never fabricates historical availability.
        avail = time_engine.classify_availability(rec.published_at, now)
        item = Quant2NewsItem(
            source_id=rec.source_id, external_id=(rec.external_id or '')[:300] or None, title=title,
            summary=summary, url=rec.url[:1000], canonical_url=canon[:1000],
            language=rec.language or "unknown", author=clean_text(rec.author, 200),
            published_at=rec.published_at,
            published_at_basis="source" if rec.published_at else "UNKNOWN",
            fetched_at=now,
            available_at=avail.available_at,
            available_at_basis=avail.basis,
            ingestion_mode=avail.ingestion_mode,
            content_hash=chash, data_quality="PASS" if rec.published_at else "WARNING",
            duplicate_of=dup.id if dup else None,
            event_cluster_id=(dup.event_cluster_id or dup.id) if dup else None,
            similarity_score=Decimal(str(sim)) if sim is not None else None,
            dedup_method=method,
            gdelt_tone=Decimal(str(rec.gdelt_tone)) if rec.gdelt_tone is not None else None,
            raw={**(rec.raw or {}),
                 "content_basis": content_basis(title, summary),
                 "has_full_text": False,
                 "published_fetched_lag_hours": avail.lag_hours,
                 "time_credibility": avail.credibility})
        db.add(item); db.flush()
        if item.event_cluster_id is None:
            item.event_cluster_id = item.id
        analyze_and_link(db, item)
        recent.insert(0, item); by_canon[canon] = item; by_hash[chash] = item
        inserted += 1
        # C04: register after the ingest commit below; claimed
        # published time is audit-only and never moves availability
        # earlier than first observation. Future/naive claims dropped.
        claimed = rec.published_at
        if claimed is not None and (claimed.tzinfo is None
                                    or claimed > now):
            claimed = None
        observed_entries.append({
            "domain": "news",
            "entity_key": f"{rec.source_id}:{chash[:40]}",
            "source": rec.source_id,
            "payload": {"source_id": rec.source_id, "title": title,
                        "summary": summary, "canonical_url": canon,
                        "published_at": rec.published_at,
                        "language": rec.language or "unknown"},
            "claimed_published_at": claimed})
        if dup:
            duplicates += 1
    run.fetched = len(records); run.inserted = inserted
    run.duplicates = duplicates; run.invalid = invalid
    db.commit()
    observe_collected(db, observed_entries)
    return {"fetched": len(records), "inserted": inserted,
            "duplicates": duplicates, "invalid": invalid}

def analyze_and_link(db: Session, item: Quant2NewsItem):
    text = f"{item.title} {item.summary or ''}"
    already = db.scalar(select(Quant2NewsSentiment).where(
        Quant2NewsSentiment.news_id == item.id,
        Quant2NewsSentiment.scope == "overall")) is not None
    if already:  # idempotent re-run: only entity linking (itself deduped)
        _link_entities(db, item, text, [i for i, _ in match_industries(text)])
        from .news_impact import compute_fund_impacts
        compute_fund_impacts(db, item)
        return
    score, conf, pos, neg = sentiment_of(text)
    industries = match_industries(text)
    events = classify_events(text)
    db.add(Quant2NewsSentiment(
        news_id=item.id, scope="overall", sentiment_score=Decimal(str(score)),
        sentiment_label=label_of(score), confidence=Decimal(str(conf)),
        impact_direction=("positive" if score > 0.1 else "negative" if score < -0.1 else "uncertain"),
        affected_industries=[i for i, _ in industries],
        event_type=events[0][0] if events else None,
        reasoning=(f"rule hits pos={pos} neg={neg}; fact/opinion/price-reaction kept separate; "
                   f"content_basis={content_basis(item.title, item.summary)} "
                   f"(title/summary only, no full text)"),
        model_name=MODEL_NAME, model_version=MODEL_VERSION))
    # per-industry sentiment (multi-entity: opposite pair flips sign, low conf)
    ind_names = [i for i, _ in industries]
    for ind, alias in industries:
        s, c = score, conf
        for a, b in OPPOSITE:
            if ind == b and a in ind_names and score > 0:
                s, c = -round(score * 0.5, 4), 0.35
        db.add(Quant2NewsSentiment(
            news_id=item.id, scope="industry", entity_id=ind,
            sentiment_score=Decimal(str(s)), sentiment_label=label_of(s),
            confidence=Decimal(str(c)),
            impact_direction=("positive" if s > 0.1 else "negative" if s < -0.1 else "uncertain"),
            affected_industries=[ind], reasoning=f"industry alias evidence: {alias}",
            model_name=MODEL_NAME, model_version=MODEL_VERSION))
        _link(db, item, "industry", ind, ind, "industry_keyword", 0.7,
              "taxonomy_alias", f"matched alias '{alias}' in title/summary")
    for etype, econf, evidence in events:
        direction, intensity = event_direction_intensity(score, econf)
        db.add(Quant2NewsEvent(news_id=item.id, event_type=etype,
                               event_confidence=Decimal(str(econf)), evidence=evidence,
                               direction=direction,
                               intensity=Decimal(str(intensity))))
    _link_entities(db, item, text, ind_names)
    # E04 research impact propagation (isolated from formal scoring)
    from .news_impact import compute_fund_impacts
    compute_fund_impacts(db, item)

def _link(db, item, etype, eid, ename, relation, conf, ev_source, evidence,
          exposure_type=None, exposure_weight=None, data_as_of=None,
          available_at=None, basis=None):
    # E02: mention/industry/company links are knowable when the news was
    # first observed. Holding-derived links pass explicit availability
    # (NULL + UNKNOWN_DISCLOSED_ON when disclosed_on is unknown) - that
    # explicit gating is never overridden here.
    if basis is None:
        avail = time_engine.classify_availability(item.published_at,
                                                  item.fetched_at)
        available_at = item.available_at or avail.available_at
        basis = (item.available_at_basis
                 if item.available_at and item.available_at_basis != "UNKNOWN"
                 else avail.basis)
    exists = db.scalar(select(Quant2NewsEntityLink).where(
        Quant2NewsEntityLink.news_id == item.id,
        Quant2NewsEntityLink.entity_type == etype,
        Quant2NewsEntityLink.entity_id == eid,
        Quant2NewsEntityLink.relation_type == relation))
    if exists:
        return exists
    row = Quant2NewsEntityLink(
        news_id=item.id, entity_type=etype, entity_id=eid, entity_name=ename,
        relation_type=relation, confidence=Decimal(str(conf)),
        evidence_source=ev_source, evidence=evidence,
        exposure_type=exposure_type,
        exposure_weight=Decimal(str(exposure_weight)) if exposure_weight is not None else None,
        data_as_of=data_as_of, available_at=available_at, available_at_basis=basis)
    db.add(row); db.flush()
    return row

CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")

def _valid_name(code: str, name: str | None) -> bool:
    return bool(name and name.strip() and name.strip() != code)

def parse_report_period_end(period: str | None) -> date | None:
    """Best-effort report-period END date for time-validity checks only.
    Never used as a disclosure date."""
    if not period: return None
    t = str(period).strip()
    m = re.search(r"(\d{4})\s*[-/年]?\s*(?:Q|第)?\s*([1-4])\s*(?:季度|季)?", t, re.I)
    if m and ("Q" in t.upper() or "季" in t):
        y, q = int(m.group(1)), int(m.group(2))
        return [date(y, 3, 31), date(y, 6, 30), date(y, 9, 30), date(y, 12, 31)][q - 1]
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", t)
    if m:
        try: return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError: return None
    m = re.fullmatch(r"(\d{4})", t)
    if m: return date(int(m.group(1)), 12, 31)
    return None

def _holding_time_validity(item: Quant2NewsItem, h: Quant2FundHolding):
    """Returns (allowed, basis, available_at, note). Historical validity:
    - known disclosed_on: news before disclosure -> NOT allowed (leakage);
      news at/after -> allowed, basis disclosed_on.
    - unknown disclosed_on: allowed only as a current research clue
      (basis UNKNOWN_DISCLOSED_ON, available_at None, never backtest-usable),
      and not even then if news predates the report-period end (backfill)."""
    pub = item.published_at.date() if item.published_at else None
    if h.disclosed_on is not None:
        if pub is not None and pub < h.disclosed_on:
            return False, "disclosed_on", None, "news predates disclosure; link withheld (no leakage)"
        news_avail = item.available_at or time_engine.classify_availability(
            item.published_at, item.fetched_at).available_at
        avail, basis = time_engine.holding_link_availability(
            news_avail, h.disclosed_on)
        return True, basis, avail, "disclosed_on known"
    end = parse_report_period_end(h.report_period)
    if pub is not None and end is not None and pub < end:
        return False, "UNKNOWN_DISCLOSED_ON", None, "news predates report-period end; link withheld (no backfill)"
    return True, "UNKNOWN_DISCLOSED_ON", None, "disclosed_on unknown: research clue only, NOT backtest-usable"

def holding_freshness(h: Quant2FundHolding, as_of: date | None) -> tuple[str, int | None]:
    """S02.3-C holding staleness vs a reference date (news published date,
    else fetched date). Quarterly holdings disclose with a lag, so:
    period-end age <=135d 'recent', 136-270d 'stale', >270d 'expired'
    (must not be presented as a current holding), unparseable 'unknown'.
    Freshness never fabricates disclosed_on; WARNING quality is unchanged."""
    end = parse_report_period_end(h.report_period)
    if end is None or as_of is None:
        return "unknown", None
    age = (as_of - end).days
    if age < 0:
        return "future_period", age
    if age <= 135:
        return "recent", age
    if age <= 270:
        return "stale", age
    return "expired", age


def _link_entities(db: Session, item: Quant2NewsItem, text: str, ind_names: list[str]):
    """Entity linking (S02.3-B/C, identity-standardized in S02.3-D).
    Every link is validated against a real DB profile/holding; nothing
    is inferred from keywords, fund-company names, or industry names
    (industry-only news yields industry links only). Company links carry
    security_id (MARKET:CODE, e.g. CN_SH:688041 / HK:00175) as entity_id.
    Stored market/security_id are authoritative: UNKNOWN-market holdings
    (legacy, possibly zfill-polluted) never get high-confidence code
    matches and are not reinterpreted. Same-name securities in different
    markets stay separate entities; a name-only match hitting several
    markets is downgraded as ambiguous. Historical names of the SAME
    security are aliases (603501 韦尔股份/豪威集团)."""
    basis = content_basis(item.title, item.summary)
    mentions = extract_code_mentions(text)
    codes = sorted({m.identity.code for m in mentions if len(m.identity.code) == 6})

    holdings = list(db.scalars(select(Quant2FundHolding).where(
        Quant2FundHolding.security_name.is_not(None)).limit(20000)))
    # Group by security_id; collect alias names per security.
    securities: dict[str, dict] = {}
    for h in holdings:
        ident = identity_from_stored(h.market, h.security_code, h.security_id)
        if ident is None:
            continue
        sec = securities.setdefault(ident.security_id, {
            "identity": ident, "holdings": [], "names": {}})
        sec["holdings"].append(h)
        nm = (h.security_name or "").strip()
        if nm:
            end = parse_report_period_end(h.report_period) or date.min
            if nm not in sec["names"] or end > sec["names"][nm]:
                sec["names"][nm] = end
    for sec in securities.values():
        # canonical display name = name from the latest report period
        sec["canonical_name"] = max(sec["names"].items(), key=lambda kv: kv[1])[0] \
            if sec["names"] else sec["identity"].code
        sec["aliases"] = sorted(sec["names"], key=lambda n: sec["names"][n])

    # security_id -> (sec, how, confidence). Code matches require a
    # confirmed market on both sides; UNKNOWN holdings match by name
    # only, at low confidence, until re-sync repairs their identity.
    matched: dict[str, tuple[dict, str, float]] = {}
    for m in mentions:
        sec = securities.get(m.identity.security_id)
        if sec is not None:
            matched[m.identity.security_id] = (
                sec, f"security code '{m.matched_text}' "
                     f"({m.identity.security_id}) in news text",
                0.9 if m.explicit_market else 0.85)
    # name -> securities, for same-name cross-market disambiguation
    name_hits: dict[str, list[str]] = {}
    for qid, sec in securities.items():
        for alias in sec["aliases"]:
            if len(alias) >= 3 and alias in text:
                name_hits.setdefault(alias, []).append(qid)
    for alias, qids in name_hits.items():
        if any(qid in matched for qid in qids):
            continue  # explicit code already disambiguated this name
        ambiguous = len(qids) > 1
        for qid in qids:
            if qid in matched:
                continue  # code evidence already stronger
            sec = securities[qid]
            how = f"company name '{alias}' in news text"
            if alias != sec["canonical_name"]:
                how += (f" (historical name of {qid}, current disclosure "
                        f"name '{sec['canonical_name']}')")
            if ambiguous:
                how += (f"; AMBIGUOUS same name across markets {sorted(qids)}"
                        " - not merged, confidence downgraded")
            if sec["identity"].market == "UNKNOWN":
                how += ("; holding market UNKNOWN (legacy identity pending "
                        "re-sync repair) - no code match, low confidence")
                conf = 0.5
            else:
                conf = 0.6 if ambiguous else 0.85
            matched[qid] = (sec, how, conf)

    # Direct fund / ETF mentions: code or exact name, validated by profile.
    funds = {f.code: f for f in db.scalars(select(Quant2Fund)).all()
             if _valid_name(f.code, f.name)}
    etfs = {e.code: e for e in db.scalars(select(Quant2Etf)).all()
            if _valid_name(e.code, e.name)}
    company_codes = {sec["identity"].code for sec, _, _ in matched.values()}
    for code in codes:
        ambiguous = code in company_codes
        if code in funds:
            _link(db, item, "fund", code, funds[code].name, "mentions_code",
                  0.7 if ambiguous else 0.9, "quant2_funds",
                  f"fund code {code} in news text; validated against fund profile"
                  + ("; code also matches a listed company (ambiguous)" if ambiguous else "")
                  + f"; content_basis={basis}")
        if code in etfs:
            _link(db, item, "etf", code, etfs[code].name, "mentions_code",
                  0.7 if ambiguous else 0.9, "quant2_etfs",
                  f"ETF code {code} in news text; validated against ETF profile"
                  + ("; code also matches a listed company (ambiguous)" if ambiguous else "")
                  + f"; content_basis={basis}")
    for f in funds.values():
        if len(f.name) >= 5 and f.name in text:
            _link(db, item, "fund", f.code, f.name, "mentions_name", 0.9,
                  "quant2_funds", f"exact fund name '{f.name}' in news text; content_basis={basis}")
    for e in etfs.values():
        if len(e.name) >= 5 and e.name in text:
            _link(db, item, "etf", e.code, e.name, "mentions_name", 0.9,
                  "quant2_etfs", f"exact ETF name '{e.name}' in news text; content_basis={basis}")

    # News -> company(security) -> real holding -> fund. Per fund, cite the
    # LATEST time-valid report period (not an arbitrary quarter's weight).
    as_of = (item.published_at or item.fetched_at)
    as_of = as_of.date() if as_of else None
    for qid, (sec, how, match_conf) in list(matched.items())[:10]:
        _link(db, item, "company", qid, sec["canonical_name"], "mentions",
              match_conf, "holding_disclosure_match",
              f"{how}; security_id={qid} market={sec['identity'].market} "
              f"exchange={sec['identity'].exchange} code={sec['identity'].code}; "
              f"aliases={sec['aliases']}; present in {len(sec['holdings'])} real "
              f"fund-holding disclosure(s); content_basis={basis}")
        by_fund: dict[str, list[Quant2FundHolding]] = {}
        for h in sec["holdings"]:
            by_fund.setdefault(h.fund_code, []).append(h)
        for fund_code, hs in by_fund.items():
            fund = funds.get(fund_code)
            if fund is None:
                continue  # no valid fund profile -> no valid link
            valid = []
            for h in hs:
                allowed, hbasis, avail, note = _holding_time_validity(item, h)
                if allowed:
                    valid.append((parse_report_period_end(h.report_period) or date.min,
                                  h, hbasis, avail, note))
            if not valid:
                continue
            _, h, hbasis, avail, note = max(valid, key=lambda v: v[0])
            fresh, age = holding_freshness(h, as_of)
            conf = 0.75 if hbasis == "disclosed_on" else 0.6
            conf = min(conf, match_conf)  # identity uncertainty propagates
            if fresh == "expired":
                conf = min(conf, 0.5)
            _link(db, item, "fund", fund_code, fund.name,
                  "holds_mentioned_company", conf, "quant2_fund_holdings",
                  f"holds {sec['canonical_name']}({qid}) weight={h.weight_pct}% "
                  f"report_period={h.report_period} disclosed_on={h.disclosed_on} "
                  f"source={h.source} quality={h.quality_status}; "
                  f"holding_freshness={fresh} period_end_age_days={age} "
                  f"(expired holdings are not current holdings); {note}; "
                  f"match_evidence: {how}; "
                  f"content_basis={basis}",
                  exposure_type="holding", exposure_weight=h.weight_pct,
                  data_as_of=h.disclosed_on, available_at=avail, basis=hbasis)
    # Industry -> fund via fund_type/name is NOT evidence; skip (no guessing).
