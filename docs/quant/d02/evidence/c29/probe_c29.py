"""C29 fund-NAV second-source expansion probe (PC egress, one-off).

Known interfaces only (C03/C24): eastmoney pingzhongdata
(aggregator republication) vs manager official NAV series.
Expansion: E Fund 110005/110009/110013 (new subjects, identity
verified from eastmoney fS_name, never assumed), Foresight
008969 continuity window widened to 60 common dates + 008970
(new share class candidate, identity likewise verified), and a
single low-frequency retry of China Southern 160119 official
history download (C03 BLOCKED 2026-12-24: POST timeout, XLS
truncated at 4096 bytes; one retry after 3 days, no seed, no
repeated hammering). Interval >=4s, no retry within the round,
429/rate-limit stops all calls. available_at = observation
time, never backfilled. Agreement stays
PENDING_VERIFICATION: independence UNKNOWN, authorization
UNVERIFIED, revision UNKNOWN; VERIFIED stays 0, formal false.
Bodies saved beside result for offline parse repair only;
evidence keeps hashes/counts/classification, never full
redistribution. No business-DB write; running api untouched.
"""
import hashlib, json, re, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from decimal import Decimal

CST = timezone(timedelta(hours=8))  # eastmoney epoch-ms is CST
# midnight; UTC conversion shifts nav_date one day early (C24)
EFUNDS_NEW = ["110005", "110009", "110013"]
FORESIGHT = ["008969", "008970"]
SOUTHERN = "160119"
OUT = "/probe/c29-nav-probe-result.json"
result = {"stage": "C29", "egress": "PC",
          "protocol": "known C03/C24 interfaces, interval>=4s, "
                      "no retry, 429 stops all, "
                      "available_at=FIRST_OBSERVED",
          "calls": [], "funds": {}}
last = [0.0]
stop_all = [False]


def fetch(name, url, binary=False):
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
            entry["content_type"] = r.headers.get("Content-Type")
    except urllib.error.HTTPError as e:
        entry["status"] = "BLOCKED"
        entry["http_status"] = e.code
        entry["error"] = str(e)[:200]
        if e.code == 429:
            stop_all[0] = True
        result["calls"].append(entry)
        print(name, "BLOCKED", e.code, flush=True)
        return None
    except Exception as e:
        entry["status"] = "BLOCKED"
        entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        result["calls"].append(entry)
        print(name, "BLOCKED", entry["error"], flush=True)
        return None
    entry["status"] = "OK"
    entry["bytes"] = len(body)
    entry["sha256"] = hashlib.sha256(body).hexdigest()
    if binary:
        entry["head_hex"] = body[:64].hex()
        with open(f"/probe/body-{name}.bin", "wb") as fh:
            fh.write(body)
    else:
        text = body.decode("utf-8", "replace")
        entry["head"] = text[:300]
        with open(f"/probe/body-{name}.txt", "w",
                  encoding="utf-8") as fh:
            fh.write(text)
    result["calls"].append(entry)
    print(name, "OK bytes=", len(body), flush=True)
    return body if binary else text


def parse_eastmoney(text):
    name = re.search(r'fS_name\s*=\s*"([^"]*)"', text)
    unit, acc = {}, {}
    m = re.search(r'Data_netWorthTrend\s*=\s*(\[.*?\]);', text, re.S)
    if m:
        for x, y in re.findall(
                r'"x"\s*:\s*(\d+)\s*,\s*"y"\s*:\s*([\d.]+)',
                m.group(1)):
            d = datetime.fromtimestamp(
                int(x) / 1000, CST).date().isoformat()
            unit[d] = y
    m = re.search(r'Data_ACWorthTrend\s*=\s*(\[.*?\]);', text, re.S)
    if m:
        for x, y in re.findall(
                r'\[\s*(\d+)\s*,\s*([\d.]+)\s*\]', m.group(1)):
            d = datetime.fromtimestamp(
                int(x) / 1000, CST).date().isoformat()
            acc[d] = y
    return (name.group(1) if name else None), unit, acc


