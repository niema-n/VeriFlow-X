"""P6.3–P6.4 — tableaux et graphiques de consolidation scientifique, produits UNIQUEMENT à partir des fichiers de mesures existants.

Aucune valeur n'est saisie à la main : chaque barre vient d'un fichier de `data/` (cité sous chaque figure). Graphiques en SVG (sans dépendance).
    python scripts/p6_gen_science.py        -> docs/v3/figures/*.svg et docs/v3/P6-tables-scientifiques.md
"""

import csv
import json
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FIG = ROOT / "docs" / "v3" / "figures"
PALETTE = ["#4f46e5", "#0d9488", "#d97706", "#64748b", "#be123c"]


def bars(title: str, rows: list[tuple[str, list[tuple[str, float | None]]]], vmax: float, threshold=None, threshold_label="", fmt="{:.3f}", note="") -> str:
    """Barres horizontales groupées. rows = [(étiquette, [(série, valeur), ...])]."""
    series = [s for s, _ in rows[0][1]]
    left, width, bar_h, gap = 260, 520, 16, 12
    group_h = bar_h * len(series) + gap
    height = 70 + group_h * len(rows) + (30 if len(series) > 1 else 0) + (24 if note else 0)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{left + width + 90}" height="{height}" font-family="Segoe UI, Arial, sans-serif" font-size="12" role="img" aria-label="{escape(title)}">',
           f'<rect width="100%" height="100%" fill="#ffffff"/><text x="12" y="22" font-size="14" font-weight="600" fill="#0f172a">{escape(title)}</text>']
    if len(series) > 1:
        for i, name in enumerate(series):
            out.append(f'<rect x="{12 + i * 150}" y="34" width="10" height="10" fill="{PALETTE[i]}"/><text x="{28 + i * 150}" y="43" fill="#334155">{escape(name)}</text>')
    y0 = 56 if len(series) > 1 else 40
    for r, (label, values) in enumerate(rows):
        y = y0 + r * group_h
        out.append(f'<text x="{left - 8}" y="{y + bar_h * len(series) / 2 + 4}" text-anchor="end" fill="#0f172a">{escape(label)}</text>')
        for i, (_, value) in enumerate(values):
            yy = y + i * bar_h
            if value is None:
                out.append(f'<text x="{left + 4}" y="{yy + 12}" fill="#94a3b8">non mesuré</text>')
                continue
            w = max(1.0, min(value, vmax) / vmax * width)
            out.append(f'<rect x="{left}" y="{yy}" width="{w:.1f}" height="{bar_h - 3}" rx="2" fill="{PALETTE[i]}"/>'
                       f'<text x="{left + w + 5:.1f}" y="{yy + 11}" fill="#334155">{fmt.format(value)}</text>')
    bottom = y0 + group_h * len(rows)
    out.append(f'<line x1="{left}" y1="{y0 - 4}" x2="{left}" y2="{bottom}" stroke="#94a3b8"/>')
    if threshold is not None:
        x = left + threshold / vmax * width
        out.append(f'<line x1="{x:.1f}" y1="{y0 - 6}" x2="{x:.1f}" y2="{bottom}" stroke="#be123c" stroke-width="1.5" stroke-dasharray="5 3"/>'
                   f'<text x="{x:.1f}" y="{bottom + 14}" text-anchor="middle" fill="#be123c">{escape(threshold_label)}</text>')
    if note:
        out.append(f'<text x="12" y="{height - 8}" fill="#64748b" font-size="11">{escape(note)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def md_table(path: Path) -> list[list[str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and not re.match(r"^\|[-: |]+\|$", line):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    out_md = ["# P6 — Tables scientifiques générées", "",
              "Fichier **généré** par `scripts/p6_gen_science.py` à partir des mesures de `data/` (aucune valeur saisie à la main). Chaque figure cite sa source.", ""]

    # 1. OCR factures (P1.15) ----------------------------------------------------------------------------------------------------------
    header, *body = md_table(DATA / "p1_ocr/final/p115-table.md")
    ocr = {(r[0], r[1]): dict(zip(header, r)) for r in body}
    keys = [("tesseract", "False"), ("tesseract-psm6", "False"), ("easyocr", "False")]
    labels = {"tesseract": "Tesseract (psm 3)", "tesseract-psm6": "Tesseract (psm 6)", "easyocr": "EasyOCR"}
    (FIG / "ocr-factures-cer-wer.svg").write_text(bars("OCR sur factures (28 pages) : taux d'erreur (plus bas = mieux)",
        [(labels[k[0]], [("CER", num(ocr[k]["CER"])), ("WER", num(ocr[k]["WER"]))]) for k in keys], 0.6, fmt="{:.3f}",
        note="Source : data/p1_ocr/final/p115-table.md"), encoding="utf-8")
    (FIG / "ocr-factures-latence.svg").write_text(bars("OCR sur factures : latence médiane par page (s, CPU)",
        [(labels[k[0]], [("médiane", num(ocr[k]["Latence méd./p95 (s)"].split("/")[0])), ("p95", num(ocr[k]["Latence méd./p95 (s)"].split("/")[1]))]) for k in keys], 30, fmt="{:.2f} s",
        note="Source : data/p1_ocr/final/p115-table.md"), encoding="utf-8")
    out_md += ["## 1. OCR sur factures (corpus P1 : documents synthétiques VeriFlow + jeu public IEB, 28 pages)", "",
               "| Moteur | CER | WER | F1 mots | Champs justes | Faux | Abstention | Latence méd./p95 (s) | RAM pic (Mo) |", "|---|--:|--:|--:|--:|--:|--:|--:|--:|"]
    for k in keys:
        r = ocr[k]
        out_md.append(f"| {labels[k[0]]} | {r['CER']} | {r['WER']} | {r['F1 mots']} | {r['Champs justes']} | {r['Faux']} | {r['Abstention']} | {r['Latence méd./p95 (s)']} | {r['RAM pic (Mo)']} |")
    out_md += ["", "![CER et WER](figures/ocr-factures-cer-wer.svg)", "", "![Latence](figures/ocr-factures-latence.svg)", ""]

    # 2. CORD tickets ---------------------------------------------------------------------------------------------------------------------
    header, *body = md_table(DATA / "p1_ocr/p19-cord/cord-table.md")
    cord = {r[0]: dict(zip(header, r)) for r in body}
    (FIG / "ocr-tickets-cord.svg").write_text(bars("OCR sur 30 tickets CORD v2 (photos de tickets, PAS des factures) : CER",
        [(labels.get(k, k), [("CER", num(v["CER"]))]) for k, v in cord.items()], 1.0, fmt="{:.3f}", note="Source : data/p1_ocr/p19-cord/cord-table.md"), encoding="utf-8")
    out_md += ["## 2. OCR sur tickets de caisse (CORD v2, CC BY 4.0, 30 tickets du split test — jamais mêlés aux factures)", "", "| Moteur | CER | WER | Latence méd./p95 (s) | RAM pic (Mo) |", "|---|--:|--:|--:|--:|"]
    for k, v in cord.items():
        out_md.append(f"| {labels.get(k, k)} | {v['CER']} | {v['WER']} | {v['Latence méd./p95 (s)']} | {v['RAM pic (Mo)']} |")
    out_md += ["", "![CORD](figures/ocr-tickets-cord.svg)", ""]

    # 3. U-Net VAL (T1–T4) et références -------------------------------------------------------------------------------------------------
    rows = list(csv.DictReader((DATA / "p212_public_proxy_v2/p214-comparison.csv").open(encoding="utf-8")))
    val = {r["method"]: r for r in rows if r["partition"] == "VAL"}
    arms = {}
    for arm in ("T1", "T2", "T3", "T4"):
        seeds = [val[k] for k in val if k.startswith(arm)]
        arms[arm] = {"iou": sum(float(s["iou"]) for s in seeds) / len(seeds), "contour": sum(float(s["contour"]) for s in seeds) / len(seeds),
                     "recall": sum(float(s["recall"]) for s in seeds) / len(seeds)}
    vrows = [(f"{a} (moyenne de 2 graines)", [("IoU", arms[a]["iou"]), ("contour 3 px", arms[a]["contour"])]) for a in arms]
    vrows += [(name, [("IoU", float(val[k]["iou"])), ("contour 3 px", float(val[k]["contour"]))]) for name, k in (("OpenCV", "opencv"), ("U-Net P2.8", "p28"), ("U-Net P2.10", "p210"))]
    (FIG / "unet-val-t1-t4.svg").write_text(bars("Segmentation sur VAL public (SmartDoc, étiquettes officielles non revues par un humain)", vrows, 1.0,
        threshold=0.85, threshold_label="seuil IoU 0,85 (gelé)", note="Source : data/p212_public_proxy_v2/p214-comparison.csv — contour : seuil gelé 0,90 (jamais atteint)"), encoding="utf-8")
    out_md += ["## 3. Segmentation U-Net / OpenCV sur VAL public (partition de sélection, 6 documents physiques)", "",
               "| Méthode | IoU | Dice | Rappel | Précision | Contour 3 px | FP / négatifs | Erreur de coin moy. (px) |", "|---|--:|--:|--:|--:|--:|--:|--:|"]
    for k, r in val.items():
        out_md.append(f"| {k} | {r['iou']} | {r['dice']} | {r['recall']} | {r['precision']} | {r['contour']} | {r['false_positives']}/{r['negatives']} | {r['corner_error_px_mean'] or '—'} |")
    out_md += ["", "Seuils gelés (jamais modifiés) : IoU ≥ 0,85 · Dice ≥ 0,92 · rappel ≥ 0,95 · contour 3 px ≥ 0,90 · faux positifs ≤ 2 % · latence médiane ≤ 0,15 s, p95 ≤ 0,30 s · RAM ≤ 4 Go.", "",
               "![VAL](figures/unet-val-t1-t4.svg)", ""]

    # 4. Écart de domaine : le candidat figé selon la partition ----------------------------------------------------------------------------
    pick = lambda part, method: next(r for r in rows if r["partition"] == part and r["method"] == method)
    gap = [("VAL public (SmartDoc)", [("candidat T2", float(pick("VAL", "T2-2613")["iou"])), ("OpenCV", float(pick("VAL", "opencv")["iou"]))]),
           ("DEV public (fond encombré, consommé)", [("candidat T2", float(pick("DEV_public", "candidate_onnx")["iou"])), ("OpenCV", float(pick("DEV_public", "opencv")["iou"]))]),
           ("DEV synthétique (historique)", [("candidat T2", float(pick("DEV_synthetic_historical", "candidate_T2-2613_onnx_pad_top_left")["iou"])), ("OpenCV", float(pick("DEV_synthetic_historical", "opencv_stored_P2.10_run_rectangular_route")["iou"]))]),
           ("DEV synthétique (nouveau)", [("candidat T2", float(pick("DEV_synthetic_new", "candidate_T2-2613_onnx_pad_top_left")["iou"])), ("OpenCV", float(pick("DEV_synthetic_new", "opencv_stored_P2.10_run_rectangular_route")["iou"]))])]
    (FIG / "unet-ecart-de-domaine.svg").write_text(bars("Candidat figé (T2, graine 2613) : IoU selon la partition — l'écart de domaine", gap, 1.0, threshold=0.85,
        threshold_label="seuil 0,85", note="Source : data/p212_public_proxy_v2/p214-comparison.csv"), encoding="utf-8")
    out_md += ["## 4. Écart de domaine du candidat figé (T2, graine 2613)", "", "| Partition | Nature des données | IoU candidat | IoU OpenCV |", "|---|---|--:|--:|"]
    nature = ["publique (SmartDoc), étiquettes officielles non revues", "publique, fond encombré jamais appris ; **déjà consommée** (plus indépendante)", "synthétique", "synthétique"]
    for (label, values), n in zip(gap, nature):
        out_md.append(f"| {label} | {n} | {values[0][1]:.3f} | {values[1][1]:.3f} |")
    out_md += ["", "![Écart de domaine](figures/unet-ecart-de-domaine.svg)", ""]

    # 5. ONNX FP32 / INT8 et résolutions ---------------------------------------------------------------------------------------------------
    p216 = list(csv.DictReader((DATA / "p212_public_proxy_v2/p216-finalise.csv").open(encoding="utf-8")))
    lat = [(f"{r['size']} px {r['precision'].upper()}", [("latence médiane, 4 threads (s)", float(r["median_s_4t"])), ("p95, 4 threads (s)", float(r["p95_s_4t"]))]) for r in p216]
    (FIG / "onnx-latence.svg").write_text(bars("Inférence ONNX CPU (modèle seul) : latence selon la résolution et la précision", lat, 0.5, threshold=0.15,
        threshold_label="seuil médiane 0,15 s", fmt="{:.3f}", note="Source : data/p212_public_proxy_v2/p216-finalise.csv (le pipeline complet 1080p mesure 0,29 s, voir P2.14)"), encoding="utf-8")
    acc = [(f"{r['size']} px {r['precision'].upper()}", [("IoU VAL", float(r["iou"])), ("accord des masques avec FP32", float(r["mask_iou_vs_fp32"]))]) for r in p216]
    (FIG / "onnx-precision-resolution.svg").write_text(bars("Précision selon la résolution et la quantification INT8", acc, 1.0, threshold=0.85, threshold_label="seuil IoU 0,85",
        note="Source : p216-finalise.csv — INT8 rejeté : désaccord de masques 7,0 % à 512 px (règle gelée : ≤ 1 %)"), encoding="utf-8")
    out_md += ["## 5. ONNX CPU : résolutions et quantification INT8 (candidat T2 figé)", "",
               "| Résolution | Précision | IoU VAL | Contour | Médiane 4 thr (s) | p95 4 thr (s) | Taille (Mo) | Accord masque / FP32 | Pixels en désaccord |", "|--:|---|--:|--:|--:|--:|--:|--:|--:|"]
    for r in p216:
        out_md.append(f"| {r['size']} | {r['precision']} | {r['iou']} | {r['contour']} | {r['median_s_4t']} | {r['p95_s_4t']} | {r['model_MB']} | {r['mask_iou_vs_fp32']} | {r['disagree_px_ratio_mean']} |")
    int8 = json.loads((DATA / "p212_public_proxy_v2/p217-int8-admissibility-legacy-candidate.json").read_text(encoding="utf-8"))
    out_md += ["", f"**Admissibilité INT8 (règle gelée P2.17, {int8['frames']} images positives de VAL)** : perte d'IoU {int8['iou_loss']:+.3f}, perte de rappel {int8['recall_loss']:+.3f}, "
               f"**désaccord moyen de masque {int8['mean_mask_disagreement'] * 100:.1f} % de la surface de page** (limite 1 %) → `admissible = {str(int8['admissible']).lower()}`. "
               "La colonne « pixels en désaccord » ci-dessus est rapportée à l'image entière (fond compris) : le même désaccord y paraît plus faible car la page n'occupe qu'une fraction de l'image ; les deux mesures ne sont pas comparables directement. "
               "La latence INT8 est meilleure, mais la règle de désaccord prime : **INT8 rejeté**."]
    out_md += ["", "![Latence ONNX](figures/onnx-latence.svg)", "", "![Précision et résolution](figures/onnx-precision-resolution.svg)", ""]

    # 6. Prétraitement : lecture de data/p1_ocr/p17-experiments.json est qualitative (voir le rapport) -------------------------------------
    (ROOT / "docs" / "v3" / "P6-tables-scientifiques.md").write_text("\n".join(out_md) + "\n", encoding="utf-8")
    print(f"{len(list(FIG.glob('*.svg')))} figures et P6-tables-scientifiques.md écrits")


if __name__ == "__main__":
    main()
