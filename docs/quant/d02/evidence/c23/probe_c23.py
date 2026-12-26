"""C23 Shenwan L2/L3 + corporate-action dividend low-freq probe.

PC egress, one-off container, no DB. AKShare 1.20.81 owner-authorized
personal-research scope. Interval >=4s, failure stops that source,
no retry, no anti-bot/rate-limit bypass. available_at = observation
time (FIRST_OBSERVED), never backfilled. Shenwan L2/L3 is same-source
internal consistency only (never a second source); dividend views
are aggregator secondary views, never announcement originals.
Evidence stores counts/columns/hashes + small samples only.
"""
import hashlib, json, signal, time
from datetime import datetime, timezone

OUT = "/probe/c23-probe-result.json"
result = {"stage": "C23", "egress": "PC",
          "protocol": "AKShare 1.20.81 low-frequency interval>=4s, "
                      "failure stops that source, no retry, no "
                      "anti-bot/rate-limit bypass; available_at="
                      "observation FIRST_OBSERVED, never backfilled",
          "calls": [], "samples": {}}
last_call = [0.0]

class CallTimeout(Exception):
    pass

def _alarm(sig, frm):
    raise CallTimeout("call timeout 75s")

signal.signal(signal.SIGALRM, _alarm)

def wait():
    gap = time.time() - last_call[0]
    if last_call[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last_call[0] = time.time()

def record(name, fn, sample_n=0, extra=None):
    wait()
    entry = {"name": name,
             "observed_at": datetime.now(timezone.utc).isoformat()}
    signal.alarm(75)
    try:
        df = fn()
        signal.alarm(0)
        entry["status"] = "OK"
        entry["rows"] = int(len(df))
        entry["columns"] = [str(c) for c in df.columns]
        csv = df.to_csv(index=False).encode("utf-8")
        entry["csv_sha256"] = hashlib.sha256(csv).hexdigest()
        if extra:
            entry.update(extra(df))
        if sample_n and len(df):
            result["samples"][name] = [
                {str(k): (None if v != v else str(v))
                 for k, v in row.items()}
                for row in df.tail(sample_n).to_dict("records")]
        print(name, "OK rows=", entry["rows"], flush=True)
        result["calls"].append(entry)
        return df
    except Exception as e:
        signal.alarm(0)
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        print(name, "BLOCKED", entry["error"], flush=True)
        result["calls"].append(entry)
        return None

def main():
    import akshare as ak
    result["akshare_version"] = ak.__version__
    result["started_at"] = datetime.now(timezone.utc).isoformat()

    # --- Shenwan second/third level (same source, internal only) ---
    second = record("sw_second_info",
                    lambda: ak.index_second_info_sw(), sample_n=0)
    l2_code = None
    if second is not None and len(second):
        result["samples"]["sw_second_info_head"] = [
            {str(k): str(v) for k, v in row.items()}
            for row in second.head(5).to_dict("records")]
        # first column holds the index code in akshare sw frames
        l2_code = str(second.iloc[0, 0])
        result["calls"][-1]["first_code"] = l2_code
    record("sw_third_info", lambda: ak.index_third_info_sw(),
           sample_n=0)
    if l2_code:
        record(f"sw_hist_{l2_code}",
               lambda: ak.index_hist_sw(symbol=l2_code,
                                        period="day"),
               sample_n=5)
        record(f"sw_component_{l2_code}",
               lambda: ak.index_component_sw(symbol=l2_code),
               sample_n=0)

    # --- Corporate action: dividend secondary views, 600519 ---
    record("cninfo_dividend_600519",
           lambda: ak.stock_dividend_cninfo(symbol="600519"),
           sample_n=5)
    record("sina_dividend_600519",
           lambda: ak.stock_history_dividend_detail(
               symbol="600519", indicator="分红"),
           sample_n=5)

    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
