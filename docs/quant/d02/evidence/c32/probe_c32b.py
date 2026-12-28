"""C32 fallback probe: fund holdings disclosure + fee sample.

Eastmoney push2 ETF retry (probe_c32.py) was rate-limited again
on the first call, so per protocol it stopped and this fallback
domain runs instead: fund top-holdings disclosure
(fund_portfolio_hold_em, fundf10 host, not push2) for
110011/012650/110005 year 2026, plus fee-rate sample
(fund_fee_em) for 110011 subscription/redemption indicators.
PC egress one-off container, no DB, AKShare personal-research
authorized. Interval >=5s, failure stops that source,
rate-limit-like failure stops all, no retry, no bypass.
available_at = observation time FIRST_OBSERVED, never backfilled
(disclosure/report dates are payload fields, not available_at).
Raw rows stay on PC scratch; committed evidence stores
counts/hashes/classification only.
"""
import hashlib, json, re, signal, time
from datetime import datetime, timezone

OUT = "/probe/c32b-raw.json"
result = {"stage": "C32-fallback", "egress": "PC",
          "protocol": "AKShare low-frequency interval>=5s, failure "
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
    hold_ok = True
    for code in ("110011", "012650", "110005"):
        if not hold_ok:
            result["calls"].append({"name": f"em_hold_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"em_hold_{code}", lambda code=code:
                  ak.fund_portfolio_hold_em(symbol=code, date="2026")) is None:
            hold_ok = False
    fee_ok = True
    for ind, tag in (("申购费率", "sub"), ("赎回费率", "red")):
        if not fee_ok:
            result["calls"].append({"name": f"em_fee_110011_{tag}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"em_fee_110011_{tag}", lambda ind=ind:
                  ak.fund_fee_em(symbol="110011", indicator=ind)) is None:
            fee_ok = False
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
