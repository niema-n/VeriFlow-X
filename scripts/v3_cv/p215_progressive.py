"""Progressive, bounded P2.15 campaign (target 2-3 h on a T4): stage gates stop unpromising configurations early.
Resumable (finished runs are cached), budget counted from the runs' recorded times, decisions logged.
All five LOBO folds, document separation and the frozen thresholds are kept; the only reductions (epochs, arms per
fold, seeds) are listed in data/p212_public_proxy_v2/p217-protocol.json amendment A1."""

import json
from pathlib import Path
import shutil
from time import monotonic

import torch

from scripts.v3_cv.p213_train import run_arm
from scripts.v3_cv.p215_run import make_data, sync_copy


def used_seconds(out):
    return sum(json.loads(p.read_text(encoding="utf-8")).get("elapsed_s", 0) for p in Path(out).rglob("result.json"))


def report(r):
    rep = r.get("val_report") or {}
    return {"iou": rep.get("iou", {}).get("mean"), "recall": rep.get("recall", {}).get("mean"), "fp": rep.get("negative_false_positives", {}).get("positives"),
            "by_background": rep.get("by_background"), "stop": r["stop_reason"], "epochs": r["epochs"], "elapsed_s": r["elapsed_s"], "size": r.get("size")}


def progressive(cfg, package, out, device, sync_to=None, budget_s=None):
    plan = cfg["progressive"]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    total = min(plan["total_budget_s"], budget_s) if budget_s is not None else plan["total_budget_s"]
    decisions_path = out / "progressive-decisions.json"
    decisions = json.loads(decisions_path.read_text(encoding="utf-8")) if decisions_path.exists() else {"stages": {}}
    cache = {}

    def save():
        decisions_path.write_text(json.dumps(decisions, indent=1), encoding="utf-8")
        if sync_to:
            Path(sync_to).mkdir(parents=True, exist_ok=True)
            shutil.copy2(decisions_path, Path(sync_to) / decisions_path.name)

    def run(held, arm, seed, epochs, budget, export=False):
        remaining = total - used_seconds(out)
        if remaining <= 0:
            raise TimeoutError("total GPU budget reached")
        data = cache.setdefault(held, make_data(cfg, package, held))
        if sync_to:
            data["on_epoch"] = lambda o, root=out, d=Path(sync_to): sync_copy(o, d / o.relative_to(root))
            mirror = Path(sync_to) / (out / (f"lobo-{held}" if held else "final") / f"{arm}-seed{seed}").relative_to(out)
            local = out / (f"lobo-{held}" if held else "final") / f"{arm}-seed{seed}"
            if mirror.exists() and not local.exists():
                shutil.copytree(mirror, local)  # resume after a disconnection
        folder = out / (f"lobo-{held}" if held else "final")
        t0 = monotonic()
        r = run_arm(cfg, arm, seed, folder, data, device, limits={"max_epochs": epochs, "per_run_budget_s": min(budget, remaining),
                                                                    "early_abort": plan["early_abort"]}, export=export)
        if sync_to:
            sync_copy(folder / f"{arm}-seed{seed}", Path(sync_to) / folder.relative_to(out) / f"{arm}-seed{seed}")
        return report(r)

    def stop(stage, why):
        decisions["stages"][stage] = {**decisions["stages"].get(stage, {}), "continue": False, "reason": why}
        decisions["final_state"] = f"stopped after {stage}: {why}"
        save()
        return decisions

    s1 = plan["stage1"]
    st = decisions["stages"].setdefault("stage1", {})
    st["runs"] = {arm: run(s1["fold"], arm, s1["seed"], s1["max_epochs"], s1["per_run_budget_s"]) for arm in s1["arms"]}
    ious = {a: (r["iou"] or 0.0) for a, r in st["runs"].items()}
    family = "A2" if ious["A2"] >= ious["A1"] and (st["runs"]["A2"]["fp"] or 0) <= (st["runs"]["A1"]["fp"] or 0) else "A1"
    st.update({"fold_iou": ious, "family": family})
    if max(ious.values()) < s1["continue_if_best_fold_iou_ge"]:
        return stop("stage1", f"best bg05 fold IoU {max(ious.values()):.3f} < {s1['continue_if_best_fold_iou_ge']}: not promising")
    st["continue"] = True
    save()

    s2 = plan["stage2"]
    st2 = decisions["stages"].setdefault("stage2", {})
    st2["runs"] = {fold: run(fold, family, s1["seed"], s2["max_epochs"], s2["per_run_budget_s"]) for fold in s2["folds"]}
    st2["runs"][s1["fold"]] = st["runs"][family]
    folds = {f: r["iou"] or 0.0 for f, r in st2["runs"].items()}
    rec = [r["recall"] or 0.0 for r in st2["runs"].values()]
    g = plan["lobo_diagnostic_gates"]
    st2["lobo"] = {"fold_iou": folds, "mean_iou": sum(folds.values()) / 5, "worst_fold_iou": min(folds.values()), "mean_recall": sum(rec) / 5}
    st2["lobo"]["diagnostic_gates_met"] = {"mean_iou": st2["lobo"]["mean_iou"] >= g["mean_iou_min"], "worst_fold": st2["lobo"]["worst_fold_iou"] >= g["worst_fold_iou_min"],
                                           "mean_recall": st2["lobo"]["mean_recall"] >= g["mean_recall_min"]}
    if st2["lobo"]["worst_fold_iou"] < s2["stop_if_worst_fold_iou_lt"]:
        return stop("stage2", f"worst fold IoU {st2['lobo']['worst_fold_iou']:.3f} < {s2['stop_if_worst_fold_iou_lt']}")
    st2["continue"] = True
    save()

    st3 = decisions["stages"].setdefault("stage3", {"runs": {}})
    for spec in plan["stage3"]["runs"]:
        arm = family if spec["arm"] == "family" else spec["arm"]
        key = f"{arm}-seed{spec['seed']}"
        try:
            st3["runs"][key] = run(None, arm, spec["seed"], spec["max_epochs"], plan["stage3"]["per_run_budget_s"], export=True)
        except TimeoutError:
            st3["runs"][key] = {"skipped": "budget"}
            break
        save()
    s4 = plan["stage4_optional"]
    if total - used_seconds(out) >= s4["only_if_remaining_budget_s_ge"]:
        decisions["stages"]["stage4"] = {"run": run(None, s4["arm"], s4["seed"], s4["max_epochs"], s4["per_run_budget_s"], export=True)}
    else:
        decisions["stages"]["stage4"] = {"skipped": "remaining budget below the optional-stage threshold"}
    decisions["final_state"] = "completed"
    decisions["gpu_seconds_used"] = used_seconds(out)
    save()
    return decisions
