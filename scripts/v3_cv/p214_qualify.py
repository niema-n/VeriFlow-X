"""P2.14 final qualification of the P2.13 Colab campaign (T1-T4, seeds 2613/2614).

Stages (each writes its evidence and refuses to run out of order):
  verify -> val -> select -> freeze -> dev -> perf
DEV is scored exactly once, only for the frozen candidate and the three reference methods, after the freeze file
and the ledger event exist. No training, no download, no TEST, no change of thresholds."""

import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
from time import perf_counter

if os.environ.get("P213_EXTRA_PATH"):  # onnx (graph inspection only) installed outside the interpreter
    sys.path.append(os.environ["P213_EXTRA_PATH"])

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META, rasterize
from scripts.v3_cv.p213_data import pad_top_left

WORK = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P214"
CAMPAIGN = WORK / "extract" / "campaign"
OUT = META  # evidence files live next to the other P2.12/P2.13 evidence
THRESHOLDS = {"iou": 0.85, "dice": 0.92, "recall": 0.95, "contour": 0.90, "fp_rate": 0.02, "latency_median_s": 0.150,
              "latency_p95_s": 0.300, "ram_bytes": 4 * 2**30, "robustness": 0.99}
ARMS = ("T1", "T2", "T3", "T4")
SEEDS = (2613, 2614)
BOOT, SEED = 10000, 20261222


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def dump(name, data):
    (OUT / name).write_text(json.dumps(data, indent=1), encoding="utf-8")


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- inference helpers
def load_torch(path):
    import torch
    from scripts.v3_cv.unet import MobileSmallUNet
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    return model


def predict_torch(model, image, geometry="pad_top_left"):
    from scripts.v3_cv.p212_baseline_val import torch_mask
    return torch_mask(model, image, geometry)


class OnnxModel:
    def __init__(self, path, threads=2):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads = threads, 1
        self.session = ort.InferenceSession(str(path), sess_options=o, providers=["CPUExecutionProvider"])
        self.name = self.session.get_inputs()[0].name

    def logits(self, tensor):
        return self.session.run(None, {self.name: tensor})[0][0, 0]

    def mask(self, image):
        from scripts.v3_cv.p212_preprocess_diagnostic import prepare, restore
        tensor, region = prepare(image, "pad_top_left")
        return restore(self.logits(tensor), region, image.shape[:2]) > 0


def opencv_mask(image):
    from scripts.v3_cv.p212_baseline_val import opencv_mask as f
    return f(image)


def frame_row(mask, truth, corners_true):
    from scripts.v3_cv.compare import contour_precision, corners_from_mask
    from scripts.v3_cv.baseline import order_corners
    m, t = mask.astype(bool), truth.astype(bool)
    inter, pred, exp = int((m & t).sum()), int(m.sum()), int(t.sum())
    found = corners_from_mask(m.astype(np.uint8))
    return {"iou": inter / max(pred + exp - inter, 1), "dice": 2 * inter / max(pred + exp, 1), "recall": inter / exp,
            "precision": inter / max(pred, 1), "contour": contour_precision(m.astype(np.uint8), t.astype(np.uint8)), "detected": found is not None,
            "corner_error_px": float(np.linalg.norm(found - order_corners(np.asarray(corners_true, np.float32)), axis=1).mean()) if found is not None else None}


def neg_row(mask):
    from scripts.v3_cv.compare import corners_from_mask
    return {"fp": corners_from_mask(mask.astype(np.uint8)) is not None}


def manifest_rows(split):
    return [r for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["split"] == split]


def exclusions():
    return {e["id"] for e in json.loads((META / "exclusions-v2.json").read_text(encoding="utf-8"))["excluded"]}


