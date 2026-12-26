"""Turn the reviewer's exported decisions into the QC inputs, then run QC, geometry freeze, VAL baseline and gate.

Stage `apply`   : validate the human CSV, write review-decisions-v2.csv, build reviewed XML per split, run QC.
Stage `evaluate`: VAL baseline on the reviewed masks, written geometry decision, P2.13 gate.
Nothing here fabricates a decision: a row without a typed reviewer id and a UI timestamp is refused, and ids
that look like an AI or a placeholder are rejected. DEV is never scored; no CVAT write is performed.
"""

import argparse
import csv
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from scripts.v3_cv.p212_public_v2 import CORPUS, META, sha_file

FORBIDDEN_IDS = {"", "ai", "assistant", "agent", "bot", "reviewer", "relecteur", "test", "x"}
CONDITIONS = ("low_light", "strong_perspective", "blur", "cluttered_background")


def load_human_csv(path, meta=META):
    rows = list(csv.DictReader(Path(path).open(newline="", encoding="utf-8-sig")))
    template = list(csv.DictReader((meta / "review-template-v2.csv").open(encoding="utf-8")))
    if {r["id"] for r in rows} != {t["id"] for t in template} or len(rows) != len(template):
        raise ValueError("decision file does not list exactly the 343 manifest images")
    required = {t["id"] for t in template if t["review_required"] == "yes"}
    proposals = {r["id"] for r in csv.DictReader((meta / "ai-prereview-v2.csv").open(encoding="utf-8")) if r["proposed_points"]}
    for r in rows:
        status = r["review_status"].strip().lower()
        if status == "unreviewed":
            if r["id"] in required:
                raise ValueError(f"required image not reviewed: {r['id']}")
            continue
        if status not in {"accepted", "rejected"}:
            raise ValueError(f"bad status for {r['id']}: {status}")
        who = r["reviewer_id"].strip()
        if who.lower() in FORBIDDEN_IDS or not r.get("confirmed_at", "").strip():
            raise ValueError(f"missing or placeholder reviewer id / timestamp on {r['id']}: refusing to treat it as a human decision")
        if r.get("correction_accepted", "").strip().lower() == "yes" and r["id"] not in proposals:
            raise ValueError(f"correction accepted without a proposal: {r['id']}")
    return rows


def reviewed_xml(rows, meta=META, directory=None):
    """CVAT-1.1-shaped files built ONLY from human decisions: original quadrilateral, or the AI proposal the
    reviewer explicitly accepted. Rejected positives get no polygon (they are skipped downstream)."""
    manifest = {r["id"]: r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
    proposals = {r["id"]: r["proposed_points"] for r in csv.DictReader((meta / "ai-prereview-v2.csv").open(encoding="utf-8"))}
    directory = Path(directory or CORPUS / "reviewed")
    directory.mkdir(parents=True, exist_ok=True)
    out = {}
    for split in ("DEV", "VAL", "TRAIN"):
        root = ET.Element("annotations")
        ET.SubElement(root, "version").text = "1.1"
        ET.SubElement(ET.SubElement(root, "meta"), "source").text = "built from human decision CSV, not a CVAT export"
        chosen = sorted((r for r in rows if manifest[r["id"]]["split"] == split and r["review_status"].strip().lower() != "unreviewed"),
                        key=lambda r: Path(manifest[r["id"]]["image"]).name)
        for i, r in enumerate(chosen):
            m = manifest[r["id"]]
            image = ET.SubElement(root, "image", id=str(i), name=Path(m["image"]).name, width=str(m["width"]), height=str(m["height"]))
            if m["positive"] and r["review_status"].strip().lower() == "accepted":
                if r.get("correction_accepted", "").strip().lower() == "yes":
                    pts = proposals[r["id"]]
                else:
                    pts = ";".join(f"{x:.3f},{y:.3f}" for x, y in m["annotation"]["corners_tl_tr_br_bl"])
                poly = ET.SubElement(image, "polygon", label="document_page_extent", source="manual",
                                     occluded="1" if r.get("occluded", "").lower() == "true" else "0", points=pts, z_order="0")
                ET.SubElement(poly, "attribute", name="visible_extent_correct").text = "true"
                for c in CONDITIONS:
                    ET.SubElement(poly, "attribute", name=c).text = "true" if r.get(c, "").lower() == "true" else "false"
        path = directory / f"reviewed-{split}.xml"
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
        out[split] = path
    return out


def apply(human_csv, meta=META):
    from scripts.v3_cv.p212_public_review_qc_v2 import validate
    rows = load_human_csv(human_csv, meta)
    decisions = meta / "review-decisions-v2.csv"
    shutil.copyfile(human_csv, decisions)
    xmls = reviewed_xml(rows, meta)
    report = validate(xmls, decisions, meta)
    return {"decisions_sha256": sha_file(decisions), "xml": {k: str(v) for k, v in xmls.items()},
            "qc": {k: report[k] for k in ("counts", "dev_val_fully_reviewed", "train_sample_share", "train_sample_accept_rate",
                                          "negatives_fully_reviewed", "condition_tags_set")}}


def freeze_geometry(baseline, meta=META, baseline_path=None):
    """Pre-written rule: average over the two U-Net models of the mean VAL IoU; ties within 0.005 go to the
    higher mean recall. Uses reviewed VAL only."""
    scores = {}
    for g in ("stretch_square", "pad_top_left", "pad_center", "rectangular"):
        ms = [baseline["methods"][f"{m}|{g}"] for m in ("unet-p28", "unet-p210")]
        scores[g] = {"mean_iou": sum(m["iou"]["mean"] for m in ms) / 2, "mean_recall": sum(m["recall"]["mean"] for m in ms) / 2}
    best_iou = max(s["mean_iou"] for s in scores.values())
    tied = [g for g, s in scores.items() if best_iou - s["mean_iou"] <= 0.005]
    chosen = max(tied, key=lambda g: scores[g]["mean_recall"])
    decision = json.loads((meta / "geometry-decision.json").read_text(encoding="utf-8"))
    decision.update({"frozen": True, "chosen": chosen, "scores_on_reviewed_val": scores, "tied_within_0.005": tied,
                     "val_report": str(baseline_path), "val_report_sha256": sha_file(baseline_path) if baseline_path else None,
                     "note": "if 'rectangular' wins, a validated dynamic-shape ONNX export is required before deployment"})
    (meta / "geometry-decision.json").write_text(json.dumps(decision, indent=2), encoding="utf-8")
    return decision


def evaluate(meta=META):
    from scripts.v3_cv.p212_baseline_val import run as baseline_run
    from scripts.v3_cv.p212_public_gate import evaluate as gate
    qc = json.loads((meta / "review-qc-v2.json").read_text(encoding="utf-8"))
    if not (qc["dev_val_fully_reviewed"] and qc["negatives_fully_reviewed"]):
        raise ValueError("review incomplete: run `apply` on a complete human CSV first")
    out = meta / "baseline-val-v2.json"
    report = baseline_run(meta / "manifest-v2.json", CORPUS, review_xml=CORPUS / "reviewed" / "reviewed-VAL.xml", output=out)
    freeze_geometry(report, meta, out)
    result = gate(meta)
    (meta / "gate-p213-v1.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {"decision": result["decision"], "pending": result["pending"], "failed": result["failed"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("apply", "evaluate"))
    parser.add_argument("--human-csv", type=Path)
    a = parser.parse_args()
    print(json.dumps(apply(a.human_csv) if a.stage == "apply" else evaluate(), indent=1))
