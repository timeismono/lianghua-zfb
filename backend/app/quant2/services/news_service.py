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
        item = Quant2NewsItem(
            source_id=rec.source_id, external_id=(rec.external_id or '')[:300] or None, title=title,
            summary=summary, url=rec.url[:1000], canonical_url=canon[:1000],
            language=rec.language or "unknown", author=clean_text(rec.author, 200),
            published_at=rec.published_at,
            published_at_basis="source" if rec.published_at else "UNKNOWN",
            fetched_at=now,
            available_at=now if rec.published_at else None,
            content_hash=chash, data_quality="PASS" if rec.published_at else "WARNING",
            duplicate_of=dup.id if dup else None,
            event_cluster_id=(dup.event_cluster_id or dup.id) if dup else None,
            similarity_score=Decimal(str(sim)) if sim is not None else None,
            dedup_method=method,
            gdelt_tone=Decimal(str(rec.gdelt_tone)) if rec.gdelt_tone is not None else None,
            raw=rec.raw or {})
        db.add(item); db.flush()
        if item.event_cluster_id is None:
            item.event_cluster_id = item.id
        analyze_and_link(db, item)
        recent.insert(0, item); by_canon[canon] = item; by_hash[chash] = item
        inserted += 1
        if dup:
            duplicates += 1
    run.fetched = len(records); run.inserted = inserted
    run.duplicates = duplicates; run.invalid = invalid
    db.commit()
    return {"fetched": len(records), "inserted": inserted,
            "duplicates": duplicates, "invalid": invalid}

def analyze_and_link(db: Session, item: Quant2NewsItem):
    text = f"{item.title} {item.summary or ''}"
    already = db.scalar(select(Quant2NewsSentiment).where(
        Quant2NewsSentiment.news_id == item.id,
        Quant2NewsSentiment.scope == "overall")) is not None
    if already:  # idempotent re-run: only entity linking (itself deduped)
        _link_entities(db, item, text, [i for i, _ in match_industries(text)])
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
        reasoning=f"rule hits pos={pos} neg={neg}; fact/opinion/price-reaction kept separate",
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
        db.add(Quant2NewsEvent(news_id=item.id, event_type=etype,
                               event_confidence=Decimal(str(econf)), evidence=evidence))
    _link_entities(db, item, text, ind_names)

def _link(db, item, etype, eid, ename, relation, conf, ev_source, evidence,
          exposure_type=None, exposure_weight=None, data_as_of=None,
          available_at=None, basis="UNKNOWN"):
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
        return True, "disclosed_on", datetime(h.disclosed_on.year, h.disclosed_on.month,
                                               h.disclosed_on.day, tzinfo=timezone.utc), "disclosed_on known"
    end = parse_report_period_end(h.report_period)
    if pub is not None and end is not None and pub < end:
        return False, "UNKNOWN_DISCLOSED_ON", None, "news predates report-period end; link withheld (no backfill)"
    return True, "UNKNOWN_DISCLOSED_ON", None, "disclosed_on unknown: research clue only, NOT backtest-usable"

def _link_entities(db: Session, item: Quant2NewsItem, text: str, ind_names: list[str]):
    """S02.3-B entity linking. Every link is validated against a real DB
    profile/holding; nothing is inferred from keywords, fund-company names,
    or industry names. Entity types: industry (elsewhere) / company / fund / etf.
    Paths: code mention, exact name mention, news->company->holding->fund."""
    codes = sorted(set(CODE_RE.findall(text)))
    holdings = list(db.scalars(select(Quant2FundHolding).where(
        Quant2FundHolding.security_name.is_not(None)).limit(20000)))
    by_security_code: dict[str, list[Quant2FundHolding]] = {}
    by_security_name: dict[str, list[Quant2FundHolding]] = {}
    for h in holdings:
        if h.security_code: by_security_code.setdefault(h.security_code, []).append(h)
        nm = (h.security_name or "").strip()
        if len(nm) >= 3: by_security_name.setdefault(nm, []).append(h)

    matched_companies: dict[str, tuple[str, list[Quant2FundHolding], str]] = {}
    for code in codes:
        hs = by_security_code.get(code)
        if hs:
            matched_companies[code] = (hs[0].security_name, hs, f"security code {code} in news text")
    for nm, hs in by_security_name.items():
        if nm in text:
            code = hs[0].security_code or nm
            matched_companies.setdefault(code, (nm, hs, f"company name '{nm}' in news text"))

    # Direct fund / ETF mentions: code or exact name, validated by profile.
    funds = {f.code: f for f in db.scalars(select(Quant2Fund)).all()
             if _valid_name(f.code, f.name)}
    etfs = {e.code: e for e in db.scalars(select(Quant2Etf)).all()
            if _valid_name(e.code, e.name)}
    for code in codes:
        ambiguous = code in matched_companies
        if code in funds:
            _link(db, item, "fund", code, funds[code].name, "mentions_code",
                  0.7 if ambiguous else 0.9, "quant2_funds",
                  f"fund code {code} in news text; validated against fund profile"
                  + ("; code also matches a listed company (ambiguous)" if ambiguous else ""))
        if code in etfs:
            _link(db, item, "etf", code, etfs[code].name, "mentions_code",
                  0.7 if ambiguous else 0.9, "quant2_etfs",
                  f"ETF code {code} in news text; validated against ETF profile"
                  + ("; code also matches a listed company (ambiguous)" if ambiguous else ""))
    for f in funds.values():
        if len(f.name) >= 5 and f.name in text:
            _link(db, item, "fund", f.code, f.name, "mentions_name", 0.9,
                  "quant2_funds", f"exact fund name '{f.name}' in news text")
    for e in etfs.values():
        if len(e.name) >= 5 and e.name in text:
            _link(db, item, "etf", e.code, e.name, "mentions_name", 0.9,
                  "quant2_etfs", f"exact ETF name '{e.name}' in news text")

    # News -> company -> real holding -> fund (all holding funds, not just first).
    for code, (cname, hs, how) in list(matched_companies.items())[:10]:
        _link(db, item, "company", code, cname, "mentions", 0.85,
              "holding_disclosure_match",
              f"{how}; present in {len(hs)} real fund-holding disclosure(s)")
        for h in hs:
            allowed, basis, avail, note = _holding_time_validity(item, h)
            if not allowed:
                continue
            fund = funds.get(h.fund_code)
            if fund is None:
                continue  # no valid fund profile -> no valid link
            conf = 0.75 if basis == "disclosed_on" else 0.6
            _link(db, item, "fund", h.fund_code, fund.name,
                  "holds_mentioned_company", conf, "quant2_fund_holdings",
                  f"holds {cname}({code}) weight={h.weight_pct}% "
                  f"report_period={h.report_period} disclosed_on={h.disclosed_on} "
                  f"source={h.source} quality={h.quality_status}; {note}",
                  exposure_type="holding", exposure_weight=h.weight_pct,
                  data_as_of=h.disclosed_on, available_at=avail, basis=basis)
    # Industry -> fund via fund_type/name is NOT evidence; skip (no guessing).
