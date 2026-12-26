"""Evaluate the P2.13 GO / NO-GO of the versioned alternative protocol from evidence files.

Statuses: pass, fail, pending (evidence not produced yet). Required checks decide:
any fail -> NO-GO; all pass -> GO; otherwise PENDING. It never edits thresholds.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path

META = Path(__file__).resolve().parents[2] / "data" / "p212_public_proxy_v2"
SPLITS = ("TRAIN", "VAL", "DEV")
FAMILIES = ("screen", "book", "box", "tablet")


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def check(results, name, status, detail):
    results.append({"check": name, "status": status, "detail": detail})


def families_present(manifest, split):
    out = set()
    for r in manifest["frames"]:
        if r["split"] == split and not r["positive"]:
            family = r["scenario_candidate"].split("_")[1]
            if family in FAMILIES:
                out.add(family)
    return out


def evaluate(meta=META, protocol=None):
    protocol = protocol or load(meta / "alt-protocol-v1.json")
    spec = protocol["checks"]
    results = []
    dl = load(meta / "download-evidence.json")
    if dl is None:
        check(results, "A1_archive", "pending", "download-evidence.json missing")
    else:
        ok = dl.get("verified_bytes") == 1516923675 and dl.get("md5_measured") == "4b4c2e94fb1b8d9180d7ad07c4acffa5" \
            and not dl.get("unsafe_members")
        check(results, "A1_archive", "pass" if ok else "fail", {k: dl.get(k) for k in ("verified_bytes", "md5_measured", "sha256")})
    manifest, coverage = load(meta / "manifest-v2.json"), load(meta / "coverage-v2.json")
    validation = load(meta / "validation-v2.json")
    if manifest is None or validation is None:
        check(results, "A2_manifest", "pending", "manifest-v2.json / validation-v2.json missing")
    else:
        check(results, "A2_manifest", "pass" if validation.get("valid") is True else "fail", validation)
        rights = [r for r in manifest["frames"] if not r["positive"]]
        good = all(r["license_evidence"].get("verified") and r["license"] == "CC-BY-2.0" for r in rights)
        check(results, "A3_rights", "pass" if good else "fail", f"{len(rights)} negatives checked individually")
        frozen = manifest.get("protocol_sha256") == sha_file(meta / "protocol-v2.1.json")
        check(results, "A4_frozen_rules", "pass" if frozen else "fail", "protocol hash " + ("matches" if frozen else "differs"))
    if coverage is None:
        check(results, "B_independence", "pending", "coverage-v2.json missing")
    else:
        b, failures = spec["B_independence"], []
        pairs = (("min_positive_physical_documents", "independent_physical_documents"),
                 ("min_positive_videos", "independent_videos"), ("min_negative_authors", "negative_authors"),
                 ("min_positives", "positives"), ("min_negatives", "negatives"))
        for rule, key in pairs:
            for split in SPLITS:
                if coverage[key][split] < b[rule][split]:
                    failures.append(f"{key}[{split}]={coverage[key][split]} < {b[rule][split]}")
        for split in SPLITS:
            n = len(families_present(manifest, split))
            if n < b["min_negative_families_present"][split]:
                failures.append(f"negative families[{split}]={n}")
        check(results, "B_independence", "fail" if failures else "pass", failures or coverage["independent_sources"])
    review = load(meta / "review-qc-v2.json")
    if review is None:
        for name in ("C1_dev_val_review", "C2_train_sample_review", "C3_negatives_review", "C4_condition_tags"):
            check(results, name, "pending", "human CVAT review not performed yet")
    else:
        check(results, "C1_dev_val_review", "pass" if review.get("dev_val_fully_reviewed") else "fail", review.get("dev_val"))
        share, accepted = review.get("train_sample_share", 0), review.get("train_sample_accept_rate", 0)
        ok = (share >= 0.20 and accepted >= 0.95) or review.get("train_fully_reviewed")
        check(results, "C2_train_sample_review", "pass" if ok else "fail", {"share": share, "accept_rate": accepted})
        check(results, "C3_negatives_review", "pass" if review.get("negatives_fully_reviewed") else "fail", "")
        check(results, "C4_condition_tags", "pass" if review.get("condition_tags_set") else "fail", "")
    parity = load(meta / "parity-v2.json")
    if parity is None:
        check(results, "D1_parity", "pending", "parity-v2.json missing")
    else:
        check(results, "D1_parity", "pass" if parity["parity_pass"] else "fail",
              {n: m["max_abs_logit_diff"] for n, m in parity["models"].items()})
    geometry = load(meta / "geometry-decision.json")
    ai_only = bool(geometry) and str(geometry.get("basis", "")).startswith("VAL masks = official")
    check(results, "D2_geometry", "pass" if geometry and geometry.get("frozen") and not ai_only else "pending",
          "frozen under the AI-assisted protocol only (VAL not human-reviewed): the human protocol still needs it" if ai_only
          else geometry or "no written decision of the training/deployment input geometry")
    baseline = load(meta / "baseline-val-v2.json")
    ledger = load(meta / "dev-scoring-ledger.json")
    if baseline is None:
        for name in ("E1_headroom", "E2_not_preprocessing"):
            check(results, name, "pending", "VAL baseline requires the reviewed VAL masks")
    else:
        check(results, "E1_headroom", "pass" if baseline["headroom_confirmed"] else "fail", baseline.get("summary"))
        check(results, "E2_not_preprocessing", "pass" if baseline["persists_under_best_preprocessing"] else "fail", "")
    dev_scored = bool(baseline and baseline.get("dev_scored")) or bool(ledger and ledger.get("scoring_events"))
    if dev_scored:
        check(results, "E3_dev_untouched", "fail", "DEV was scored before the freeze")
    else:
        check(results, "E3_dev_untouched", "pass" if ledger is not None else "pending",
              "ledger lists no DEV scoring event" if ledger is not None else "dev-scoring-ledger.json missing")
    statuses = {r["status"] for r in results}
    decision = "NO-GO" if "fail" in statuses else "GO" if statuses == {"pass"} else "PENDING"
    return {"protocol": protocol["schema"] + "@" + protocol["version"], "decision": decision, "checks": results,
            "pending": [r["check"] for r in results if r["status"] == "pending"],
            "failed": [r["check"] for r in results if r["status"] == "fail"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--meta", type=Path, default=META)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(args.meta)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("decision", "pending", "failed")}, indent=2))


def evaluate_ai(meta=META):
    """Gate of alt-protocol-v2-ai.json. Separate from `evaluate`: never reports or alters the human verdict."""
    protocol = load(meta / "alt-protocol-v2-ai.json")
    base = {r["check"]: r for r in evaluate(meta)["checks"]}
    results = [base[k] for k in ("A1_archive", "A2_manifest", "A3_rights", "A4_frozen_rules", "D1_parity")]
    # B on the effective set
    cov, manifest = load(meta / "coverage-effective-v2.json"), load(meta / "manifest-v2.json")
    spec = load(meta / "alt-protocol-v1.json")["checks"]["B_independence"]
    if cov is None:
        check(results, "B_independence", "pending", "coverage-effective-v2.json missing")
    else:
        gone = set(cov["excluded_ids"])
        eff = {"frames": [r for r in manifest["frames"] if r["id"] not in gone]}
        failures = []
        for rule, key in (("min_positive_physical_documents", "independent_physical_documents"), ("min_positive_videos", "independent_videos"),
                          ("min_negative_authors", "negative_authors"), ("min_positives", "positives"), ("min_negatives", "negatives")):
            for s in SPLITS:
                if cov[key][s] < spec[rule][s]:
                    failures.append(f"{key}[{s}]={cov[key][s]} < {spec[rule][s]}")
        for s in SPLITS:
            if len(families_present(eff, s)) < spec["min_negative_families_present"][s]:
                failures.append(f"families[{s}]")
        check(results, "B_independence", "fail" if failures else "pass",
              failures or {"effective_images": cov["images"], "negatives": cov["negatives"], "negative_authors": cov["negative_authors"]})
    reg = load(meta / "ai-decision-register-v2.json")
    rows = list(csv.DictReader((meta / "ai-decision-register-v2.csv").open(encoding="utf-8"))) if reg else []
    ok = bool(reg) and len(rows) == 172 and len({r["id"] for r in rows}) == 172 and all(
        r["human_signature"] == "none" and r["decided_by"].startswith("AI") and r["rationale"].strip() and r["decided_at"] for r in rows)
    check(results, "R1_register_complete", "pass" if ok else ("pending" if not reg else "fail"), reg.get("decisions") if reg else "register missing")
    untouched = bool(rows) and all(r["correction_applied"] == "no" for r in rows) and all(
        r["polygon_source"] in ("official_smartdoc_quadrilateral", "n/a") for r in rows) and not any(
        row["proposed_points"] for row in csv.DictReader((meta / "ai-prereview-v2.csv").open(encoding="utf-8")))
    check(results, "R2_official_quads_untouched", "pass" if untouched else "fail", "0 corrections applied, 0 proposals pending")
    ex = load(meta / "exclusions-v2.json")
    ok = bool(ex) and ex["manifest_sha256"] == sha_file(meta / "manifest-v2.json") and len(ex["excluded"]) == 2 and all(
        e["reason"] and e["effect"] for e in ex["excluded"])
    check(results, "R3_exclusions_documented", "pass" if ok else "fail", [e["id"] for e in ex["excluded"]] if ex else "missing")
    unc = load(meta / "dev-edge-uncertainty-v2.json")
    ok = bool(unc) and unc["summary"]["frames"] == 30 and unc["tolerance_px"] > 0
    check(results, "R4_dev_uncertainty_documented", "pass" if ok else "fail", unc["summary"] if unc else "missing")
    human = load(meta / "gate-p213-v1.json")
    clean = not (meta / "review-decisions-v2.csv").exists() and not (meta / "review-qc-v2.json").exists() and human is not None and all(
        c["status"] == "pending" for c in human["checks"] if c["check"].startswith("C"))
    check(results, "R5_human_protocol_untouched", "pass" if clean else "fail", "human checks C1-C4 still pending" if clean else "human artifacts present or altered")
    geometry = load(meta / "geometry-decision.json")
    check(results, "D2_geometry", "pass" if geometry and geometry.get("frozen") else "pending", {"chosen": geometry.get("chosen")} if geometry else "")
    baseline = load(meta / "baseline-val-v2-ai.json")
    if baseline is None:
        for n in ("E1_headroom", "E2_not_preprocessing"):
            check(results, n, "pending", "VAL baseline missing")
    else:
        check(results, "E1_headroom", "pass" if baseline["headroom_confirmed"] else "fail", baseline["summary"])
        check(results, "E2_not_preprocessing", "pass" if baseline["persists_under_best_preprocessing"] else "fail", baseline["summary"]["best_unet"])
    ledger = load(meta / "dev-scoring-ledger.json")
    check(results, "E3_dev_untouched", "pass" if ledger is not None and not ledger.get("scoring_events") and not (baseline or {}).get("dev_scored") else "fail", "")
    statuses = {r["status"] for r in results}
    reservations = list(protocol["permanent_reservations"])
    if rows:
        reservations.append(f"{sum(1 for r in rows if 'EYEBALL_RESIDUAL' in r['reservation_codes'])} DEV frames flagged eyeball and left unresolved")
    if "fail" in statuses:
        decision = "NO-GO"
    elif statuses == {"pass"}:
        decision = "GO_AVEC_RESERVES" if reservations else "GO_EXPERIMENTAL"
    else:
        decision = "PENDING"
    return {"protocol": protocol["schema"] + "@" + protocol["version"], "decision": decision, "checks": results,
            "failed": [r["check"] for r in results if r["status"] == "fail"], "pending": [r["check"] for r in results if r["status"] == "pending"],
            "reservations": reservations, "human_protocol_decision": (human or {}).get("decision"),
            "scope": protocol["decision_rule"]["scope"]}
