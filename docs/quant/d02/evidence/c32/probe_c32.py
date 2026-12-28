"""C32 ETF cross-source completion probe (C28 retry, next day).

PC egress, one-off container, no DB. AKShare personal-research
authorized scope. Eastmoney first this round: the C28 batch was
UNRESOLVED because push2 rate-limited the PC egress IP on the
first call (and again after a 41-minute cooldown). One low-
frequency retry the next day tests whether the limit reset.
Interval >=5s between upstream calls, failure stops that source
(rate-limit-like failure stops all), no retry, no anti-bot/
rate-limit bypass, no egress switching. available_at =
observation time (FIRST_OBSERVED), never backfilled. Raw rows
stay in the probe output file on the PC / scratch only;
committed evidence stores counts/hashes/classification, no full
upstream republication. Subjects 510500/511010/513100 (same as
C28), eastmoney adjust="" (NONE) vs sina basis UNKNOWN, window
2026-09-01..2026-12-27, comparison on last 60 common dates.
"""
import hashlib, json, re, signal, time
from datetime import datetime, timezone

OUT = "/probe/c32-raw.json"
result = {"stage": "C32", "egress": "PC",
          "protocol": "AKShare low-frequency interval>=5s, eastmoney "
                      "first (C28 rate-limit retry next day), failure "
                      "stops that source, rate-limit stops all, "
                      "no retry, no bypass; available_at="
                      "observation FIRST_OBSERVED",
          "calls": [], "samples": {}}
last_call = [0.0]
stopped_all = [False]
RATE = re.compile(r"429|rate.?limit|too many|限流|频繁|forbidden|403|412", re.I)

class CallTimeout(Exception):
    pass

signal.signal(signal.SIGALRM, lambda s, f: (_ for _ in ()).throw(CallTimeout("call timeout 75s")))

def wait():
    gap = time.time() - last_call[0]
    if last_call[0] and gap < 5.0:
        time.sleep(5.0 - gap)
    last_call[0] = time.time()

def record(name, fn):
    if stopped_all[0]:
        result["calls"].append({"name": name, "status": "SKIPPED_RATE_LIMIT_STOP"})
        print(name, "SKIPPED", flush=True)
        return None
    wait()
    entry = {"name": name, "observed_at": datetime.now(timezone.utc).isoformat()}
    signal.alarm(75)
    try:
        df = fn()
        signal.alarm(0)
        entry["status"] = "OK"
        entry["rows"] = int(len(df))
        entry["columns"] = [str(c) for c in df.columns]
        csv = df.to_csv(index=False).encode("utf-8")
        entry["csv_sha256"] = hashlib.sha256(csv).hexdigest()
        result["samples"][name] = [
            {str(k): (None if v != v else str(v)) for k, v in row.items()}
            for row in df.to_dict("records")]
        print(name, "OK rows=", entry["rows"], flush=True)
        result["calls"].append(entry)
        return df
    except Exception as e:
        signal.alarm(0)
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        if RATE.search(entry["error"]):
            stopped_all[0] = True
            entry["rate_limit_stop_all"] = True
        print(name, "BLOCKED", entry["error"], flush=True)
        result["calls"].append(entry)
        return None

def main():
    import akshare as ak
    result["akshare_version"] = ak.__version__
    result["started_at"] = datetime.now(timezone.utc).isoformat()
    subjects = [("510500", "sh510500"), ("511010", "sh511010"),
                ("513100", "sh513100")]
    em_ok = True
    for code, sym in subjects:
        if not em_ok:
            result["calls"].append({"name": f"em_etf_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"em_etf_{code}", lambda code=code: ak.fund_etf_hist_em(
                symbol=code, period="daily", start_date="20260901",
                end_date="20261227", adjust="")) is None:
            em_ok = False
    sina_ok = True
    for code, sym in subjects:
        if not sina_ok:
            result["calls"].append({"name": f"sina_etf_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"sina_etf_{code}", lambda sym=sym: ak.fund_etf_hist_sina(
                symbol=sym)) is None:
            sina_ok = False
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
