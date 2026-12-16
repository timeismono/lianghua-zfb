#!/usr/bin/env python3
"""Evaluate news-sentiment system predictions against HUMAN annotations.

Inputs
------
--annotations  CSV filled by human annotators (see
               docs/quant/s02-3/NEWS-ANNOTATION-GUIDE.md). Gold label =
               final_sentiment if present else human_sentiment.
--snapshot     CSV export of system sentiment snapshots with columns:
               news_id, system_label (strong_positive|positive|neutral|
               negative|strong_negative or POSITIVE|NEUTRAL|NEGATIVE),
               optional: system_score, confidence, scope, model_name,
               model_version. news_id must match the annotation CSV
               (sha256(canonical_url)[:16] for the S02.3 sample).
--weights      optional JSON {POSITIVE: w, NEUTRAL: w, NEGATIVE: w} keyed by
               SYSTEM label stratum, for population-weighted accuracy when
               the annotation sample oversampled minority tendencies.
--scope        snapshot scope to use (default: overall).
--out          optional path to write full metrics as JSON.

Hard rule: with no real human labels (or no overlap with the snapshot) this
script exits non-zero and reports NOT_TESTED. It never fabricates labels or
metrics. Stdlib only.

Self-test (synthetic fixture, verifies math only - NOT real evaluation):
    python3 backend/scripts/eval_news_sentiment.py --self-test
"""
from __future__ import annotations
import argparse, csv, json, sys, tempfile
from collections import Counter, defaultdict
from pathlib import Path

LABELS = ["POSITIVE", "NEUTRAL", "NEGATIVE"]          # primary 3-class task
ALL_GOLD = LABELS + ["UNCERTAIN"]
SYS_MAP = {"strong_positive": "POSITIVE", "positive": "POSITIVE",
           "neutral": "NEUTRAL", "negative": "NEGATIVE",
           "strong_negative": "NEGATIVE",
           "POSITIVE": "POSITIVE", "NEUTRAL": "NEUTRAL", "NEGATIVE": "NEGATIVE"}
AI_LEAK_COLS = {"sentiment_score", "system_label", "system_score",
                "ai_sentiment", "rule_label", "gdelt_tone"}


def die(msg: str) -> "SystemExit":
    print(f"NOT_TESTED: {msg}", file=sys.stderr)
    return SystemExit(2)


def read_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()}
                for r in csv.DictReader(f)]


def cohen_kappa(pairs: list[tuple[str, str]], labels: list[str]) -> float | None:
    n = len(pairs)
    if n == 0:
        return None
    po = sum(1 for a, b in pairs if a == b) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum((ca[l] / n) * (cb[l] / n) for l in labels)
    return None if pe >= 1.0 else round((po - pe) / (1 - pe), 4)


