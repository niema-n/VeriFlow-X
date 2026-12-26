"""AI-assisted automated qualification (alt-protocol-v2-ai.json): register, exclusions, DEV uncertainty,
VAL baseline promotion, geometry freeze and the AI gate. Never writes a human decision file."""

import csv
import datetime
import json
import math

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META, rasterize, sha_file

SIGNER = "AI-assisted protocol"
TOLERANCE_PX = 40
EXCLUDE_NOTE = {
    "55d391": "open magazine spread, two full pages of printed text and photographs: same visual kind as the SmartDoc magazine positives, so a zero mask would contradict positive supervision",
    "ba965d": "open book page of printed text filling the frame: a printed page, not separable from a target document by appearance",
}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def build_register(meta=META):
    rows = list(csv.DictReader((meta / "ai-prereview-v2.csv").open(encoding="utf-8")))
    prev = {"ai_prereview_csv": sha_file(meta / "ai-prereview-v2.csv"), "ai_visual_verdicts": sha_file(meta / "ai-visual-verdicts-v2.json"),
            "manifest": sha_file(meta / "manifest-v2.json"), "geometry_csv": sha_file(meta / "ai-prereview-geometry-v2.csv")}
    stamp, out = now(), []
    for r in rows:
        rec = r["ai_recommendation"]
        codes = []
        if r["kind"] == "positive" and r["split"] == "DEV":
            codes.append("DEV_PILE_EDGE_AMBIGUITY")
            if rec == "eyeball":
                codes.append("EYEBALL_RESIDUAL")
        if rec == "accept_hard_negative":
            codes.append("DOCUMENT_LIKE_HARD_NEGATIVE")
        decision = "excluded_by_ai" if rec == "exclude_recommended" else (
            "accepted_by_ai_with_reservation" if codes and rec != "accept_hard_negative" else "accepted_by_ai")
        out.append({"id": r["id"], "split": r["split"], "task": r["task"], "kind": r["kind"], "decision": decision,
                    "reservation_codes": "|".join(codes), "rationale": f"{r['ai_recommendation_reason']} | {r['ai_note']}",
                    "evidence": "pass1: contact sheets 400x300; pass2: native-resolution crops" + ("; x2.5 edge tiles" if r["split"] == "DEV" and r["kind"] == "positive" else ""),
                    "polygon_source": "official_smartdoc_quadrilateral" if r["kind"] == "positive" else "n/a",
                    "correction_applied": "no", "decided_by": SIGNER, "human_signature": "none", "decided_at": stamp})
    path = meta / "ai-decision-register-v2.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, list(out[0]))
        w.writeheader()
        w.writerows(out)
    counts = {}
    for o in out:
        counts[o["decision"]] = counts.get(o["decision"], 0) + 1
    header = {"schema": "P212-ai-decision-register", "protocol": "alt-protocol-v2-ai.json", "decided_by": SIGNER, "human_signature": "none",
              "created_at": stamp, "inputs_sha256": prev, "rows": len(out), "decisions": counts, "register_sha256": sha_file(path),
              "statement": "These are AI opinions recorded for traceability. No human reviewed any image under this protocol."}
    (meta / "ai-decision-register-v2.json").write_text(json.dumps(header, indent=2), encoding="utf-8")
    return header


def write_exclusions(meta=META):
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]
    ex = []
    for key, why in EXCLUDE_NOTE.items():
        r = next(f for f in manifest if key in f["id"])
        ex.append({"id": r["id"], "split": r["split"], "scenario": r["scenario_candidate"], "reason": why, "decided_by": SIGNER,
                   "effect": f"{r['split']} negatives {sum(1 for f in manifest if f['split'] == r['split'] and not f['positive'])} -> "
                             f"{sum(1 for f in manifest if f['split'] == r['split'] and not f['positive']) - 1} (family {r['scenario_candidate'].split('_')[1]})"})
    doc = {"schema": "P212-exclusions", "manifest_is_immutable": True, "manifest_sha256": sha_file(meta / "manifest-v2.json"),
           "excluded": ex, "note": "the manifest and its hashes are untouched; consumers must subtract this list (effective set)"}
    (meta / "exclusions-v2.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return doc


def effective_coverage(meta=META):
    from scripts.v3_cv.p212_public_v2 import coverage, check_no_leakage
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]
    gone = {e["id"] for e in json.loads((meta / "exclusions-v2.json").read_text(encoding="utf-8"))["excluded"]}
    rows = [r for r in manifest if r["id"] not in gone]
    check_no_leakage(rows)
    cov = coverage(rows)
    cov["excluded_ids"] = sorted(gone)
    (meta / "coverage-effective-v2.json").write_text(json.dumps(cov, indent=1), encoding="utf-8")
    return cov


def edge_shift_iou(quad, d, h, w):
    """IoU between a quad and the same quad with ONE edge moved by d px along its normal (all 4 edges, both signs)."""
    quad = np.asarray(quad, np.float64)
    base = rasterize(quad, h, w) > 0
    worst, per_edge = 1.0, []
    for i in range(4):
        edge_ious = []
        for sign in (-1, 1):
            lines = []
            for j in range(4):
                p0, p1 = quad[j], quad[(j + 1) % 4]
                dvec = (p1 - p0) / np.linalg.norm(p1 - p0)
                n = np.array([dvec[1], -dvec[0]])
                if np.dot(n, (p0 + p1) / 2 - quad.mean(axis=0)) < 0:
                    n = -n
                lines.append((p0 + (sign * d * n if j == i else 0), dvec))
            corners = []
            for j in range(4):
                (p, a), (q, b) = lines[(j - 1) % 4], lines[j]
                m = np.array([[a[0], -b[0]], [a[1], -b[1]]])
                corners.append(p + np.linalg.solve(m, q - p)[0] * a)
            moved = rasterize(np.array(corners), h, w) > 0
            edge_ious.append(float((base & moved).sum() / (base | moved).sum()))
        per_edge.append(min(edge_ious))
    return min(per_edge), per_edge


