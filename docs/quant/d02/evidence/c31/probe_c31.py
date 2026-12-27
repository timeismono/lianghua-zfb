"""C31 commodity cross-source expansion probe (PC egress, one-off).

Known interfaces only (C20/C21): akshare futures_main_sina vs
futures_daily_{shfe,czce,ine,gfex}. Expansion subjects are new
varieties not sampled in C20/C21 (AU/RB/CU/SR/SC/SI):
SHFE:AG (silver), CZCE:MA (methanol), INE:NR (TSR20 rubber),
GFEX:LC (lithium carbonate); DCE stays BLOCKED (anti-bot 412,
never bypassed, not called). No eastmoney call (push2
rate-limited in C28 and the 21:10 NAV batch must not be
disturbed). Official dailies are per-date files: 3 trading
dates (20261223/24/25) x 4 exchanges + 4 sina main-continuous
calls, interval >=4s, no retry, 429/rate-limit stops all.
available_at = observation time (FIRST_OBSERVED), never
backfilled. Agreement caps at PENDING_VERIFICATION: sina is
republication, authorization UNVERIFIED, independence UNKNOWN,
rollover rule undisclosed, volume/amount/open-interest units
undeclared -> UNRESOLVED, never compared as verified units
(exact-count observation only). Evidence keeps
counts/hashes/classification only, never full upstream series.
No business-DB write; running api untouched.
"""
import hashlib, json, re, time
from datetime import datetime, timezone
from decimal import Decimal

import akshare as ak

SUBJECTS = [
    # subject, sina symbol, official fn name, variety, tick tol
    ("SHFE:AG", "AG0", "futures_daily_shfe", "AG", "1"),
    ("CZCE:MA", "MA0", "futures_daily_czce", "MA", "1"),
    ("INE:NR", "NR0", "futures_daily_ine", "NR", "5"),
    ("GFEX:LC", "LC0", "futures_daily_gfex", "LC", "50"),
]
DATES = ["20261223", "20261224", "20261225"]
OUT = "/probe/c31-commodity-probe-result.json"
result = {"stage": "C31", "egress": "PC",
          "akshare_version": ak.__version__,
          "protocol": "known C20/C21 interfaces, interval>=4s, "
                      "no retry, 429 stops all, "
                      "available_at=FIRST_OBSERVED, "
                      "no eastmoney call, DCE not called",
          "calls": [], "subjects": {}}
last = [0.0]
stop_all = [False]

SINA_COLS = {"date": "日期", "open": "开盘价", "high": "最高价",
             "low": "最低价", "close": "收盘价",
             "volume": "成交量", "open_interest": "持仓量",
             "settle": "动态结算价"}
OFF_FIELDS = ("open", "high", "low", "close", "volume",
              "open_interest", "settle")