def evaluate(ann_rows: list[dict], snap_rows: list[dict], scope: str = "overall",
             weights: dict | None = None) -> dict:
    if ann_rows and AI_LEAK_COLS & set(ann_rows[0]):
        print(f"WARNING: annotation CSV contains AI columns "
              f"{sorted(AI_LEAK_COLS & set(ann_rows[0]))} - contamination risk; "
              f"annotators must not see system judgments.", file=sys.stderr)
    gold, meta, hh_pairs = {}, {}, []
    unlabeled = invalid = 0
    for r in ann_rows:
        nid = r.get("news_id", "")
        if not nid:
            continue
        g = (r.get("final_sentiment") or r.get("human_sentiment") or "").upper()
        a1 = (r.get("human_sentiment") or "").upper()
        a2 = (r.get("human_sentiment_2") or "").upper()
        if a1 in ALL_GOLD and a2 in ALL_GOLD:
            hh_pairs.append((a1, a2))
        if not g:
            unlabeled += 1
            continue
        if g not in ALL_GOLD:
            invalid += 1
            continue
        gold[nid] = g
        meta[nid] = r
    if not gold:
        raise die(f"no human labels found ({unlabeled} unlabeled rows). "
                  "Human accuracy is NOT_TESTED until annotators fill the CSV.")

    pred, conf = {}, {}
    for r in snap_rows:
        if (r.get("scope") or "overall") != scope:
            continue
        nid, lab = r.get("news_id", ""), SYS_MAP.get(r.get("system_label", ""))
        if not nid or lab is None:
            continue
        if nid in pred:
            raise die(f"duplicate snapshot rows for news_id={nid} scope={scope}; "
                      "export one row per news_id/scope/model_version.")
        pred[nid] = lab
        try:
            conf[nid] = float(r["confidence"]) if r.get("confidence") else None
        except ValueError:
            conf[nid] = None
    joined = [nid for nid in gold if nid in pred]
    if not joined:
        raise die(f"0 overlap between {len(gold)} labeled rows and "
                  f"{len(pred)} snapshot rows (scope={scope}); check news_id derivation.")

    primary = [nid for nid in joined if gold[nid] in LABELS]
    uncertain = [nid for nid in joined if gold[nid] == "UNCERTAIN"]
    if not primary:
        raise die("all joined gold labels are UNCERTAIN; primary metrics undefined.")

    confusion = {g: {p: 0 for p in LABELS} for g in ALL_GOLD}
    for nid in joined:
        confusion[gold[nid]][pred[nid]] += 1
    correct = sum(1 for nid in primary if gold[nid] == pred[nid])
    per_class = {}
    for lab in LABELS:
        tp = confusion[lab][lab]
        fp = sum(confusion[g][lab] for g in LABELS if g != lab)
        fn = sum(confusion[lab][p] for p in LABELS if p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_class[lab] = {"support": tp + fn, "precision": round(prec, 4),
                          "recall": round(rec, 4), "f1": round(f1, 4)}

    out = {
        "status": "TESTED",
        "labeled_rows": len(gold), "unlabeled_rows": unlabeled,
        "invalid_label_rows": invalid, "joined": len(joined),
        "primary_n": len(primary), "uncertain_gold_n": len(uncertain),
        "uncertain_share": round(len(uncertain) / len(joined), 4),
        "accuracy": round(correct / len(primary), 4),
        "macro_precision": round(sum(v["precision"] for v in per_class.values()) / 3, 4),
        "macro_recall": round(sum(v["recall"] for v in per_class.values()) / 3, 4),
        "macro_f1": round(sum(v["f1"] for v in per_class.values()) / 3, 4),
        "per_class": per_class,
        "confusion_matrix_gold_x_pred": confusion,
        "kappa_system_vs_gold": cohen_kappa(
            [(gold[n], pred[n]) for n in primary], LABELS),
        "human_human": {
            "double_annotated_n": len(hh_pairs),
            "agreement": (round(sum(1 for a, b in hh_pairs if a == b) / len(hh_pairs), 4)
                          if hh_pairs else None),
            "kappa": cohen_kappa(hh_pairs, ALL_GOLD),
        },
    }
    if weights:
        num = sum(weights.get(pred[n], 1.0) for n in primary if gold[n] == pred[n])
        den = sum(weights.get(pred[n], 1.0) for n in primary)
        out["weighted_accuracy"] = round(num / den, 4) if den else None
        out["weights_by_system_label"] = weights

    # confidence calibration (system confidence vs correctness)
    bins = [(0.0, 0.5), (0.5, 0.65), (0.65, 0.8), (0.8, 1.0001)]
    cal, ece_num, cal_n = [], 0.0, 0
    for lo, hi in bins:
        ids = [n for n in primary if conf.get(n) is not None and lo <= conf[n] < hi]
        if not ids:
            cal.append({"bin": f"[{lo},{hi})", "n": 0})
            continue
        acc = sum(1 for n in ids if gold[n] == pred[n]) / len(ids)
        mc = sum(conf[n] for n in ids) / len(ids)
        cal.append({"bin": f"[{lo},{hi})", "n": len(ids),
                    "mean_confidence": round(mc, 4), "accuracy": round(acc, 4)})
        ece_num += len(ids) * abs(acc - mc); cal_n += len(ids)
    out["calibration"] = {"bins": cal,
                          "ece": round(ece_num / cal_n, 4) if cal_n else None,
                          "n_with_confidence": cal_n}

    def breakdown(keyfn):
        groups = defaultdict(list)
        for n in primary:
            groups[keyfn(meta[n]) or "(missing)"].append(n)
        return {k: {"n": len(v),
                    "accuracy": round(sum(1 for n in v if gold[n] == pred[n]) / len(v), 4),
                    **({"small_n_warning": True} if len(v) < 5 else {})}
                for k, v in sorted(groups.items())}
    out["by_source_provider"] = breakdown(
        lambda r: (r.get("source") or "").split(":")[0])
    out["by_target_industry_human"] = breakdown(lambda r: r.get("target_industry"))
    out["by_event_type_human"] = breakdown(lambda r: r.get("event_type"))
    return out


def self_test() -> int:
    """Synthetic fixture verifying arithmetic only. Not a real evaluation."""
    ann = [{"news_id": str(i), "human_sentiment": g, "human_sentiment_2": g2,
            "source": "google_news_rss:X", "target_industry": "半导体",
            "event_type": "earnings"}
           for i, (g, g2) in enumerate([
               ("POSITIVE", "POSITIVE"), ("POSITIVE", "NEUTRAL"),
               ("NEUTRAL", "NEUTRAL"), ("NEGATIVE", "NEGATIVE"),
               ("UNCERTAIN", ""), ("", "")])]
    snap = [{"news_id": str(i), "system_label": s, "confidence": c, "scope": "overall"}
            for i, (s, c) in enumerate([
                ("strong_positive", "0.85"), ("neutral", "0.30"),
                ("neutral", "0.30"), ("negative", "0.55"),
                ("positive", "0.55"), ("positive", "0.55")])]
    m = evaluate(ann, snap)
    assert m["primary_n"] == 4 and m["uncertain_gold_n"] == 1, m
    assert m["accuracy"] == 0.75, m["accuracy"]            # 3/4 correct
    assert m["per_class"]["POSITIVE"]["recall"] == 0.5
    assert m["human_human"]["double_annotated_n"] == 4
    assert m["human_human"]["agreement"] == 0.75
    # no-label path must refuse, not fabricate
    import contextlib, io
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            evaluate([{"news_id": "1", "human_sentiment": ""}], snap)
        raise AssertionError("expected NOT_TESTED exit")
    except SystemExit as e:
        assert e.code == 2
    print("SELF-TEST PASS (synthetic fixture; math only, no real labels)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--annotations")
    ap.add_argument("--snapshot")
    ap.add_argument("--weights", help="JSON file {POSITIVE:w,NEUTRAL:w,NEGATIVE:w}")
    ap.add_argument("--scope", default="overall")
    ap.add_argument("--out")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.annotations or not a.snapshot:
        ap.error("--annotations and --snapshot are required (or --self-test)")
    weights = json.loads(Path(a.weights).read_text()) if a.weights else None
    m = evaluate(read_csv(a.annotations), read_csv(a.snapshot), a.scope, weights)
    print(json.dumps(m, ensure_ascii=False, indent=2))
    if a.out:
        Path(a.out).write_text(json.dumps(m, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