def parse_efunds(text):
    unit, acc = {}, {}
    for d, _cum, u, a in re.findall(
            r'(\d{4}-\d{2}-\d{2})[_,](-?[\d.]+)[_,]([\d.]+)'
            r'[_,]([\d.]+)', text):
        unit[d] = u
        acc[d] = a
    if not unit:
        for d, _cum, u, a in re.findall(
                r'(\d{8})[_,](-?[\d.]+)[_,]([\d.]+)[_,]([\d.]+)',
                text):
            iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            unit[iso] = u
            acc[iso] = a
    return unit, acc


def parse_foresight(text):
    """Walk JSON for rows carrying a date plus unit/acc NAV.

    Key names are discovered, not assumed: a row qualifies when
    one value is an ISO date and at least one other value is a
    decimal string/number; unit vs accumulated are separated by
    key-name hints (acc/total vs unit/net) when present.
    """
    unit, acc = {}, {}
    try:
        data = json.loads(text)
    except Exception:
        return unit, acc

    def walk(node):
        if isinstance(node, dict):
            dates = [v for v in node.values()
                     if isinstance(v, str) and re.fullmatch(
                         r"\d{4}-\d{2}-\d{2}.*", v)]
            nums = {}
            for k, v in node.items():
                if isinstance(v, (int, float)) or (
                        isinstance(v, str) and re.fullmatch(
                            r"-?\d+\.\d+", v or "")):
                    nums[str(k).lower()] = str(v)
            if dates and nums:
                d = dates[0][:10]
                acc_keys = [k for k in nums
                            if "acc" in k or "total" in k
                            or "lj" in k]
                unit_keys = [k for k in nums
                             if k not in acc_keys]
                if unit_keys:
                    unit[d] = nums[unit_keys[0]]
                if acc_keys:
                    acc[d] = nums[acc_keys[0]]
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return unit, acc


def reconcile(em_unit, em_acc, mgr_unit, mgr_acc, window=60):
    common = sorted(set(em_unit) & set(mgr_unit))[-window:]
    counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0, "CONFLICT": 0}
    acc_counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
    conflicts, max_diff = [], Decimal(0)
    for d in common:
        diff = abs(Decimal(em_unit[d]) - Decimal(mgr_unit[d]))
        max_diff = max(max_diff, diff)
        verdict = ("EXACT" if diff == 0 else
                   "WITHIN_TOLERANCE"
                   if diff <= Decimal("0.00005") else "CONFLICT")
        counts[verdict] += 1
        if verdict == "CONFLICT":
            conflicts.append({"nav_date": d,
                              "eastmoney_unit": em_unit[d],
                              "manager_unit": mgr_unit[d],
                              "abs_diff": str(diff)})
        if d in em_acc and d in mgr_acc:
            adiff = abs(Decimal(em_acc[d])
                        - Decimal(mgr_acc[d]))
            averdict = ("EXACT" if adiff == 0 else
                        "WITHIN_TOLERANCE"
                        if adiff <= Decimal("0.00005")
                        else "CONFLICT")
            if averdict == "CONFLICT":
                conflicts.append(
                    {"nav_date": d, "field": "accumulated_nav",
                     "eastmoney_acc": em_acc[d],
                     "manager_acc": mgr_acc[d],
                     "abs_diff": str(adiff)})
        else:
            averdict = "MISSING"
        acc_counts[averdict] += 1
    return {"window_common_dates": len(common),
            "window": [common[0], common[-1]] if common else None,
            "unit_counts": counts, "acc_counts": acc_counts,
            "unit_max_abs_diff": str(max_diff),
            "conflicts": conflicts,
            "cells_compared": len(common) * 2
            - acc_counts["MISSING"]}


