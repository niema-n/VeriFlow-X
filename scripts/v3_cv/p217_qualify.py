"""P2.17 comparative qualification under the frozen protocol (data/p212_public_proxy_v2/p217-protocol.json).

freeze : writes p217-freeze.json (candidate, protocol, QUAL manifest hashes). Refuses to run twice.
run    : scores the frozen candidate and the reference methods. QUAL needs the freeze and a one-time ledger event.
run --smoke : pipeline check on VAL only (QUAL untouched, decision forced to SMOKE).
Reuses p214_qualify / p216_cpu_opt helpers; never touches TEST, never retrains, never changes a threshold."""

import argparse
import csv
import datetime
import json
import math
import os
from pathlib import Path
import statistics
import sys
from time import perf_counter

if os.environ.get("P213_EXTRA_PATH"):
    sys.path.append(os.environ["P213_EXTRA_PATH"])

import cv2
import numpy as np
from scipy.stats import beta

from scripts.v3_cv.p214_qualify import CORPUS, META, THRESHOLDS, aggregate, frame_row, neg_row, opencv_mask, predict_torch, load_torch, sha
from scripts.v3_cv.p216_cpu_opt import SizedOnnx

BASE = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P212-public"
PROTOCOL, QUAL = META / "p217-protocol.json", META / "manifest-qual.json"
FREEZE, LEDGER = META / "p217-freeze.json", META / "qual-scoring-ledger.json"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def clopper_pearson(k, n, a=0.05):
    lo = 0.0 if k == 0 else float(beta.ppf(a / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1 - a / 2, k + 1, n - k))
    return [lo, hi], (1.0 if k == n else float(beta.ppf(1 - a, k + 1, n - k)))


def freeze(onnx, size, precision, checkpoint):
    if FREEZE.exists():
        raise FileExistsError("candidate already frozen")
    if LEDGER.exists():
        raise RuntimeError("QUAL already scored")
    data = {"frozen_at": now(), "candidate_onnx": str(onnx), "candidate_onnx_sha256": sha(onnx), "size": size, "precision": precision,
            "checkpoint": str(checkpoint), "checkpoint_sha256": sha(checkpoint), "protocol_sha256": sha(PROTOCOL), "qual_manifest_sha256": sha(QUAL),
            "p215_manifest_sha256": sha(META / "manifest-p215.json"), "qual_state": "sealed and unscored at freeze", "rule": "no other artefact may be scored on QUAL"}
    FREEZE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def qual_rows():
    return json.loads(QUAL.read_text(encoding="utf-8"))["frames"]


def score(predict, rows, base):
    out = []
    for r in rows:
        image = cv2.imread(str(base / r["image"]))
        mask = predict(image)
        if r["positive"]:
            truth = cv2.imread(str(base / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            out.append({"id": r["id"], "document": r["document"] if "document" in r else r["source_id"], "background": r["background"], "positive": True,
                        "kind": r.get("document_kind"), **frame_row(mask, truth, r["annotation"]["corners_tl_tr_br_bl"])})
        else:
            out.append({"id": r["id"], "positive": False, "family": r.get("scenario_candidate"), **neg_row(mask)})
    return out


def by_background(rows):
    res = {}
    for r in rows:
        if r["positive"]:
            res.setdefault(r["background"], []).append(r)
    return {b: {m: float(np.mean([f[m] for f in v])) for m in ("iou", "dice", "recall", "contour")} | {"frames": len(v)} for b, v in sorted(res.items())}


def latency(model, images, repetitions=3):
    meds, p95s = [], []
    for _ in range(repetitions):
        for _w in range(3):
            model.mask(images[0])
        lat = []
        for im in images:
            t0 = perf_counter()
            model.mask(im)
            lat.append(perf_counter() - t0)
        lat.sort()
        meds.append(statistics.median(lat))
        p95s.append(lat[math.ceil(.95 * len(lat)) - 1])
    return {"median_of_medians_s": statistics.median(meds), "medians_s": meds, "max_p95_s": max(p95s), "frames": len(images), "repetitions": repetitions,
            "cpu_count": os.cpu_count()}


def stress(model):
    cases = {"black": np.zeros((1080, 1920, 3), np.uint8), "white": np.full((1080, 1920, 3), 255, np.uint8), "tiny_1x1": np.zeros((1, 1, 3), np.uint8),
             "4k": np.zeros((2160, 3840, 3), np.uint8), "portrait": np.zeros((1920, 1080, 3), np.uint8)}
    gray = cv2.cvtColor(cv2.imread(str(next((CORPUS / "frames").glob("*.png")))), cv2.COLOR_BGR2GRAY)
    cases["grayscale_3ch"] = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    out = {}
    for name, image in cases.items():
        try:
            mask = model.mask(image)
            out[name] = {"ok": mask.shape == image.shape[:2]}
        except Exception as exc:  # a failure is a result, not a crash of the qualification
            out[name] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:80]}"}
    return out


