"""Merge the geometric checks and the AI visual verdicts into the AI pre-review CSV.

The CSV is an AI opinion only: its columns never feed the human decision file, the QC, or any ground truth.
"""

import csv
import json

import cv2

from scripts.v3_cv.p212_ai_prereview import FIELDS, analyse, run
from scripts.v3_cv.p212_public_v2 import CORPUS, META

OUT_FIELDS = ["id", "split", "task", "kind", "ai_final_verdict", "ai_confidence", "ai_note", "geometry_verdict",
              "geometry_reason", "min_edge_support", "max_edge_offset_px", "proposed_points",
              "proposal_max_corner_shift_px", "ai_condition_hints", "ai_recommendation", "ai_recommendation_reason", "dataset_flag", "human_decision_required"]


def recommend(r, item, verdicts):
    full = verdicts["full_resolution_pass"]
    if item["kind"] == "positive":
        if r["split"] == "DEV":
            if any(k in r["id"] for k in full["dev_residual_eyeball"]):
                return "eyeball", "pile edges possibly off by up to ~40 px; look at the x2.5 edge tiles before accepting"
            return "accept_with_tolerance", "official quadrilateral; exterior edges on the page, pile edges indeterminate (see full_resolution_pass)"
        refuted = next((k for k in verdicts["rejected_corrections"] if k in r["id"]), None)
        if refuted:
            return "accept", "AI correction refuted at full resolution; keep the official quadrilateral"
        return "accept", "quadrilateral follows the page edges"
    flagged = next((k for k in full["negatives"] if k in r["id"]), None)
    if flagged:
        text = full["negatives"][flagged]
        return ("exclude_recommended" if text.startswith("exclusion") else "accept_hard_negative"), text
    return "accept", "no target document visible"


def run_finalize(meta=META):
    verdicts = json.loads((meta / "ai-visual-verdicts-v2.json").read_text(encoding="utf-8"))
    rows, _ = run()
    manifest = {r["id"]: r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
    out = []
    for r in rows:
        key = lambda table: next((k for k in table if r["id"].endswith(k) or k in r["id"]), None)
        item = {"id": r["id"], "split": r["split"], "task": r["task"], "kind": r["kind"], "geometry_verdict": r["ai_verdict"],
                "geometry_reason": r["ai_reason"], "min_edge_support": r["min_support"], "max_edge_offset_px": r["max_abs_offset_px"],
                "dataset_flag": r["dataset_flag"], "human_decision_required": "yes", "proposed_points": "",
                "proposal_max_corner_shift_px": "", "ai_condition_hints": ""}
        if r["kind"] == "positive":
            default = verdicts["positive_defaults"][r["split"]]
            item.update({"ai_final_verdict": default["verdict"], "ai_confidence": "medium" if r["split"] == "DEV" else "high",
                         "ai_note": default["note"]})
            fix = key(verdicts.get("corrections_proposed", {}))
            if fix:
                spec = verdicts["corrections_proposed"][fix]
                image = cv2.imread(str(CORPUS / manifest[r["id"]]["image"]))
                quad = manifest[r["id"]]["annotation"]["corners_tl_tr_br_bl"]
                a = analyse(image, quad)
                if a["proposal"] is None:
                    raise ValueError(f"no proposal could be fitted for {r['id']}")
                shift = max(float(((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** .5) for p, q in zip(a["proposal"], quad))
                item.update({"ai_final_verdict": "correction_proposed", "ai_confidence": spec["confidence"], "ai_note": spec["note"],
                             "proposed_points": ";".join(f"{x:.2f},{y:.2f}" for x, y in a["proposal"]),
                             "proposal_max_corner_shift_px": round(shift, 1)})
            hints = []
            if key({k: 1 for k in verdicts["condition_hints"]["blur"]}):
                hints.append("blur")
            if r["split"] == "DEV":
                hints += ["occluded", "cluttered_background"]
            item["ai_condition_hints"] = ",".join(hints)
        else:
            flagged = next((k for k in verdicts["negatives"]["human_decision"] if k in r["id"]), None)
            if flagged:
                item.update({"ai_final_verdict": "human_decision", "ai_confidence": "medium",
                             "ai_note": verdicts["negatives"]["human_decision"][flagged]})
            else:
                item.update({"ai_final_verdict": "conform", "ai_confidence": "high", "ai_note": verdicts["negatives"]["default"]["note"]})
        item["ai_recommendation"], item["ai_recommendation_reason"] = recommend(r, item, verdicts)
        out.append(item)
    path = meta / "ai-prereview-v2.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, OUT_FIELDS)
        writer.writeheader()
        writer.writerows(out)
    counts = {}
    for o in out:
        k = (o["split"], o["kind"] == "positive", o["ai_final_verdict"])
        counts[k] = counts.get(k, 0) + 1
    return {"rows": len(out), "counts": {f"{s}/{'pos' if p else 'neg'}/{v}": n for (s, p, v), n in sorted(counts.items())}}


if __name__ == "__main__":
    print(json.dumps(run_finalize(), indent=1))
