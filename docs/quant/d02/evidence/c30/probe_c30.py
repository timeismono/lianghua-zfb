"""C30 index cross-source expansion probe (PC egress, one-off).

Known interfaces only (C17): akshare index_zh_daily_sina vs
index_hist_csindex / index_hist_cni. Expansion subjects are new
index families not sampled in C17 (000300/000905/399001):
CSI:000016 (SSE 50), CSI:000688 (STAR 50), SZSE:399006
(ChiNext). No eastmoney call (push2 rate-limited in C28 and the
21:10 NAV batch must not be disturbed). Interval >=4s, no retry,
429/rate-limit stops all. available_at = observation time
(FIRST_OBSERVED), never backfilled. Agreement caps at
PENDING_VERIFICATION: sina is licensed redistribution (C18
negative evidence), authorization UNVERIFIED, revision UNKNOWN,
volume/amount units undeclared -> UNRESOLVED, never compared.
Evidence keeps counts/hashes/classification only, never full
upstream series. No business-DB write; running api untouched.
"""
import hashlib, json, time
from datetime import datetime, timezone
from decimal import Decimal

import akshare as ak

SUBJECTS = [
    # subject, sina symbol, official kind, official symbol
    ("CSI:000016", "sh000016", "csindex", "000016"),
    ("CSI:000688", "sh000688", "csindex", "000688"),
    ("SZSE:399006", "sz399006", "cni", "399006"),
]
START, END = "20260901", "20261227"
OUT = "/probe/c30-index-probe-result.json"
result = {"stage": "C30", "egress": "PC",
          "akshare_version": ak.__version__,
          "protocol": "known C17 interfaces, interval>=4s, "
                      "no retry, 429 stops all, "
                      "available_at=FIRST_OBSERVED, "
                      "no eastmoney call",
          "calls": [], "subjects": {}}
last = [0.0]
stop_all = [False]

DATE_COLS = ("date", "日期")
FIELD_COLS = {"open": ("open", "开盘", "开盘价"),
              "high": ("high", "最高", "最高价"),
              "low": ("low", "最低", "最低价"),
              "close": ("close", "收盘", "收盘价")}
# run1 (retained as index-probe-result-run1.json): cni columns
# are 开盘价/最高价/最低价/收盘价, unmapped -> probe bug, not
# a source BLOCKED; mapping fixed and the round rerun once.


def throttle():
    gap = time.time() - last[0]
    if last[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last[0] = time.time()


def rows_of(df):
    cols = [str(c) for c in df.columns]
    date_col = next((c for c in DATE_COLS if c in cols), None)
    field_col = {f: next((c for c in names if c in cols), None)
                 for f, names in FIELD_COLS.items()}
    rows = {}
    if date_col is None or any(v is None for v in
                               field_col.values()):
        return cols, None
    for _, r in df.iterrows():
        d = str(r[date_col])[:10]
        rows[d] = {f: (None if r[field_col[f]] is None else
                       str(r[field_col[f]]))
                   for f in FIELD_COLS}
    return cols, rows


def call(name, fn):
    if stop_all[0]:
        result["calls"].append({"name": name,
                                "status": "SKIPPED_RATE_LIMIT_STOP"})
        return None
    throttle()
    entry = {"name": name,
             "observed_at": datetime.now(timezone.utc).isoformat()}
    try:
        df = fn()
    except Exception as e:
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if "429" in str(e) or "rate" in str(e).lower():
            stop_all[0] = True
        result["calls"].append(entry)
        print(name, "BLOCKED", entry["error"], flush=True)
        return None
    entry["status"] = "OK"
    entry["rows"] = int(len(df))
    csv = df.to_csv(index=False).encode("utf-8")
    entry["csv_sha256"] = hashlib.sha256(csv).hexdigest()
    cols, rows = rows_of(df)
    entry["columns"] = cols
    if rows is None:
        entry["status"] = "BLOCKED"
        entry["error"] = "unmapped columns"
        result["calls"].append(entry)
        print(name, "BLOCKED unmapped columns", cols, flush=True)
        return None
    entry["date_min"] = min(rows) if rows else None
    entry["date_max"] = max(rows) if rows else None
    result["calls"].append(entry)
    print(name, "OK", entry["rows"], entry["date_min"],
          entry["date_max"], flush=True)
    return rows


def compare(left, right):
    common = sorted(set(left) & set(right))[-60:]
    union = sorted(set(left) | set(right))
    fields = {}
    for f in FIELD_COLS:
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
        max_diff = Decimal(0)
        conflict_dates = []
        for d in common:
            lv, rv = left[d][f], right[d][f]
            if lv is None or rv is None:
                counts["MISSING"] += 1
                continue
            diff = abs(Decimal(lv) - Decimal(rv))
            max_diff = max(max_diff, diff)
            if diff == 0:
                counts["EXACT"] += 1
            elif diff <= Decimal("0.01"):
                counts["WITHIN_TOLERANCE"] += 1
            else:
                counts["CONFLICT"] += 1
                conflict_dates.append(d)
        fields[f] = {"counts": counts,
                     "max_abs_diff": str(max_diff),
                     "conflict_dates": conflict_dates}
    conflict = any(fields[f]["counts"]["CONFLICT"]
                   for f in FIELD_COLS)
    missing = any(fields[f]["counts"]["MISSING"]
                  for f in FIELD_COLS)
    status = ("CONFLICTED" if conflict else
              "UNRESOLVED" if missing or len(common) < 60 else
              "PENDING_VERIFICATION")
    return {"common_dates": len(common),
            "window": [common[0], common[-1]] if common else [],
            "union_dates_in_window_range": len(
                [d for d in union if common and
                 common[0] <= d <= common[-1]]),
            "fields": fields,
            "volume_amount": "UNRESOLVED units undeclared",
            "result_status": status,
            "verified_count": 0, "formal_use_allowed": False}


for subject, sina_sym, kind, off_sym in SUBJECTS:
    left = call(f"sina {sina_sym}",
                lambda s=sina_sym: ak.index_zh_daily_sina(
                    symbol=s))
    if kind == "csindex":
        right = call(f"csindex {off_sym}",
                     lambda s=off_sym: ak.index_hist_csindex(
                         symbol=s, start_date=START,
                         end_date=END))
    else:
        right = call(f"cni {off_sym}",
                     lambda s=off_sym: ak.index_hist_cni(
                         symbol=s, start_date=START,
                         end_date=END))
    if left is None or right is None:
        result["subjects"][subject] = {
            "result_status": "MISSING_PAIR",
            "reason": "a source call was BLOCKED; pair not "
                      "compared, subject not dropped"}
    else:
        result["subjects"][subject] = compare(left, right)
    print(subject, result["subjects"][subject]["result_status"],
          flush=True)

with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(result, fh, ensure_ascii=False, indent=1)
print("WROTE", OUT, flush=True)
