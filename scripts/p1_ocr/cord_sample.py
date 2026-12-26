"""P1.9 : échantillon léger de CORD v2 (split test uniquement, CC BY 4.0) via l'API datasets-server (pas de parquet de 234 Mo).

Produit un manifeste de tickets de caisse (document_class="receipt") avec texte de référence reconstruit depuis
valid_line[].words[].text, total attendu (gt_parse.total.total_price), SHA-256 des images. Usage : cord_sample.py OUT_DIR [N]
Évaluation seule : aucune donnée CORD n'entre dans un réglage de l'extracteur (split test, jamais utilisé en développement).
"""
import hashlib, json, sys
from pathlib import Path

import requests

API = "https://datasets-server.huggingface.co/rows"
DATASET, SPLIT = "naver-clova-ix/cord-v2", "test"


def reference_text(gt):
    lines = []
    for line in sorted(gt.get("valid_line", []), key=lambda l: min(min(w["quad"]["y1"], w["quad"]["y3"]) for w in l["words"]) if l["words"] else 0):
        words = sorted(line["words"], key=lambda w: w["quad"]["x1"])
        lines.append(" ".join(w["text"] for w in words))
    return "\n".join(lines)


def fetch(out_dir, n=30):
    out = Path(out_dir); (out / "images").mkdir(parents=True, exist_ok=True)
    docs = []
    for offset in range(0, n, 100):
        r = requests.get(API, params={"dataset": DATASET, "config": "default", "split": SPLIT, "offset": offset, "length": min(100, n - offset)}, timeout=90).json()
        for item in r["rows"]:
            idx = item["row_idx"]; row = item["row"]
            img = requests.get(row["image"]["src"], timeout=90).content
            path = out / "images" / f"cord-test-{idx:03d}.jpg"; path.write_bytes(img)
            gt = json.loads(row["ground_truth"])
            total = (gt["gt_parse"].get("total") or {}).get("total_price")
            docs.append({"doc_id": f"cord-test-{idx:03d}", "document_class": "receipt", "group": "cord_receipt", "chemin": f"images/{path.name}",
                         "sha256": hashlib.sha256(img).hexdigest(), "bytes": len(img), "reference_text": reference_text(gt), "expected_total": total, "expected": {}})
    manifest = {"source": "naver-clova-ix/cord-v2", "split": SPLIT, "licence": "CC BY 4.0", "attribution": "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing (Park et al., NAVER CLOVA)",
                "use": "evaluation seule, aucun réglage ; tickets de caisse, jamais évalués comme des factures", "root": str(out), "documents": docs}
    (out / "cord-manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"documents": len(docs), "bytes": sum(d["bytes"] for d in docs)}


if __name__ == "__main__":
    print(fetch(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 30))