def throttle():
    gap = time.time() - last[0]
    if last[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last[0] = time.time()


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
    entry["columns"] = [str(c) for c in df.columns]
    csv = df.to_csv(index=False).encode("utf-8")
    entry["csv_sha256"] = hashlib.sha256(csv).hexdigest()
    result["calls"].append(entry)
    print(name, "OK", entry["rows"], flush=True)
    return df


def sina_rows(df):
    rows = {}
    for _, r in df.iterrows():
        d = str(r[SINA_COLS["date"]])[:10]
        rows[d] = {f: (None if r[SINA_COLS[f]] is None
                       else str(r[SINA_COLS[f]]))
                   for f in OFF_FIELDS}
    return rows


def official_max_oi(df, variety):
    """Max-open-interest contract row for variety, or None."""
    pat = re.compile(rf"^{variety}\d+$", re.IGNORECASE)
    best = None
    for _, r in df.iterrows():
        sym = str(r["symbol"]).strip()
        if not pat.match(sym):
            continue
        try:
            oi = Decimal(str(r["open_interest"]))
        except Exception:
            continue
        if best is None or oi > best[0]:
            best = (oi, sym, {f: (None if r[f] is None
                                  else str(r[f]))
                              for f in OFF_FIELDS})
    if best is None:
        return None
    return {"contract": best[1], "row": best[2]}


# Official per-date files first (shared across subjects of an
# exchange; here one subject per exchange).
official = {}
for subject, sina_sym, fn_name, variety, tol in SUBJECTS:
    fn = getattr(ak, fn_name)
    official[subject] = {}
    for d in DATES:
        df = call(f"{fn_name} {d}",
                  lambda f=fn, dd=d: f(date=dd))
        if df is None or len(df) == 0:
            if df is not None and len(df) == 0:
                result["calls"][-1]["status"] = "BLOCKED_EMPTY"
            official[subject][d] = None
        else:
            official[subject][d] = official_max_oi(df, variety)

for subject, sina_sym, fn_name, variety, tol_s in SUBJECTS:
    df = call(f"sina {sina_sym}",
              lambda s=sina_sym: ak.futures_main_sina(
                  symbol=s, start_date="20260901",
                  end_date="20261225"))
    if df is None or len(df) == 0:
        result["subjects"][subject] = {
            "result_status": "MISSING_PAIR",
            "reason": "sina call BLOCKED/empty; pair not "
                      "compared, subject not dropped"}
        print(subject, "MISSING_PAIR", flush=True)
        continue
    sina = sina_rows(df)
    tol = Decimal(tol_s)
    fields = {}
    contracts = {}
    compared_dates = []
    for f in ("open", "high", "low", "close"):
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
        max_diff = Decimal(0)
        conflict_dates = []
        for d in DATES:
            iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            off = official[subject].get(d)
            lv = sina.get(iso, {}).get(f)
            rv = off["row"].get(f) if off else None
            if lv is None or rv is None:
                counts["MISSING"] += 1
                continue
            diff = abs(Decimal(lv) - Decimal(rv))
            max_diff = max(max_diff, diff)
            if diff == 0:
                counts["EXACT"] += 1
            elif diff <= tol:
                counts["WITHIN_TOLERANCE"] += 1
            else:
                counts["CONFLICT"] += 1
                conflict_dates.append(iso)
        fields[f] = {"counts": counts,
                     "max_abs_diff": str(max_diff),
                     "conflict_dates": conflict_dates}
    # settle / volume / open_interest: exact-count observation
    # only, units UNRESOLVED (never a verified comparison).
    obs = {}
    for f in ("settle", "volume", "open_interest"):
        exact = diff_n = missing = 0
        diffs = []
        for d in DATES:
            iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            off = official[subject].get(d)
            lv = sina.get(iso, {}).get(f)
            rv = off["row"].get(f) if off else None
            if lv is None or rv is None:
                missing += 1
            elif Decimal(lv) == Decimal(rv):
                exact += 1
            else:
                diff_n += 1
                diffs.append({"date": iso,
                              "official_minus_sina":
                                  str(Decimal(rv)
                                      - Decimal(lv))})
        obs[f] = {"exact": exact, "diff": diff_n,
                  "missing": missing, "diffs": diffs,
                  "units": "UNRESOLVED undeclared"}
    for d in DATES:
        iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        off = official[subject].get(d)
        contracts[iso] = off["contract"] if off else None
        if off and iso in sina:
            compared_dates.append(iso)
    conflict = any(fields[f]["counts"]["CONFLICT"]
                   for f in fields)
    missing = any(fields[f]["counts"]["MISSING"] for f in fields)
    status = ("CONFLICTED" if conflict else
              "UNRESOLVED" if missing
              or len(compared_dates) < len(DATES) else
              "PENDING_VERIFICATION")
    result["subjects"][subject] = {
        "sina_symbol": sina_sym,
        "official_fn": fn_name,
        "tick_tolerance": tol_s,
        "max_oi_contract_by_date": contracts,
        "compared_dates": compared_dates,
        "fields": fields,
        "settle_volume_oi_observation": obs,
        "result_status": status,
        "verified_count": 0, "formal_use_allowed": False}
    print(subject, status, contracts, flush=True)

with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(result, fh, ensure_ascii=False, indent=1)
print("WROTE", OUT, flush=True)
