"""C34 stock second-sample expansion low-frequency probe.

PC egress, one-off container, no DB. AKShare personal-research
authorized scope. Interval >=4s between upstream calls, failure
stops that source (rate-limit-like failure stops all), no retry,
no anti-bot/rate-limit bypass. available_at = observation time
(FIRST_OBSERVED), never backfilled. Raw rows stay in the probe
output file on the PC / scratch only; committed evidence stores
counts/hashes/classification, no full upstream republication.
Subjects: sh601318 (SH main) + sz002594 (SZ main) + sz300124 (ChiNext),
all new subjects (prior: 600519/000001/300750/688981/920819),
unadjusted (sina/tx adjust="", baostock adjustflag=3), window
2026-09-01..2026-12-25 (last completed
trading day; 2026-12-28 intraday bar excluded), comparison on last 60 common dates.
"""
import hashlib, json, re, signal, time
from datetime import datetime, timezone

OUT = "/probe/raw.json"
result = {"stage": "PROBE-STOCK-NEW-20261228", "egress": "PC",
          "protocol": "AKShare low-frequency interval>=4s, failure "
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
    if last_call[0] and gap < 4.0:
        time.sleep(4.0 - gap)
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
    subjects = [("601318", "sh601318"), ("002594", "sz002594"), ("300124", "sz300124")]
    sina_ok = True
    for code, sym in subjects:
        if not sina_ok:
            result["calls"].append({"name": f"sina_stock_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"sina_stock_{code}", lambda sym=sym: ak.stock_zh_a_hist_sina(
                symbol=sym, period="daily", start_date="20260901",
                end_date="20261225", adjust="")) is None:
            sina_ok = False
    tx_ok = True
    for code, sym in subjects:
        if not tx_ok:
            result["calls"].append({"name": f"tx_stock_{code}", "status": "SKIPPED_SOURCE_STOPPED"})
            continue
        if record(f"tx_stock_{code}", lambda sym=sym: ak.stock_zh_a_hist_tx(
                symbol=sym, start_date="20260901", end_date="20261225",
                adjust="")) is None:
            tx_ok = False
    # Baostock: one anonymous login + up to two queries, no retry
    if stopped_all[0]:
        result["calls"].append({"name": "baostock_login", "status": "SKIPPED_RATE_LIMIT_STOP"})
    else:
        wait()
        entry = {"name": "baostock_login",
                 "observed_at": datetime.now(timezone.utc).isoformat()}
        signal.alarm(75)
        try:
            import baostock as bs
            lg = bs.login()
            entry["login_error_code"] = str(lg.error_code)
            entry["login_error_msg"] = str(lg.error_msg)[:200]
            if str(lg.error_code) != "0":
                raise RuntimeError(f"baostock login error {lg.error_code} {lg.error_msg}")
            entry["status"] = "OK"
            result["calls"].append(entry)
            print("baostock login OK", flush=True)
            for code, _sym in subjects:
                bs_prefix = _sym[:2]
                if stopped_all[0]:
                    result["calls"].append({"name": f"baostock_stock_{code}", "status": "SKIPPED_RATE_LIMIT_STOP"})
                    continue
                wait()
                q = {"name": f"baostock_stock_{code}",
                     "observed_at": datetime.now(timezone.utc).isoformat()}
                signal.alarm(75)
                try:
                    rs = bs.query_history_k_data_plus(
                        f"{bs_prefix}.{code}", "date,open,high,low,close,volume,amount",
                        start_date="2026-09-01", end_date="2026-12-25",
                        frequency="d", adjustflag="3")
                    q["query_error_code"] = str(rs.error_code)
                    rows = []
                    while rs.error_code == "0" and rs.next():
                        rows.append(rs.get_row_data())
                    signal.alarm(0)
                    q["status"] = "OK"
                    q["rows"] = len(rows)
                    q["columns"] = ["date", "open", "high", "low", "close", "volume", "amount"]
                    csv = ("\n".join(",".join(r) for r in rows)).encode("utf-8")
                    q["csv_sha256"] = hashlib.sha256(csv).hexdigest()
                    result["samples"][f"baostock_stock_{code}"] = [
                        dict(zip(q["columns"], r)) for r in rows]
                    print(q["name"], "OK rows=", len(rows), flush=True)
                except Exception as e:
                    signal.alarm(0)
                    q["status"] = "BLOCKED"
                    q["error"] = f"{type(e).__name__}: {str(e)[:300]}"
                    if RATE.search(q["error"]):
                        stopped_all[0] = True
                    print(q["name"], "BLOCKED", q["error"], flush=True)
                    result["calls"].append(q)
                    break
                result["calls"].append(q)
            bs.logout()
        except Exception as e:
            signal.alarm(0)
            entry["status"] = "BLOCKED"
            entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            if RATE.search(entry["error"]):
                stopped_all[0] = True
            print("baostock BLOCKED", entry["error"], flush=True)
            if entry not in result["calls"]:
                result["calls"].append(entry)
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
