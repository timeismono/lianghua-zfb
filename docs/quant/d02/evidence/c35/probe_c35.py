"""C35 dividend dual-view low-frequency probe + reconciliation.

PC egress, one-off container, no DB. AKShare personal-research
authorized scope. Interval >=4s, no retry, rate-limit stops all,
no bypass. available_at = observation time (FIRST_OBSERVED),
never backfilled. Committed evidence stores counts/hashes/
classification only; raw rows stay on the PC.
Subjects 000001/300750/600519, cninfo secondary view vs sina
view, key ex_date, per-10-shares cash/bonus/capitalization +
record_date. Blank (cninfo NaN) is MISSING, never inferred zero.
Primary window ex_date >= 2015-01-01; all-history also counted.
"""
import hashlib, json, math, re, time
from datetime import datetime, timezone
from decimal import Decimal

OUT = "/probe/c35-result.json"
SUBJECTS = [("CN_SZ:000001", "000001"), ("CN_SZ:300750", "300750"),
            ("CN_SH:600519", "600519")]
RATE = re.compile(r"429|rate.?limit|too many|403|412", re.I)
result = {"stage": "C35", "egress": "PC",
          "protocol": "AKShare low-frequency interval>=4s, no "
                      "retry, rate-limit stops all, no bypass; "
                      "available_at FIRST_OBSERVED",
          "calls": [], "subjects": {}}
last = [0.0]
stopped = [False]


def wait():
    gap = time.time() - last[0]
    if last[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last[0] = time.time()


def num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else Decimal(str(v))


def dstr(v):
    s = str(v)[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None


def call(name, fn):
    if stopped[0]:
        result["calls"].append({"name": name,
                                "status": "SKIPPED_RATE_STOP"})
        return None
    wait()
    entry = {"name": name,
             "observed_at": datetime.now(timezone.utc).isoformat()}
    try:
        df = fn()
        entry["status"] = "OK"
        entry["rows"] = int(len(df))
        entry["columns"] = [str(c) for c in df.columns]
        entry["csv_sha256"] = hashlib.sha256(
            df.to_csv(index=False).encode("utf-8")).hexdigest()
        result["calls"].append(entry)
        print(name, "OK", entry["rows"], flush=True)
        return df
    except Exception as e:
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if RATE.search(entry["error"]):
            stopped[0] = True
        result["calls"].append(entry)
        print(name, "BLOCKED", entry["error"], flush=True)
        return None


def _agg(out, ex, row):
    # Multiple events can share one ex_date (300750 special +
    # regular dividend): aggregate per ex_date, never silently
    # overwrite. Blank stays blank unless a sibling row carries
    # a value; record_date conflict inside a group is kept as
    # the first and counted by the caller via dup groups.
    if ex not in out:
        out[ex] = dict(row)
        return 0
    cur = out[ex]
    for f in ("cash_per_10", "bonus_per_10",
              "capitalization_per_10"):
        if cur[f] is None:
            cur[f] = row[f]
        elif row[f] is not None:
            cur[f] = cur[f] + row[f]
    return 1


def cninfo_rows(df):
    out, dups = {}, 0
    for _, r in df.iterrows():
        ex = dstr(r["除权日"])
        if not ex:
            continue
        dups += _agg(out, ex,
                     {"cash_per_10": num(r["派息比例"]),
                      "bonus_per_10": num(r["送股比例"]),
                      "capitalization_per_10": num(r["转增比例"]),
                      "record_date": dstr(r["股权登记日"])})
    return out, dups


def sina_rows(df):
    out, non_impl, dups = {}, 0, 0
    for _, r in df.iterrows():
        if str(r["进度"]) != "实施":
            non_impl += 1
            continue
        ex = dstr(r["除权除息日"])
        if not ex:
            continue
        dups += _agg(out, ex,
                     {"cash_per_10": num(r["派息"]),
                      "bonus_per_10": num(r["送股"]),
                      "capitalization_per_10": num(r["转增"]),
                      "record_date": dstr(r["股权登记日"])})
    return out, non_impl, dups


TOL = {"cash_per_10": Decimal("0.001"),
       "bonus_per_10": Decimal("0.0001"),
       "capitalization_per_10": Decimal("0.0001")}


def reconcile(left, right, since):
    dates = sorted(d for d in set(left) | set(right)
                   if d >= since)
    fields = {}
    for f in list(TOL) + ["record_date"]:
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
        conflicts = []
        for d in dates:
            lv = left[d].get(f) if d in left else None
            rv = right[d].get(f) if d in right else None
            if lv is None or rv is None:
                counts["MISSING"] += 1
            elif f == "record_date":
                k = "EXACT" if lv == rv else "CONFLICT"
                counts[k] += 1
                if k == "CONFLICT":
                    conflicts.append(d)
            else:
                diff = abs(lv - rv)
                if diff == 0:
                    counts["EXACT"] += 1
                elif diff <= TOL[f]:
                    counts["WITHIN_TOLERANCE"] += 1
                else:
                    counts["CONFLICT"] += 1
                    conflicts.append(
                        {"ex_date": d, "left": str(lv),
                         "right": str(rv)})
        fields[f] = {"counts": counts, "conflicts": conflicts}
    if any(fields[f]["counts"]["CONFLICT"] for f in fields):
        status = "CONFLICTED"
    elif not dates or any(fields[f]["counts"]["MISSING"]
                          for f in fields):
        status = "UNRESOLVED"
    else:
        status = "PENDING_VERIFICATION"
    return {"since": since, "events_union": len(dates),
            "common": sum(1 for d in dates
                          if d in left and d in right),
            "missing_left": [d for d in dates if d not in left],
            "missing_right": [d for d in dates if d not in right],
            "fields": fields, "result_status": status,
            "verified_count": 0, "formal_use_allowed": False}


def main():
    import akshare as ak
    result["akshare_version"] = ak.__version__
    result["started_at"] = datetime.now(timezone.utc).isoformat()
    for subject, code in SUBJECTS:
        cdf = call(f"cninfo_{code}",
                   lambda c=code: ak.stock_dividend_cninfo(
                       symbol=c))
        sdf = call(f"sina_{code}",
                   lambda c=code: ak.stock_history_dividend_detail(
                       symbol=c, indicator="分红"))
        if cdf is None or sdf is None:
            result["subjects"][subject] = {
                "result_status": "UNRESOLVED",
                "reason": "a view BLOCKED"}
            continue
        left, cn_dups = cninfo_rows(cdf)
        right, non_impl, sina_dups = sina_rows(sdf)
        result["subjects"][subject] = {
            "cninfo_events": len(left), "sina_events": len(right),
            "sina_non_implemented_rows": non_impl,
            "cninfo_same_ex_date_extra_rows": cn_dups,
            "sina_same_ex_date_extra_rows": sina_dups,
            "window_2015": reconcile(left, right, "2015-01-01"),
            "all_history": reconcile(left, right, "1900-01-01")}
    statuses = [s["window_2015"]["result_status"]
                if "window_2015" in s else s["result_status"]
                for s in result["subjects"].values()]
    result["batch_window_2015_status"] = (
        "CONFLICTED" if "CONFLICTED" in statuses else
        "UNRESOLVED" if "UNRESOLVED" in statuses else
        "PENDING_VERIFICATION")
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