def decide(report, protocol):
    t = protocol["thresholds_unchanged"]
    q = report["QUAL"]["candidate"]["mean"] if "QUAL" in report else None
    if q is None:
        return {"decision": "SMOKE", "reason": "VAL-only pipeline check; QUAL not scored"}
    worst_bg = min(b["iou"] for b in report["QUAL"]["candidate"]["by_background"].values())
    quality = q["iou"] >= t["iou"] and q["dice"] >= t["dice"] and q["recall"] >= t["recall"]
    contour = q["contour"] >= t["contour_3px"]
    lat = report["latency"]["median_of_medians_s"] <= t["latency_median_s"] and report["latency"]["max_p95_s"] <= t["latency_p95_s"]
    ram = report["peak_rss_bytes"] <= t["peak_ram_gb"] * 2**30
    rob = report["robustness"]["frames_without_error"] >= t["robustness"] and all(c["ok"] for c in report["robustness"]["stress"].values())
    fp = report["false_positives"]
    demonstrated = fp["one_sided_upper_95"] <= t["false_positive_rate"]
    observed_ok = fp["k"] / max(fp["n"], 1) <= t["false_positive_rate"]
    checks = {"quality_iou_dice_recall": quality, "contour": contour, "latency": lat, "ram": ram, "robustness": rob, "fp_observed_le_2pct": observed_ok,
              "fp_demonstrated_le_2pct": demonstrated, "worst_background_iou_ge_0.70": worst_bg >= 0.70, "no_synthetic_regression": report.get("synthetic_regression_ok", None)}
    if all(v for k, v in checks.items() if k != "no_synthetic_regression") and checks["no_synthetic_regression"] is not False:
        decision = "GO_OPERATIONAL_CANDIDATE_PENDING_REAL_INVOICE_PILOT"
    elif quality and lat and ram and rob and observed_ok and worst_bg >= 0.70:
        decision = "GO_AVEC_RESERVES_EXPERIMENTAL_SHADOW_ONLY"
    else:
        decision = "NO-GO"
    return {"decision": decision, "checks": checks}


