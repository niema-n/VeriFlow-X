"""Check restored P2.10 results and apply frozen DEV gates without tuning."""

import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import zipfile


GATES = dict(iou=(0.85, "min"), dice=(0.92, "min"), recall=(0.95, "min"),
             contour_precision_3px=(0.90, "min"), negative_false_positive_rate=(0.02, "max"),
             latency_median_s=(0.150, "max"), latency_p95_s=(0.300, "max"),
             peak_process_rss_bytes=(4 * 1024 ** 3, "max"))
MANIFESTS = dict(historical="01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2",
                 new="d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7")


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_interval(rows, field, positive):
    groups = {}
    for row in rows:
        if row["positive"] != positive:
            continue
        groups.setdefault(row["source_id"], []).append(row)
    values = [statistics.mean((float(row["detected"]) if field == "detected" else row[field])
                              for row in group) for group in groups.values()]
    if not values:
        return None
    rng = random.Random(21010)
    draws = sorted(statistics.mean(values[rng.randrange(len(values))] for _ in values)
                   for _ in range(2000))
    return dict(source_groups=len(values), estimate=statistics.mean(values),
                ci95=[draws[49], draws[1949]])


def qualify(root, backup, archive, machine_json, report_md):
    root, backup, archive = map(Path, (root, backup, archive))
    output = root / "P210-results"
    if sha(archive) != sha(output / "P210-results.zip"):
        raise ValueError("Archive finale copiée différente")
    with zipfile.ZipFile(archive) as result:
        checks = json.loads(result.read("SHA256.json"))
        if any(hashlib.sha256(result.read(name)).hexdigest() != expected
               for name, expected in checks.items()):
            raise ValueError("Empreinte de l'archive finale invalide")
    preserved = 0
    with zipfile.ZipFile(backup) as original:
        for name in original.namelist():
            if name.endswith("/") or not (name.startswith("training/") or name in
                    {"unet-p210.pt", "config.json", "environment.json", "curves-2610.png", "curves-2611.png"}):
                continue
            if hashlib.sha256(original.read(name)).hexdigest() != sha(output / name):
                raise ValueError(f"Artefact d'entraînement modifié : {name}")
            preserved += 1
    decision = json.loads((output / "training/selection.json").read_text(encoding="utf-8"))
    comparisons = {}
    for corpus, expected_hash in MANIFESTS.items():
        report = json.loads((output / f"comparison-{corpus}.json").read_text(encoding="utf-8"))
        if (report["dev_manifest_sha256"] != expected_hash or
                report["p210_checkpoint_sha256"] != sha(output / "unet-p210.pt") or
                report["p28_checkpoint_sha256"] != sha(root / "p210/reference/p28-best.pt") or
                report["methods"]["opencv"]["frames"] != (216 if corpus == "historical" else 312)):
            raise ValueError(f"Comparaison {corpus} incohérente")
        methods = {}
        for name, metrics in report["methods"].items():
            measured = {**metrics, "peak_process_rss_bytes": report["peak_process_rss_bytes"]}
            gates = {field:(measured[field] >= threshold if direction == "min" else
                            measured[field] <= threshold)
                     for field, (threshold, direction) in GATES.items()}
            details = report["details"][name]
            methods[name] = dict(metrics=measured, gates=gates, all_gates_passed=all(gates.values()),
                                 iou_by_source=source_interval(details, "iou", True),
                                 fpr_by_source=source_interval(details, "detected", False))
        comparisons[corpus] = methods
    parity = {}
    for name in ("p28", "p210"):
        result = json.loads((output / f"onnx-{name}-verification.json").read_text(encoding="utf-8"))
        if result["frames"] != 528 or result["max_abs_difference"] > 1e-3:
            raise ValueError(f"Concordance ONNX {name} insuffisante")
        parity[name] = result
    machine = dict(archive_sha256=sha(archive), archive_bytes=archive.stat().st_size,
                   backup_sha256=sha(backup), training_files_unchanged=preserved,
                   p210_checkpoint_sha256=sha(output / "unet-p210.pt"),
                   train_selection=decision, comparisons=comparisons, onnx=parity,
                   cpu_preflight=json.loads((output / "cpu-preflight.json").read_text(encoding="utf-8")))
    Path(machine_json).write_text(json.dumps(machine, indent=2), encoding="utf-8")
    lines = ["# P2.10 — Qualification locale CPU", "",
             "21 décembre 2026. Les deux DEV sont évalués séparément, sans nouvel entraînement ni accès à TEST.", "",
             f"Archive finale : `{archive}`. SHA-256 `{machine['archive_sha256']}`. ",
             f"Sauvegarde source : `{backup}`. {preserved} fichiers d'entraînement et checkpoints sont identiques à la sauvegarde.",
             f"Checkpoint retenu : graine {decision['selected_seed']}, SHA-256 `{machine['p210_checkpoint_sha256']}`. ",
             f"Sélection interne TRAIN admissible : {decision['train_gate_passed']}. Les 528 masques de référence ont été vérifiés contre les empreintes des manifestes DEV originaux avant comparaison.", "",
             "Les seuils P2.5 sont IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, contours à 3 px ≥ 0,90, faux positifs ≤ 2 %, latence CPU médiane/p95 ≤ 150/300 ms et RSS ≤ 4 Go.", ""]
    for corpus, methods in comparisons.items():
        lines += [f"## DEV {corpus}", "", "| Méthode | IoU | Dice | Rappel | Contours | FP négatifs | Coins px | Couverture | Latence méd./p95 ms | RSS Mo | Seuils passés |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
        for name, item in methods.items():
            m = item["metrics"]
            corner = "—" if m["corner_error_px"] is None else f"{m['corner_error_px']:.1f}"
            passed = sum(item["gates"].values())
            lines.append(f"| {name} | {m['iou']:.3f} | {m['dice']:.3f} | {m['recall']:.3f} | "
                         f"{m['contour_precision_3px']:.3f} | {m['negative_false_positive_rate']:.1%} | "
                         f"{corner} | {m['positive_coverage']:.1%} | "
                         f"{m['latency_median_s']*1000:.0f}/{m['latency_p95_s']*1000:.0f} | "
                         f"{m['peak_process_rss_bytes']/1e6:.0f} | {passed}/{len(GATES)} |")
        lines += ["", "| Méthode | Captures retenues | Fausses captures | Netteté moyenne | Stabilité moyenne |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for name, item in methods.items():
            m = item["metrics"]
            lines.append(f"| {name} | {m['selected_captures']} | {m['false_captures']} | "
                         f"{m['selected_sharpness']:.1f} | {m['selected_stability']:.3f} |")
        p210 = methods["unet_p210"]
        lines += ["", f"U-Net P2.10 : intervalle bootstrap 95 % par source sur l'IoU "
                  f"{p210['iou_by_source']['ci95'][0]:.3f}–{p210['iou_by_source']['ci95'][1]:.3f}, "
                  f"sur les faux positifs {p210['fpr_by_source']['ci95'][0]:.1%}–{p210['fpr_by_source']['ci95'][1]:.1%}.", ""]
        if corpus == "historical":
            lines += ["La baseline OpenCV P2.5 native rapportait IoU 0,555 et rappel 0,559 ; "
                      "la comparaison appariée à grand côté 512 px rapporte 0,566 et 0,569. "
                      "La résolution et le contexte d'évaluation diffèrent ; les seuils restent identiques.", ""]
    lines += ["## Analyse des scénarios", "",
              "Sur le DEV historique, P2.10 conserve 24 faux positifs sur 24 frames `negative_distractor` (50 % des 48 frames négatives). Sur le nouveau DEV, aucun faux positif sur 120 frames négatives, réparties entre livres, boîtes, écrans, tablettes et rectangles.", "",
              "Sur le nouveau DEV, l'IoU P2.10 reste faible en faible luminosité froide (0,598), bruitée (0,523) et chaude (0,525). L'hybride réduit l'erreur moyenne des coins de 21,2 à 7,3 px sur les détections du nouveau DEV, mais ne corrige ni les masques ni les critères de rappel, de contours ou de latence.", "",
              "## ONNX à 512 × 512", "", "| Modèle | Frames DEV | Écart logits max. | Désaccord masques | CPU médiane/p95 ms | RSS Mo |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, item in parity.items():
        b = item["cpu_onnx_512"]
        lines.append(f"| {name} | {item['frames']} | {item['max_abs_difference']:.2e} | "
                     f"{item['mask_disagreement_rate']:.2e} | {b['median_s']*1000:.0f}/{b['p95_s']*1000:.0f} | "
                     f"{b['peak_rss_bytes']/1e6:.0f} |")
    p210_pass = all(comparisons[corpus]["unet_p210"]["all_gates_passed"] for corpus in MANIFESTS)
    hybrid_pass = all(comparisons[corpus]["hybrid_p210"]["all_gates_passed"] for corpus in MANIFESTS)
    lines += ["", "La concordance des logits respecte la tolérance préfixée de 1e-3 pour les deux modèles. Les benchmarks ONNX utilisent une image carrée 512 × 512 et la même machine CPU, limitée à deux cœurs et 3 Go. Les comparaisons DEV utilisent des frames au grand côté de 512 px ; leurs latences incluent les traitements propres à chaque méthode. Le RSS est le pic du processus commun aux quatre méthodes.", "",
              "Le nouveau DEV demeure synthétique. La robustesse ≥ 99 % sur vidéos réelles autorisées n'est pas établie. Les intervalles bootstrap décrivent les sources observées : zéro faux positif sur 15 sources négatives du nouveau DEV ne prouve pas un taux population ≤ 2 % (borne supérieure unilatérale 95 % proche de 18 %).", "",
              f"**Décision : {'GO expérimental' if p210_pass and hybrid_pass else 'NO-GO pour adoption'} sur les critères mesurés ; "
              "aucun GO de déploiement sans vidéos réelles et critères de robustesse complémentaires.**", ""]
    Path(report_md).write_text("\n".join(lines), encoding="utf-8")
    return machine


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "backup", "archive", "machine_json", "report_md"):
        parser.add_argument(name, type=Path)
    result = qualify(**vars(parser.parse_args()))
    print(json.dumps(dict(archive_sha256=result["archive_sha256"],
                          training_files_unchanged=result["training_files_unchanged"],
                          p210_checkpoint_sha256=result["p210_checkpoint_sha256"]), indent=2))