def evaluate_rows(predict, rows):
    out = []
    gone = exclusions()
    for r in rows:
        if r["id"] in gone:
            continue
        image = cv2.imread(str(CORPUS / r["image"]))
        mask = predict(image)
        if r["positive"]:
            truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            out.append({"id": r["id"], "document": r["source_id"], "positive": True, "split": r["split"], "background": r["background"],
                        "video": r["video"], **frame_row(mask, truth, r["annotation"]["corners_tl_tr_br_bl"])})
        else:
            out.append({"id": r["id"], "document": None, "positive": False, "split": r["split"], "family": r["scenario_candidate"], **neg_row(mask)})
    return out


def aggregate(rows):
    docs = {}
    for r in rows:
        if r["positive"]:
            docs.setdefault(r["document"], []).append(r)
    per_doc = {k: {m: float(np.mean([f[m] for f in v])) for m in ("iou", "dice", "recall", "precision", "contour")} for k, v in docs.items()}
    neg = [r for r in rows if not r["positive"]]
    errs = [r["corner_error_px"] for r in rows if r["positive"] and r["corner_error_px"] is not None]
    return {"per_document": per_doc, "frames": sum(len(v) for v in docs.values()),
            "mean": {m: float(np.mean([d[m] for d in per_doc.values()])) for m in ("iou", "dice", "recall", "precision", "contour")},
            "frame_mean": {m: float(np.mean([r[m] for r in rows if r["positive"]])) for m in ("iou", "dice", "recall", "precision", "contour")},
            "coverage": float(np.mean([r["detected"] for r in rows if r["positive"]])),
            "negatives": len(neg), "false_positives": int(sum(r["fp"] for r in neg)),
            "corner_error_px_mean": float(np.mean(errs)) if errs else None,
            "corner_error_px_median": float(np.median(errs)) if errs else None}


def boot_ci(values, rng):
    v = np.asarray(values, float)
    means = v[rng.integers(0, len(v), (BOOT, len(v)))].mean(axis=1)
    return [float(np.quantile(means, .025)), float(np.quantile(means, .975))]