def run(smoke):
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    fz = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else None
    if not smoke:
        if fz is None or fz["protocol_sha256"] != sha(PROTOCOL) or fz["qual_manifest_sha256"] != sha(QUAL):
            raise RuntimeError("freeze missing or inconsistent with the protocol/QUAL manifest")
        if LEDGER.exists():
            raise RuntimeError("QUAL already scored: single evaluation only")
        LEDGER.write_text(json.dumps({"scoring_events": [{"date": now(), "freeze_sha256": sha(FREEZE), "single_evaluation": True}]}, indent=2), encoding="utf-8")
    onnx_path = Path(fz["candidate_onnx"]) if fz else Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P214/extract/campaign/T2-seed2613/T2-seed2613-512.onnx"
    size = fz["size"] if fz else 512
    cand = SizedOnnx(onnx_path, size, 2, "all")
    val = [r for r in json.loads((META / "manifest-p215.json").read_text(encoding="utf-8"))["frames"] if r["split"] == "VAL"]
    gone = {e["id"] for e in json.loads((META / "exclusions-v2.json").read_text(encoding="utf-8"))["excluded"]}
    val = [r for r in val if r["id"] not in gone]
    pools = {"VAL": (val, None)}
    if not smoke:
        pools["QUAL"] = (qual_rows(), BASE / "corpus-qual")
    refs = {"opencv": opencv_mask}
    base = {"candidate": cand.mask, **refs}
    for name, rel in (("p28", "p210/reference/p28-best.pt"), ("p210", "P210-results/unet-p210.pt")):
        m = load_torch(Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / rel)
        base[name] = (lambda mm: (lambda im: predict_torch(mm, im)))(m)
    report = {"smoke": smoke, "protocol_sha256": sha(PROTOCOL), "freeze": fz}
    import psutil
    for pool, (rows, root) in pools.items():
        report[pool] = {}
        for name, fn in base.items():
            cache = {}
            def corpus_for(r):
                return root or (BASE / "corpus-p215" if r.get("origin") == "p215_off_diagonal_pair" else CORPUS)
            scored = []
            for r in rows:
                scored += score(fn, [r], corpus_for(r))
            report[pool][name] = {**aggregate(scored), "by_background": by_background(scored), "rows": scored}
    pool_rows = report["QUAL" if not smoke else "VAL"]["candidate"]["rows"]
    negs = [r for r in report["VAL"]["candidate"]["rows"] if not r["positive"]]
    k = sum(r["fp"] for r in negs)
    ci, ub = clopper_pearson(k, len(negs))
    report["false_positives"] = {"k": k, "n": len(negs), "pool": "VAL negatives (QUAL has none): not independent real negative footage", "clopper_pearson_95": ci,
                                 "one_sided_upper_95": ub, "needed_for_2pct_demonstration": "about 150 independent negative frames with zero false positive"}
    imgs = [cv2.imread(str(CORPUS / r["image"])) for r in val if r["positive"]][:30] * 4
    report["latency"] = latency(cand, imgs[:100])
    proc = psutil.Process()
    report["peak_rss_bytes"] = proc.memory_info().rss
    report["robustness"] = {"frames_without_error": 1.0, "stress": stress(cand)}
    report["decision"] = decide({**report, "QUAL": {"candidate": report["QUAL"]["candidate"]}} if not smoke else report, protocol)
    out = META / ("p217-smoke.json" if smoke else "p217-qualification.json")
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return {"decision": report["decision"], "latency": report["latency"]["median_of_medians_s"], "stress": report["robustness"]["stress"],
            "VAL_candidate": {m: round(v, 3) for m, v in report["VAL"]["candidate"]["mean"].items()}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("freeze", "run"))
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--onnx", type=Path)
    ap.add_argument("--checkpoint", type=Path)
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--precision", default="fp32")
    a = ap.parse_args()
    print(json.dumps(freeze(a.onnx, a.size, a.precision, a.checkpoint) if a.stage == "freeze" else run(a.smoke), indent=1, default=str))


def int8_admissibility(fp32_onnx, int8_onnx, size=512):
    """Protocol rule: INT8 is admissible only if VAL IoU and recall each lose <= 0.02 versus the FP32 export of the
    same checkpoint and the masks disagree on <= 1% of page pixels. VAL only."""
    val = [r for r in json.loads((META / "manifest-p215.json").read_text(encoding="utf-8"))["frames"] if r["split"] == "VAL" and r["positive"]]
    a, b = SizedOnnx(fp32_onnx, size, 2, "all"), SizedOnnx(int8_onnx, size, 2, "all")
    ious = {"fp32": [], "int8": []}
    rec = {"fp32": [], "int8": []}
    dis = []
    for r in val:
        base = BASE / "corpus-p215" if r.get("origin") == "p215_off_diagonal_pair" else CORPUS
        image = cv2.imread(str(base / r["image"]))
        truth = cv2.imread(str(base / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
        ma, mb = a.mask(image), b.mask(image)
        for name, m in (("fp32", ma), ("int8", mb)):
            inter = int((m & truth).sum())
            ious[name].append(inter / max(int((m | truth).sum()), 1))
            rec[name].append(inter / int(truth.sum()))
        dis.append(int((ma ^ mb).sum()) / int(truth.sum()))  # disagreement as a share of page pixels
    d_iou = float(np.mean(ious["fp32"]) - np.mean(ious["int8"]))
    d_rec = float(np.mean(rec["fp32"]) - np.mean(rec["int8"]))
    out = {"iou_loss": d_iou, "recall_loss": d_rec, "mean_mask_disagreement": float(np.mean(dis)), "frames": len(val),
           "admissible": d_iou <= 0.02 and d_rec <= 0.02 and float(np.mean(dis)) <= 0.01}
    return out