def pair(code, mgr_name, mgr_url, mgr_parse):
    em = fetch(f"eastmoney-{code}",
               f"https://fund.eastmoney.com/pingzhongdata/"
               f"{code}.js")
    mgr = fetch(f"{mgr_name}-{code}", mgr_url)
    info = {"manager_source": mgr_name}
    em_unit = em_acc = mgr_unit = mgr_acc = None
    if em:
        name, em_unit, em_acc = parse_eastmoney(em)
        info["eastmoney_name"] = name
        info["eastmoney_unit_points"] = len(em_unit)
        info["eastmoney_latest"] = max(em_unit) if em_unit else None
    if mgr:
        mgr_unit, mgr_acc = mgr_parse(mgr)
        info["manager_unit_points"] = len(mgr_unit)
        info["manager_acc_points"] = len(mgr_acc)
        info["manager_latest"] = (max(mgr_unit)
                                  if mgr_unit else None)
    if em_unit and mgr_unit:
        info["reconcile"] = reconcile(em_unit, em_acc,
                                      mgr_unit, mgr_acc)
        info["status"] = "RECONCILED_PENDING_VERIFICATION"
    else:
        info["status"] = "BLOCKED_OR_PARSE_EMPTY"
    result["funds"][code] = info
    print(code, info["status"], info.get("eastmoney_name"),
          flush=True)


def main():
    result["started_at"] = datetime.now(timezone.utc).isoformat()
    for code in EFUNDS_NEW:
        pair(code, "efunds",
             f"https://cdn.efunds.com.cn/market/2.0/{code}_1y.js",
             parse_efunds)
    for code in FORESIGHT:
        pair(code, "foresightfund",
             "https://www.foresightfund.com/common-web/chart/"
             "fundnettable/getFundNetTableJson"
             f"?fundcode={code}&from=2026-09-01&to=2026-12-27"
             "&pages=1-100"
             "&siteId=53caa63a917043aa9b3ac92b20d5540a",
             parse_foresight)
    # Southern: single retry of the official history download.
    em = fetch(f"eastmoney-{SOUTHERN}",
               f"https://fund.eastmoney.com/pingzhongdata/"
               f"{SOUTHERN}.js")
    info = {"manager_source": "nffund",
            "note": "single retry after C03 BLOCKED "
                    "2026-12-24; no seed this round"}
    if em:
        name, em_unit, em_acc = parse_eastmoney(em)
        info["eastmoney_name"] = name
        info["eastmoney_unit_points"] = len(em_unit)
        info["eastmoney_latest"] = max(em_unit) if em_unit else None
    body = fetch(
        f"nffund-{SOUTHERN}",
        "https://www.nffund.com/nfwebApi/fund/historyNewValue"
        "?startDate=2026-09-01&endDate=2026-12-27"
        f"&fundCode={SOUTHERN}", binary=True)
    if body is None:
        info["status"] = "BLOCKED_RETRY_FAILED"
    else:
        info["nffund_bytes"] = len(body)
        info["nffund_truncated_4096"] = len(body) == 4096
        text = body.decode("utf-8", "replace")
        rows = re.findall(
            r"(\d{4}-\d{2}-\d{2})[^0-9]{0,40}?(\d+\.\d{4})"
            r"[^0-9]{0,40}?(\d+\.\d{4})", text)
        info["nffund_parsed_rows"] = len(rows)
        if rows and em:
            mgr_unit = {d: u for d, u, _a in rows}
            mgr_acc = {d: a for d, _u, a in rows}
            info["reconcile"] = reconcile(em_unit, em_acc,
                                          mgr_unit, mgr_acc)
            info["status"] = ("FIRST_SUCCESS_OBSERVATION_"
                              "PENDING_VERIFICATION")
        elif rows:
            info["status"] = "FIRST_SUCCESS_OBSERVATION_NO_PAIR"
        else:
            info["status"] = "BLOCKED_OR_PARSE_EMPTY_RETRY"
    result["funds"][SOUTHERN] = info
    print(SOUTHERN, info["status"], info.get("eastmoney_name"),
          flush=True)
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    result["verified_count"] = 0
    result["formal_use_allowed"] = False
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("C29_PROBE_DONE")


if __name__ == "__main__":
    main()
