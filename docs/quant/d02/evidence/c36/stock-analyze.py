"""C34 analysis: production compare/summary over probe raw.

Runs in the PC one-off container against /probe/raw.json
(raw rows never leave the PC probe dir / are never committed)
and /probe/cross_source_service.py transferred from the
candidate tree. Emits counts/hashes/classification only to
/probe/result.json. Comparison: last 60 common dates per
pair, unadjusted, tolerance 0.01, non-zero diff never EXACT.
Baostock bj920819 returned 0 rows (board not covered): its
pairs are absent, subject + batch stay UNRESOLVED.
"""
import hashlib
import importlib.util
import json
import sys
import types
from decimal import Decimal, InvalidOperation


def _stub(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m


def _finite(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


for _pkg in ("app", "app.quant2", "app.quant2.services"):
    _m = types.ModuleType(_pkg)
    _m.__path__ = []
    sys.modules[_pkg] = _m
_stub("app.models", **{n: object for n in [
    "Quant2ConflictGovernanceVersion",
    "Quant2CorporateActionVersion", "Quant2CrossSourceEvidence",
    "Quant2FactorVerificationEvidence",
    "Quant2SourceLineageVersion", "Quant2StockAdjustFactor",
    "Quant2StockDailyVersion"]})
_stub("app.quant2.services.calendar_service",
      decode_source_record_id=lambda x: x,
      encode_source_record_id=lambda x: x)
_stub("app.quant2.services.corporate_action_service",
      SAMPLE_ALLOWLIST=(), SOURCE_INTERFACES={},
      _aggregate_events=None, collect_corporate_actions=None)
_stub("app.quant2.services.fund_foundation_service",
      _hash=lambda x: x)
_stub("app.quant2.services.stock_adjustment_service",
      VALID_QUALITY=(), _aware=lambda dt: dt, _finite=_finite,
      _next_version=None, collect_adjust_factors=None,
      collect_stock=None, parse_stock_identity=None)

_spec = importlib.util.spec_from_file_location(
    "cross_source_service", "/probe/cross_source_service.py")
xs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(xs)

SOURCES = ("akshare_sina", "akshare_tx", "baostock")
SUBJECTS = {"601318": "CN_SH:601318", "002594": "CN_SZ:002594", "300124": "CN_SZ:300124"}
KEY = {"akshare_sina": "sina_stock_{}",
       "akshare_tx": "tx_stock_{}",
       "baostock": "baostock_stock_{}"}


def rows(raw, source, code):
    out = []
    for r in raw["samples"].get(KEY[source].format(code), []):
        out.append({
            "trade_date": str(r["date"])[:10],
            "open": r.get("open"), "high": r.get("high"),
            "low": r.get("low"), "close": r.get("close"),
            "volume": r.get("volume"), "amount": r.get("amount"),
        })
    return out


def main():
    with open("/probe/raw.json", encoding="utf-8") as fh:
        raw = json.load(fh)
    result = {
        "stage": "PROBE-STOCK-NEW-20261228",
        "egress": "PC",
        "akshare_version": raw.get("akshare_version"),
        "started_at": raw.get("started_at"),
        "finished_at": raw.get("finished_at"),
        "protocol": raw.get("protocol"),
        "window": "2026-09-01..2026-12-25",
        "comparison": "last 60 common dates per pair, "
                      "unadjusted, tolerance 0.01",
        "calls": [{k: c.get(k) for k in (
            "name", "status", "rows", "columns", "csv_sha256",
            "observed_at", "error", "query_error_code",
            "login_error_code") if c.get(k) is not None}
            for c in raw["calls"]],
        "subjects": {},
    }
    summaries = {}
    for code, subject in SUBJECTS.items():
        per_source = {s: rows(raw, s, code) for s in SOURCES}
        pairs = []
        pair_detail = {}
        for i in range(3):
            for j in range(i + 1, 3):
                left, right = SOURCES[i], SOURCES[j]
                lrows, rrows = per_source[left], per_source[right]
                if not lrows or not rrows:
                    pair_detail[f"{left}+{right}"] = {
                        "status": "ABSENT_EMPTY_SOURCE",
                        "left_rows": len(lrows),
                        "right_rows": len(rrows)}
                    continue
                common = sorted(
                    {r["trade_date"] for r in lrows}
                    & {r["trade_date"] for r in rrows})
                keep = set(common[-60:])
                pair = xs.compare_stock_daily_sample(
                    [r for r in lrows
                     if r["trade_date"] in keep],
                    [r for r in rrows
                     if r["trade_date"] in keep],
                    left_source=left, right_source=right,
                    left_adjustment="NONE",
                    right_adjustment="NONE")
                pairs.append(pair)
                pair_detail[f"{left}+{right}"] = {
                    "status": pair["result_status"],
                    "common_dates": len(common),
                    "compared_dates": len(keep),
                    "first_compared": min(keep) if keep else None,
                    "last_compared": max(keep) if keep else None,
                    "fields": {
                        f: pair["fields"][f]["counts"]
                        for f in ("open", "high", "low", "close")},
                    "blockers": pair["blockers"],
                }
        summary = xs.summarize_stock_three_source_sample(
            subject, pairs, expected_sources=SOURCES)
        summaries[subject] = summary
        result["subjects"][subject] = {
            "source_rows": {s: len(per_source[s])
                            for s in SOURCES},
            "pairs": pair_detail,
            "summary": summary,
        }
    result["batch"] = xs.summarize_stock_multi_subject_sample(
        list(SUBJECTS.values()), summaries,
        expected_sources=SOURCES)
    result["verified_count"] = 0
    result["formal_use_allowed"] = False
    blob = json.dumps(result, ensure_ascii=False, indent=2,
                      sort_keys=True)
    with open("/probe/result.json", "w",
              encoding="utf-8") as fh:
        fh.write(blob + "\n")
    print("batch", result["batch"]["result_status"],
          result["batch"]["ohlc_cell_totals"])
    for subject, detail in result["subjects"].items():
        print(subject, detail["summary"]["result_status"],
              detail["summary"]["ohlc_cell_totals"],
              "missing_pairs",
              detail["summary"]["missing_pairs"])
    print("result_sha256",
          hashlib.sha256((blob + "\n").encode()).hexdigest())


if __name__ == "__main__":
    main()