# ----------------------------------------------------------------------------- stages
def stage_verify():
    import onnx
    summary = json.loads((CAMPAIGN / "campaign-summary.json").read_text(encoding="utf-8"))
    listed = json.loads((CAMPAIGN / "SHA256.json").read_text(encoding="utf-8"))
    cfg_path = Path(__file__).with_name("p213_config.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    executed = {**cfg, "max_epochs": 8, "seeds": list(SEEDS)}
    reconstructed = hashlib.sha256(json.dumps(executed, indent=2).encode()).hexdigest()
    runs = []
    for arm in ARMS:
        for seed in SEEDS:
            d = CAMPAIGN / f"{arm}-seed{seed}"
            res = json.loads((d / "result.json").read_text(encoding="utf-8"))
            hist = json.loads((d / "history.json").read_text(encoding="utf-8"))
            model = onnx.load(str(d / f"{arm}-seed{seed}-512.onnx"), load_external_data=False)
            external = any(t.data_location == 1 for t in model.graph.initializer)
            shape = [x.dim_value or x.dim_param for x in model.graph.input[0].type.tensor_type.shape.dim]
            load_torch(d / "best_candidate.pt")  # strict state-dict load: architecture provenance
            runs.append({"arm": arm, "seed": seed, "epochs": res["epochs"], "stop_reason": res["stop_reason"], "files_hash_ok": all(
                sha(d / n) == listed[f"{arm}-seed{seed}/{n}"] for n in ("result.json", "history.json", "best_candidate.pt", "last.pt", f"{arm}-seed{seed}-512.onnx")),
                "loss_finite": all(math.isfinite(h["loss"]) for h in history_iter(hist)), "onnx_external_data": external,
                "onnx_input_shape": shape, "onnx_opset": [o.version for o in model.opset_import if o.domain in ("", "ai.onnx")],
                "reported_parity": res["onnx"]["parity_pass"], "reported_max_logit_diff": res["onnx"]["max_abs_logit_diff"],
                "onnx_sha256": sha(d / f"{arm}-seed{seed}-512.onnx"), "checkpoint_sha256": sha(d / "best_candidate.pt"),
                "torch_in_colab": res["torch"], "amp": res["amp"], "device": res["device"], "init": res["arm_config"]["init"],
                "aug": res["arm_config"]["aug"], "negative_weight": res["arm_config"]["negative_weight"],
                "n_train_items": res["n_train_items"], "n_internal_val_items": res["n_internal_val_items"],
                "internal_synthetic_val_iou_selected_epoch": hist[max(range(len(hist)), key=lambda i: hist[i]["val_score"])]["val"]["synthetic"]["iou"],
                "internal_public_val_iou_selected_epoch": hist[max(range(len(hist)), key=lambda i: hist[i]["val_score"])]["val"]["public"]["iou"],
                "best_val_score": res["best_val_score"], "best_epoch": 1 + max(range(len(hist)), key=lambda i: hist[i]["val_score"]),
                "ever_eligible": any(h["eligible"] for h in hist), "reported_val_iou_960px": res["val_report"]["iou"]["mean"],
                "reported_val_recall_960px": res["val_report"]["recall"]["mean"]})
    out = {"archive_file": "P214-campaign-results.zip.zip", "archive_sha256": "f7d820cb3a1a44dfb412dd23606ff52e2fa1a9ba6a2a39f7d435d805d102ebd4",
           "files_listed": len(listed), "campaign_config_sha256": summary["config_sha256"],
           "reconstructed_config_sha256_p213_config_with_max_epochs_8_seeds_2": reconstructed,
           "config_matches_package_with_two_declared_changes": reconstructed == summary["config_sha256"],
           "package_config_sha256": sha(cfg_path), "mode": summary["mode"], "device": summary["device"],
           "campaign_elapsed_s": summary["campaign_elapsed_s"], "runs": runs,
           "deviations_from_p213": ["seeds: 2613 and 2614 only (P2.13 planned 2613-2615)", "max_epochs 8 instead of 16",
                                    "Colab torch 2.14.1+cu130 instead of the 2.15 used locally", "ONNX files written to Drive paths, hashes re-verified locally"]}
    dump("p214-verification.json", out)
    return out


def history_iter(hist):
    return hist


def stage_val():
    rows = manifest_rows("VAL")
    results = {}
    for arm in ARMS:
        for seed in SEEDS:
            model = load_torch(CAMPAIGN / f"{arm}-seed{seed}" / "best_candidate.pt")
            ev = evaluate_rows(lambda im: predict_torch(model, im), rows)
            results[f"{arm}-{seed}"] = {"rows": ev, "aggregate": aggregate(ev)}
    ref = {"opencv": evaluate_rows(opencv_mask, rows)}
    for name, ck in (("p28", "p210/reference/p28-best.pt"), ("p210", "P210-results/unet-p210.pt")):
        m = load_torch(Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / ck)
        ref[name] = evaluate_rows(lambda im: predict_torch(m, im), rows)
    dump("p214-val-evaluation.json", {"scope": "VAL at native 1920x1080 resolution, official quadrilaterals (not human reviewed), pad_top_left, torch best_candidate.pt",
                                      "runs": results, "references": {k: {"rows": v, "aggregate": aggregate(v)} for k, v in ref.items()}})
    return {k: v["aggregate"]["mean"] for k, v in results.items()}


def stage_select():
    ver, val = load("p214-verification.json"), load("p214-val-evaluation.json")
    rule = (META / "p214-selection-rule.json")
    rng = np.random.default_rng(SEED)
    runs = {(r["arm"], r["seed"]): r for r in ver["runs"]}
    g0 = {}
    for (arm, seed), r in runs.items():
        a = val["runs"][f"{arm}-{seed}"]["aggregate"]
        checks = {"finite_loss": r["loss_finite"], "onnx_self_contained_and_parity": (not r["onnx_external_data"]) and r["reported_parity"] and r["reported_max_logit_diff"] <= 1e-3,
                  "synthetic_internal_iou_ge_0.90": r["internal_synthetic_val_iou_selected_epoch"] >= 0.90, "val_iou_ge_0.5": a["mean"]["iou"] >= 0.5}
        g0[f"{arm}-{seed}"] = {"checks": checks, "pass": all(checks.values())}
    docs = sorted(val["runs"]["T1-2613"]["aggregate"]["per_document"])
    def per_doc(arm, seed, m):
        return np.array([val["runs"][f"{arm}-{seed}"]["aggregate"]["per_document"][d][m] for d in docs])
    verdicts = {}
    for arm in ARMS[1:]:
        diff = {m: np.mean([per_doc(arm, s, m) - per_doc("T1", s, m) for s in SEEDS], axis=0) for m in ("iou", "recall")}
        iou_ci, rec_ci = boot_ci(diff["iou"], rng), boot_ci(diff["recall"], rng)
        seed_diffs = {s: float((per_doc(arm, s, "iou") - per_doc("T1", s, "iou")).mean()) for s in SEEDS}
        fp = sum(val["runs"][f"{arm}-{s}"]["aggregate"]["false_positives"] for s in SEEDS)
        fp_t1 = sum(val["runs"][f"T1-{s}"]["aggregate"]["false_positives"] for s in SEEDS)
        gap = abs(val["runs"][f"{arm}-2613"]["aggregate"]["mean"]["iou"] - val["runs"][f"{arm}-2614"]["aggregate"]["mean"]["iou"])
        conds = {"G0_both_seeds": all(g0[f"{arm}-{s}"]["pass"] for s in SEEDS), "delta_iou_positive_ci_excludes_0": float(diff["iou"].mean()) > 0 and iou_ci[0] > 0,
                 "delta_recall_non_negative": float(diff["recall"].mean()) >= 0, "false_positives_not_above_T1": fp <= fp_t1,
                 "same_sign_in_each_seed": all(v > 0 for v in seed_diffs.values()) or all(v < 0 for v in seed_diffs.values()),
                 "seed_gap_le_0.05": gap <= 0.05}
        conds["same_sign_in_each_seed"] = conds["same_sign_in_each_seed"] and all(v > 0 for v in seed_diffs.values())
        verdicts[arm] = {"delta_iou_mean": float(diff["iou"].mean()), "delta_iou_ci95": iou_ci, "delta_recall_mean": float(diff["recall"].mean()),
                         "delta_recall_ci95": rec_ci, "per_seed_delta_iou": seed_diffs, "false_positives_arm_vs_T1": [fp, fp_t1],
                         "seed_gap_iou": gap, "conditions": conds, "qualifies": all(conds.values())}
    qualifying = [a for a, v in verdicts.items() if v["qualifies"]]
    worst = lambda a: min(val["runs"][f"{a}-{s}"]["aggregate"]["mean"]["iou"] for s in SEEDS)
    arm = max(qualifying, key=worst) if qualifying else "T1"
    seed = max(SEEDS, key=lambda s: runs[(arm, s)]["best_val_score"])
    out = {"rule_sha256": sha(rule), "g0": g0, "verdicts_vs_T1": verdicts, "qualifying_arms": qualifying, "chosen_arm": arm,
           "chosen_seed": seed, "reason": "highest worst-seed VAL IoU among qualifying arms" if qualifying else "no arm qualified: T1 baseline",
           "seed_choice_basis": {str(s): runs[(arm, s)]["best_val_score"] for s in SEEDS}}
    dump("p214-selection.json", out)
    return out


def stage_freeze():
    sel, ver = load("p214-selection.json"), load("p214-verification.json")
    run = next(r for r in ver["runs"] if r["arm"] == sel["chosen_arm"] and r["seed"] == sel["chosen_seed"])
    d = CAMPAIGN / f"{run['arm']}-seed{run['seed']}"
    if (OUT / "p214-candidate-freeze.json").exists():
        raise FileExistsError("candidate already frozen")
    freeze = {"frozen_at": now(), "candidate": f"{run['arm']}-seed{run['seed']}", "arm": run["arm"], "seed": run["seed"],
              "checkpoint": "best_candidate.pt", "checkpoint_sha256": sha(d / "best_candidate.pt"),
              "onnx": f"{run['arm']}-seed{run['seed']}-512.onnx", "onnx_sha256": sha(d / f"{run['arm']}-seed{run['seed']}-512.onnx"),
              "geometry": "pad_top_left 512", "selection_sha256": sha(OUT / "p214-selection.json"), "selection_rule_sha256": sha(OUT / "p214-selection-rule.json"),
              "verification_sha256": sha(OUT / "p214-verification.json"), "val_evaluation_sha256": sha(OUT / "p214-val-evaluation.json"),
              "campaign_config_sha256": ver["campaign_config_sha256"],
              "dev_state_at_freeze": "no DEV score of any kind exists; ledger scoring_events empty",
              "rule": "no other checkpoint may be scored on DEV after this file exists"}
    ledger = json.loads((META / "dev-scoring-ledger.json").read_text(encoding="utf-8"))
    if ledger["scoring_events"]:
        raise RuntimeError("DEV already scored")
    dump("p214-candidate-freeze.json", freeze)
    return freeze


def stage_dev():
    freeze = load("p214-candidate-freeze.json")
    ledger = json.loads((META / "dev-scoring-ledger.json").read_text(encoding="utf-8"))
    if ledger["scoring_events"]:
        raise RuntimeError("DEV already scored: single evaluation only")
    d = CAMPAIGN / freeze["candidate"]
    if sha(d / "best_candidate.pt") != freeze["checkpoint_sha256"] or sha(d / freeze["onnx"]) != freeze["onnx_sha256"]:
        raise RuntimeError("candidate differs from the freeze")
    ledger["scoring_events"].append({"date": now(), "authorised_by": "user instruction of the P2.14 final qualification (2026-12-22)",
                                     "methods": ["opencv", "p28", "p210", freeze["candidate"]], "candidate_freeze_sha256": sha(OUT / "p214-candidate-freeze.json"),
                                     "partitions": ["public proxy v2 DEV (30 positives, 7 negatives)", "synthetic DEV historical and new (P2.5 frozen)"],
                                     "single_evaluation": True})
    (META / "dev-scoring-ledger.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    rows = manifest_rows("DEV")
    onnx = OnnxModel(d / freeze["onnx"])
    torch_model = load_torch(d / "best_candidate.pt")
    out = {"candidate": freeze["candidate"], "public_dev": {}}
    results = {"candidate_onnx": evaluate_rows(onnx.mask, rows), "candidate_torch_pad": evaluate_rows(lambda im: predict_torch(torch_model, im), rows),
               "opencv": evaluate_rows(opencv_mask, rows)}
    for name, ck in (("p28", "p210/reference/p28-best.pt"), ("p210", "P210-results/unet-p210.pt")):
        m = load_torch(Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / ck)
        results[name] = evaluate_rows(lambda im: predict_torch(m, im), rows)
        results[name + "_rectangular_native_route"] = evaluate_rows(lambda im: predict_torch(m, im, "rectangular"), rows)
    out["public_dev"] = {k: {"rows": v, "aggregate": aggregate(v)} for k, v in results.items()}
    out["synthetic_dev"] = synthetic_dev(onnx, torch_model)
    dump("p214-dev-evaluation.json", out)
    return {k: v["aggregate"]["mean"] for k, v in out["public_dev"].items()}


def synthetic_dev(onnx, torch_model):
    """Frozen P2.5 synthetic DEVs scored with the existing harness pieces; P2.8/P2.10/OpenCV come from the stored P2.10 run."""
    from scripts.v3_cv.p210_compare import reference, summary
    from scripts.v3_cv.p212_preprocess_diagnostic import prepare, restore
    from scripts.v3_cv.video import inspect_video
    from scripts.v3_cv.synthetic import partition
    root = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / "p210"
    res = {}
    for corpus, folder in (("historical", "dev_historical"), ("new", "dev_new")):
        dev = root / folder
        manifest = json.loads((dev / "manifest.json").read_text(encoding="utf-8"))
        rows = []
        for item in manifest:
            video = dev / item["video"]
            if item["split"] != "DEV" or partition(item["source_id"]) != "DEV" or sha(video) != item["video_sha256"]:
                raise ValueError("invalid DEV video")
            frames, _ = inspect_video(video)
            for frame in frames:
                truth, true_corners = reference(dev, item, frame)
                t0 = perf_counter()
                mask = onnx.mask(frame.image).astype(np.uint8)
                latency = perf_counter() - t0
                from scripts.v3_cv.compare import contour_precision, corners_from_mask
                from scripts.v3_cv.baseline import order_corners
                corners = corners_from_mask(mask)
                inter, pred, exp = np.count_nonzero((mask > 0) & (truth > 0)), np.count_nonzero(mask), np.count_nonzero(truth)
                pos = true_corners is not None
                rows.append(dict(source_id=item["source_id"], scenario=item["scenario"], index=frame.index, positive=pos, detected=corners is not None,
                                 iou=inter / (pred + exp - inter) if pos and pred + exp - inter else (0.0 if pos else None),
                                 dice=2 * inter / (pred + exp) if pos and pred + exp else (0.0 if pos else None), recall=inter / exp if pos else None,
                                 contour_precision_3px=contour_precision(mask, truth) if pos else None,
                                 corner_error_px=float(np.linalg.norm(order_corners(corners) - true_corners, axis=1).mean()) if pos and corners is not None else None,
                                 latency_s=latency, sharpness=0.0, stability=None))
        res[corpus] = {"candidate_summary": summary(rows), "details_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
                       "dev_manifest_sha256": sha(dev / "manifest.json"), "rows": rows}
        stored = json.loads((Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / "P210-results" / "summary.json").read_text(encoding="utf-8"))["dev"][corpus]
        res[corpus]["stored_p210_reference"] = {k: stored[k] for k in ("opencv", "unet_p28", "unet_p210")}
    return res


def stage_perf():
    freeze = load("p214-candidate-freeze.json")
    import psutil
    d = CAMPAIGN / freeze["candidate"]
    rows = manifest_rows("DEV") + manifest_rows("VAL")
    onnx = OnnxModel(d / freeze["onnx"], threads=2)
    torch_model = load_torch(d / "best_candidate.pt")
    from scripts.v3_cv.p212_preprocess_diagnostic import prepare
    proc = psutil.Process()
    lat, parity, peak = [], 0.0, proc.memory_info().rss
    images = [cv2.imread(str(CORPUS / r["image"])) for r in rows[:60]]
    for _ in range(3):
        onnx.mask(images[0])
    for image in images:
        t0 = perf_counter()
        onnx.mask(image)
        lat.append(perf_counter() - t0)
        peak = max(peak, proc.memory_info().rss)
    import torch
    for image in images[:20]:
        tensor, _ = prepare(image, "pad_top_left")
        with torch.inference_mode():
            parity = max(parity, float(np.abs(torch_model(torch.from_numpy(tensor)).numpy()[0, 0] - onnx.logits(tensor)).max()))
    lat.sort()
    out = {"scope": "full pipeline per 1920x1080 frame (resize, pad, ONNX, restore), CPU, 2 threads, onnxruntime", "frames": len(lat),
           "latency_median_s": statistics.median(lat), "latency_p95_s": lat[math.ceil(.95 * len(lat)) - 1], "latency_max_s": lat[-1],
           "peak_rss_bytes": peak, "onnx_vs_torch_max_abs_logit_diff_dev_val_images": parity, "parity_pass": parity <= 1e-3,
           "thresholds": {k: THRESHOLDS[k] for k in ("latency_median_s", "latency_p95_s", "ram_bytes")}, "cpu_count": os.cpu_count()}
    dump("p214-performance.json", out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("verify", "val", "select", "freeze", "dev", "perf"))
    a = ap.parse_args()
    r = {"verify": stage_verify, "val": stage_val, "select": stage_select, "freeze": stage_freeze, "dev": stage_dev, "perf": stage_perf}[a.stage]()
    print(json.dumps(r, indent=1, default=str)[:6000])
