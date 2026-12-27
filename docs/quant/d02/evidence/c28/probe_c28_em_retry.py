"""C28 eastmoney ETF re-probe after push2 rate-limit cooldown.

First probe (probe_c28.py, 2026-12-27T10:53:09Z) hit
Push2RateLimitError on the first eastmoney call; remaining
subjects were skipped, no retry, no alternate-egress bypass.
Upstream guidance: first limit recovers in ~5 minutes, repeated
triggers extend to 40+ minutes, do not repeat calls while
limited. This single re-probe runs only after a >40 minute
cooldown with no eastmoney push2 calls in between: one call
per subject in priority order, interval >=4s, first failure
stops the source, no further retry. PC egress one-off
container, no DB, available_at = observation FIRST_OBSERVED.
Raw rows stay on the PC / scratch; committed evidence stores
counts/hashes/classification only.
"""
import hashlib, json, re, signal, time
from datetime import datetime, timezone

OUT = "/probe/c28-em-retry-raw.json"
result = {"stage": "C28-EM-RETRY", "egress": "PC",
          "protocol": "single re-probe after >40min cooldown, "
                      "interval>=4s, failure stops source, "
                      "no further retry, no bypass; "
                      "available_at=observation FIRST_OBSERVED",
          "calls": [], "samples": {}}
last_call = [0.0]
RATE = re.compile(r"429|rate.?limit|too many|限流|频繁|forbidden|403|412", re.I)

class CallTimeout(Exception):
    pass

signal.signal(signal.SIGALRM, lambda s, f: (_ for _ in ()).throw(CallTimeout("call timeout 75s")))

def wait():
    gap = time.time() - last_call[0]
    if last_call[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last_call[0] = time.time()

def record(name, fn):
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
            entry["rate_limit_stop_all"] = True
        print(name, "BLOCKED", entry["error"], flush=True)
        result["calls"].append(entry)
        return None

def main():
    import akshare as ak
    result["akshare_version"] = ak.__version__
    result["started_at"] = datetime.now(timezone.utc).isoformat()
    em_ok = True
    for code in ("510500", "511010", "513100"):
        if not em_ok:
            result["calls"].append({"name": f"em_etf_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"em_etf_{code}", lambda code=code: ak.fund_etf_hist_em(
                symbol=code, period="daily", start_date="20260901",
                end_date="20261226", adjust="")) is None:
            em_ok = False
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
