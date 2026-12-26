"""C24 fund-NAV second-source expansion probe (PC egress, one-off).

Known interfaces only (C03): eastmoney pingzhongdata (aggregator
republication) vs efunds official CDN series. Funds: 110011
continuity + 005827/110022 expansion (identity verified from
eastmoney fS_name in payload, never assumed). Interval >=4s,
no retry, failure stops that call, 429/rate-limit stops all.
available_at = observation time, never backfilled. Agreement
stays PENDING_VERIFICATION: independence UNKNOWN, authorization
UNVERIFIED, revision UNKNOWN; VERIFIED stays 0, formal false.
Bodies saved beside result for offline parse repair only; evidence
keeps hashes/counts/samples, never full redistribution.
"""
import hashlib, json, re, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from decimal import Decimal

CST = timezone(timedelta(hours=8))  # eastmoney epoch-ms is CST midnight; UTC conversion shifts nav_date one day early (C24 retained failure)
FUNDS = ["110011", "005827", "110022"]
OUT = "/probe/c24-nav-probe-result.json"
result = {"stage": "C24", "egress": "PC",
          "protocol": "known C03 interfaces, interval>=4s, no retry, "
                      "429 stops all, available_at=FIRST_OBSERVED",
          "calls": [], "funds": {}}
last = [0.0]
stop_all = [False]

def fetch(name, url):
    if stop_all[0]:
        result["calls"].append({"name": name, "url": url,
                                "status": "SKIPPED_RATE_LIMIT_STOP"})
        return None
    gap = time.time() - last[0]
    if last[0] and gap < 4.0:
        time.sleep(4.0 - gap)
    last[0] = time.time()
    entry = {"name": name, "url": url,
             "observed_at": datetime.now(timezone.utc).isoformat()}
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (personal research probe)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            entry["http_status"] = r.status
    except urllib.error.HTTPError as e:
        entry["status"] = "BLOCKED"; entry["http_status"] = e.code
        entry["error"] = str(e)[:200]
        if e.code == 429:
            stop_all[0] = True
        result["calls"].append(entry); print(name, "BLOCKED", e.code, flush=True)
        return None
    except Exception as e:
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        result["calls"].append(entry); print(name, "BLOCKED", entry["error"], flush=True)
        return None
    entry["status"] = "OK"; entry["bytes"] = len(body)
    entry["sha256"] = hashlib.sha256(body).hexdigest()
    text = body.decode("utf-8", "replace")
    entry["head"] = text[:300]
    with open(f"/probe/body-{name}.txt", "w", encoding="utf-8") as fh:
        fh.write(text)
    result["calls"].append(entry)
    print(name, "OK bytes=", len(body), flush=True)
    return text

def parse_eastmoney(text):
    name = re.search(r'fS_name\s*=\s*"([^"]*)"', text)
    unit = {}
    m = re.search(r'Data_netWorthTrend\s*=\s*(\[.*?\]);', text, re.S)
    if m:
        for x, y in re.findall(r'"x"\s*:\s*(\d+)\s*,\s*"y"\s*:\s*([\d.]+)', m.group(1)):
            d = datetime.fromtimestamp(int(x)/1000, CST).date().isoformat()
            unit[d] = y
    acc = {}
    m = re.search(r'Data_ACWorthTrend\s*=\s*(\[.*?\]);', text, re.S)
    if m:
        for x, y in re.findall(r'\[\s*(\d+)\s*,\s*([\d.]+)\s*\]', m.group(1)):
            d = datetime.fromtimestamp(int(x)/1000, CST).date().isoformat()
            acc[d] = y
    return (name.group(1) if name else None), unit, acc

def parse_efunds(text):
    # C03: date_cumret_unit_acc_daily% fields; discover separators
    # from body: entries like 2026-12-24_.._4.0020_5.7920_..
    unit, acc = {}, {}
    for d, _cum, u, a in re.findall(
            r'(\d{4}-\d{2}-\d{2})[_,](-?[\d.]+)[_,]([\d.]+)[_,]([\d.]+)', text):
        unit[d] = u; acc[d] = a
    if not unit:  # compact date variant
        for d, _cum, u, a in re.findall(
                r'(\d{8})[_,](-?[\d.]+)[_,]([\d.]+)[_,]([\d.]+)', text):
            iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            unit[iso] = u; acc[iso] = a
    return unit, acc

def reconcile(code, em_unit, em_acc, ef_unit, ef_acc):
    common = sorted(set(em_unit) & set(ef_unit))[-60:]
    rows, counts = [], {"EXACT": 0, "WITHIN_PRECISION": 0, "CONFLICT": 0}
    acc_counts = {"EXACT": 0, "WITHIN_PRECISION": 0, "CONFLICT": 0, "MISSING": 0}
    for d in common:
        diff = abs(Decimal(em_unit[d]) - Decimal(ef_unit[d]))
        verdict = ("EXACT" if diff == 0 else
                   "WITHIN_PRECISION" if diff <= Decimal("0.00005")
                   else "CONFLICT")
        counts[verdict] += 1
        if d in em_acc and d in ef_acc:
            adiff = abs(Decimal(em_acc[d]) - Decimal(ef_acc[d]))
            averdict = ("EXACT" if adiff == 0 else
                        "WITHIN_PRECISION" if adiff <= Decimal("0.00005")
                        else "CONFLICT")
        else:
            adiff, averdict = None, "MISSING"
        acc_counts[averdict] += 1
        rows.append({"nav_date": d, "eastmoney_unit": em_unit[d],
                     "efunds_unit": ef_unit[d],
                     "unit_abs_diff": str(diff), "unit_verdict": verdict,
                     "eastmoney_acc": em_acc.get(d),
                     "efunds_acc": ef_acc.get(d),
                     "acc_abs_diff": str(adiff) if adiff is not None else None,
                     "acc_verdict": averdict})
    return {"window_common_dates": len(common),
            "window": [common[0], common[-1]] if common else None,
            "unit_counts": counts, "acc_counts": acc_counts,
            "rows": rows}

def main():
    result["started_at"] = datetime.now(timezone.utc).isoformat()
    for code in FUNDS:
        em = fetch(f"eastmoney-{code}",
                   f"https://fund.eastmoney.com/pingzhongdata/{code}.js")
        ef = fetch(f"efunds-{code}",
                   f"https://cdn.efunds.com.cn/market/2.0/{code}_1y.js")
        info = {}
        if em:
            name, em_unit, em_acc = parse_eastmoney(em)
            info["eastmoney_name"] = name
            info["eastmoney_unit_points"] = len(em_unit)
            info["eastmoney_latest"] = max(em_unit) if em_unit else None
        if ef:
            ef_unit, ef_acc = parse_efunds(ef)
            info["efunds_unit_points"] = len(ef_unit)
            info["efunds_latest"] = max(ef_unit) if ef_unit else None
        if em and ef and info.get("eastmoney_unit_points") and info.get("efunds_unit_points"):
            info["reconcile"] = reconcile(code, em_unit, em_acc, ef_unit, ef_acc)
            info["status"] = "RECONCILED_PENDING_VERIFICATION"
        else:
            info["status"] = "BLOCKED_OR_PARSE_EMPTY"
        result["funds"][code] = info
        print(code, info["status"], info.get("eastmoney_name"), flush=True)
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    result["verified_count"] = 0
    result["formal_use_allowed"] = False
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("C24_PROBE_DONE")

if __name__ == "__main__":
    main()