def dev_uncertainty(meta=META):
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]
    verdicts = json.loads((meta / "ai-visual-verdicts-v2.json").read_text(encoding="utf-8"))
    eyeball = verdicts["full_resolution_pass"]["dev_residual_eyeball"]
    rows = []
    for r in manifest:
        if r["split"] == "DEV" and r["positive"]:
            worst, per_edge = edge_shift_iou(r["annotation"]["corners_tl_tr_br_bl"], TOLERANCE_PX, r["height"], r["width"])
            rows.append({"id": r["id"], "video": r["video"], "occluders": "marker, mandarin, highlighter, cable (background05)",
                         "pile_edges": "indeterminate: top sheet and lower sheets share the same colour",
                         "exterior_edges": "on the page edge in the frames inspected at native resolution",
                         "eyeball": any(k in r["id"] for k in eyeball), "iou_ceiling_one_edge_off_40px": round(worst, 3),
                         "per_edge_iou_top_right_bottom_left": [round(x, 3) for x in per_edge]})
    ceilings = sorted(x["iou_ceiling_one_edge_off_40px"] for x in rows)
    doc = {"schema": "P212-dev-edge-uncertainty", "tolerance_px": TOLERANCE_PX,
           "basis": "native-resolution pass (ai-visual-verdicts-v2.json full_resolution_pass); no model, no DEV score",
           "summary": {"frames": len(rows), "median_iou_ceiling": ceilings[len(ceilings) // 2], "min_iou_ceiling": ceilings[0],
                       "max_iou_ceiling": ceilings[-1]},
           "interpretation": "one pile edge of the official quadrilateral 40 px off costs about 9 IoU points even for a perfect predictor; "
                             "two such edges (about 0.83) already sit below the P2.5 IoU threshold 0.85, and a 3 px contour criterion is meaningless on pile edges. "
                             "DEV can rank methods and expose gross failures, not certify IoU or contour thresholds on frames with pile edges. "
                             "Official quadrilaterals are kept; nothing is corrected.",
           "frames": rows}
    (meta / "dev-edge-uncertainty-v2.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc["summary"]


def promote_baseline(meta=META):
    """Reuse the already computed VAL run (official quadrilaterals as masks); no recomputation."""
    from scripts.v3_cv.p212_baseline_val import THRESHOLDS
    src = meta / "baseline-val-v2-PRELIMINARY-unreviewed.json"
    b = json.loads(src.read_text(encoding="utf-8"))
    if b["manifest_sha256"] != sha_file(meta / "manifest-v2.json") or b["dev_scored"]:
        raise ValueError("VAL baseline does not match the current manifest or touched DEV")
    fails = lambda k: [m for m in ("iou", "dice", "recall", "contour") if b["methods"][k][m]["fails_with_ci_below"]]
    b.update({"mask_source": "official SmartDoc quadrilaterals (AI-assisted protocol; NOT human-reviewed)",
              "qualification_mode": "ai_assisted", "promoted_from": src.name, "promoted_from_sha256": sha_file(src),
              "headroom_confirmed": bool(fails(b["best_overall"])), "persists_under_best_preprocessing": bool(fails(b["best_unet"])),
              "summary": {"best_overall": b["best_overall"], "failed_thresholds": fails(b["best_overall"]), "best_unet": b["best_unet"],
                          "best_unet_failed_thresholds": fails(b["best_unet"])},
              "negatives_note": "false-positive counts were measured before the exclusion of one VAL negative; they are not used in any decision"})
    out = meta / "baseline-val-v2-ai.json"
    out.write_text(json.dumps(b, indent=1), encoding="utf-8")
    return b


def run_all(meta=META):
    from scripts.v3_cv.p212_review_apply import freeze_geometry
    from scripts.v3_cv.p212_public_gate import evaluate_ai
    result = {"register": build_register(meta), "exclusions": len(write_exclusions(meta)["excluded"]),
              "dev_uncertainty": dev_uncertainty(meta), "effective_images": sum(effective_coverage(meta)["images"].values())}
    baseline = promote_baseline(meta)
    geo = freeze_geometry(baseline, meta, meta / "baseline-val-v2-ai.json")
    geo["basis"] = "VAL masks = official quadrilaterals, NOT human-reviewed (AI-assisted protocol); same pre-written rule"
    (meta / "geometry-decision.json").write_text(json.dumps(geo, indent=2), encoding="utf-8")
    result["geometry"] = {"chosen": geo["chosen"], "scores": geo["scores_on_reviewed_val"]}
    gate = evaluate_ai(meta)
    (meta / "gate-p213-v2-ai.json").write_text(json.dumps(gate, indent=2), encoding="utf-8")
    result["gate"] = {k: gate[k] for k in ("decision", "failed", "reservations")}
    return result


if __name__ == "__main__":
    print(json.dumps(run_all(), indent=1))
