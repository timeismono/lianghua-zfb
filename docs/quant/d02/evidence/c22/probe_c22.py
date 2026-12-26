"""C22 industry (Shenwan) + stock second-source low-frequency probe.

PC egress, one-off container, no DB. AKShare 1.20.81 owner-authorized
personal-research scope. Interval >=4s between upstream calls,
failure stops that source, no retry, no anti-bot/rate-limit bypass.
available_at = observation time (FIRST_OBSERVED), never backfilled.
Evidence stores counts/columns/hashes + a small last-10-rows OHLC
sample for cell comparison; no full upstream republication.
"""
import hashlib, json, signal, time
from datetime import datetime, timezone

OUT = "/probe/c22-probe-result.json"
result = {"stage": "C22", "egress": "PC",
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

def record(name, fn, sample_cols=None, sample_n=10, extra=None):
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
        if sample_cols and len(df):
            cols = [c for c in sample_cols if c in df.columns]
            tail = df[cols].tail(sample_n)
            result["samples"][name] = [
                {str(k): (None if v != v else str(v))
                 for k, v in row.items()}
                for row in tail.to_dict("records")]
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

    # --- Industry: Shenwan (swsresearch via AKShare) ---
    first = record("sw_first_info", lambda: ak.index_first_info_sw(),
                   sample_cols=None, sample_n=0,
                   extra=lambda df: {"head_codes": [
                       str(v) for v in df.iloc[:3, 0].tolist()]})
    if first is not None and len(first):
        # full first-level list is small (classification names);
        # store code+name pairs as classification evidence
        result["samples"]["sw_first_info_all"] = [
            {str(k): str(v) for k, v in row.items()}
            for row in first.to_dict("records")]
    hist = record("sw_hist_801030",
                  lambda: ak.index_hist_sw(symbol="801030",
                                           period="day"),
                  sample_cols=None, sample_n=0)
    if hist is not None and len(hist):
        cols = [str(c) for c in hist.columns]
        result["samples"]["sw_hist_801030_tail"] = [
            {str(k): str(v) for k, v in row.items()}
            for row in hist.tail(10).to_dict("records")]
        result["calls"][-1]["columns"] = cols
    record("sw_component_801030",
           lambda: ak.index_component_sw(symbol="801030"),
           sample_cols=None, sample_n=0)
    # Industry second source attempt: eastmoney board list (one
    # call; push2 rate-limit history -> BLOCKED honestly, no retry)
    record("em_industry_board_name",
           lambda: ak.stock_board_industry_name_em(),
           sample_cols=None, sample_n=0)

    # --- Stock second source: sina (base) vs tencent vs baostock ---
    sina = record("sina_stock_600519",
                  lambda: ak.stock_zh_a_hist_sina(
                      symbol="sh600519", period="daily",
                      start_date="20261214", end_date="20261226",
                      adjust=""),
                  sample_cols=None, sample_n=0)
    if sina is not None and len(sina):
        result["samples"]["sina_stock_600519_all"] = [
            {str(k): str(v) for k, v in row.items()}
            for row in sina.to_dict("records")]
    tx = record("tx_stock_600519",
                lambda: ak.stock_zh_a_hist_tx(
                    symbol="sh600519", start_date="20261214",
                    end_date="20261226", adjust=""),
                sample_cols=None, sample_n=0)
    if tx is not None and len(tx):
        result["samples"]["tx_stock_600519_all"] = [
            {str(k): str(v) for k, v in row.items()}
            for row in tx.to_dict("records")]

    # Baostock: one anonymous login + one query, no retry
    wait()
    entry = {"name": "baostock_stock_600519",
             "observed_at": datetime.now(timezone.utc).isoformat()}
    signal.alarm(75)
    try:
        import baostock as bs
        lg = bs.login()
        entry["login_error_code"] = str(lg.error_code)
        entry["login_error_msg"] = str(lg.error_msg)[:200]
        if str(lg.error_code) != "0":
            raise RuntimeError(
                f"baostock login error {lg.error_code} {lg.error_msg}")
        rs = bs.query_history_k_data_plus(
            "sh.600519", "date,open,high,low,close,volume,amount",
            start_date="2026-12-14", end_date="2026-12-26",
            frequency="d", adjustflag="3")
        entry["query_error_code"] = str(rs.error_code)
        rows = []
        while rs.error_code == "0" and rs.next():
            rows.append(rs.get_row_data())
        bs.logout()
        signal.alarm(0)
        entry["status"] = "OK"
        entry["rows"] = len(rows)
        entry["columns"] = ["date", "open", "high", "low", "close",
                            "volume", "amount"]
        result["samples"]["baostock_stock_600519_all"] = [
            dict(zip(entry["columns"], r)) for r in rows]
        print("baostock OK rows=", len(rows), flush=True)
    except Exception as e:
        signal.alarm(0)
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        print("baostock BLOCKED", entry["error"], flush=True)
    result["calls"].append(entry)

    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", OUT)

if __name__ == "__main__":
    main()
