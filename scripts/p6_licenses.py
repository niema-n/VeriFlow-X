"""P6.10 — inventaire des licences des dépendances Python et npm, généré depuis les métadonnées installées (aucune saisie manuelle).

    python scripts/p6_licenses.py -> docs/v3/LICENCES.md et data/p6/licences.json

Les licences « à examiner » (copyleft faible ou fort, licence inconnue) sont listées ; ce n'est pas un avis juridique.
"""

import json
import os
import re
import sys
from collections import Counter
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE_MODULES = Path(os.environ.get("LOCALAPPDATA", "")) / "VeriFlowX-Node" / "modules-app" / "node_modules"
REVIEW = re.compile(r"(?i)\b(a?gpl|lgpl|mpl|eupl|cddl|epl|sspl|cc-by-sa|unknown|unlicensed)\b|GNU|Mozilla")


def normalise(text: str) -> str:
    text = " ".join((text or "").split())
    return text[:80] if len(text) <= 80 else "texte de licence intégral (voir le paquet)"


def python_licenses() -> list[dict]:
    pinned = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([A-Za-z0-9_.\-]+)==([^\s;]+)", line.strip())
        if match:
            pinned[match.group(1).lower().replace("_", "-")] = match.group(2)
    rows = []
    for dist in metadata.distributions():
        name = (dist.metadata["Name"] or "").lower().replace("_", "-")
        if name not in pinned and name not in {"veriflow-x"}:
            continue
        info = dist.metadata
        classifiers = [c.split("::")[-1].strip() for c in info.get_all("Classifier") or [] if c.startswith("License ::")]
        expression = info.get("License-Expression") or info.get("License") or ""
        licence = normalise(expression) if expression and expression != "UNKNOWN" else (", ".join(classifiers) or "inconnue")
        if licence == "texte de licence intégral (voir le paquet)" and classifiers:
            licence = ", ".join(classifiers)
        rows.append({"package": name, "version": dist.version, "license": licence})
    return sorted(rows, key=lambda r: r["package"])


def npm_licenses() -> list[dict]:
    rows = []
    if not NODE_MODULES.exists():
        return rows
    candidates = []
    roots = [NODE_MODULES] + [d for d in NODE_MODULES.rglob("node_modules") if d.is_dir()]  # dépendances imbriquées comprises
    for root in roots:
        for entry in sorted(root.iterdir()):
            if entry.name.startswith(".") or not entry.is_dir():
                continue
            candidates += sorted(d for d in entry.iterdir() if d.is_dir()) if entry.name.startswith("@") else [entry]
    for folder in candidates:
        manifest = folder / "package.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        licence = data.get("license")
        if licence is None and data.get("licenses"):
            licence = data["licenses"][0].get("type") if isinstance(data["licenses"][0], dict) else data["licenses"][0]
        if isinstance(licence, dict):
            licence = licence.get("type")
        rows.append({"package": data.get("name", folder.name), "version": data.get("version", "?"), "license": str(licence or "inconnue")})
    unique = {(r["package"], r["version"]): r for r in rows}
    return sorted(unique.values(), key=lambda r: r["package"])


def table(rows: list[dict]) -> list[str]:
    counts = Counter(r["license"] for r in rows)
    out = ["| Licence | Paquets |", "|---|--:|"] + [f"| {name} | {count} |" for name, count in counts.most_common()]
    return out


def main() -> None:
    py, npm = python_licenses(), npm_licenses()
    review = [dict(r, ecosystem=eco) for eco, rows in (("python", py), ("npm", npm)) for r in rows if REVIEW.search(r["license"])]
    (ROOT / "data" / "p6").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "p6" / "licences.json").write_text(json.dumps({"python": py, "npm": npm, "a_examiner": review}, indent=1, ensure_ascii=False), encoding="utf-8")
    doc = ["# Licences des dépendances", "",
           "Généré par `scripts/p6_licenses.py` depuis les métadonnées des paquets installés (Python : `requirements.txt` ; npm : `frontend/app`). Inventaire technique, **pas un avis juridique**.", "",
           f"## Python ({len(py)} paquets épinglés)", "", *table(py), "", f"## npm ({len(npm)} paquets distincts installés, dépendances transitives comprises ; `npm ls` en compte davantage car il recompte les paquets partagés)", "", *table(npm), "",
           "## Licences à examiner avant toute redistribution", ""]
    if review:
        doc += ["| Écosystème | Paquet | Version | Licence déclarée |", "|---|---|---|---|"] + [f"| {r['ecosystem']} | {r['package']} | {r['version']} | {r['license']} |" for r in review]
    else:
        doc.append("Aucune.")
    doc += ["", "## Données, modèles et logiciels non Python/npm", "",
            "| Élément | Licence / droits | Remarque |", "|---|---|---|",
            "| Tesseract OCR 5 et données `fra`, `eng` | Apache 2.0 | installé dans l'image Docker |",
            "| EasyOCR et modèles de reconnaissance | Apache 2.0 (code) | modèles copiés depuis le volume de démonstration, non redistribués par le dépôt |",
            "| PyMuPDF (MuPDF) | **AGPL-3.0 ou licence commerciale** | à examiner avant toute distribution ou service en réseau ouvert à des tiers |",
            "| CORD v2 (30 tickets) | CC BY 4.0 | échantillon de test, jamais mêlé aux factures |",
            "| IEB v1 | CC BY | jeu public de factures (benchmark OCR) |",
            "| SmartDoc 2015 (segmentation) | usage de recherche, voir les conditions officielles | archive hors dépôt ; non redistribuée |",
            "| Open Images (négatifs) | licences individuelles vérifiées une à une (46 négatifs) | `data/p212_public_proxy_v2/negatives*.json` |",
            "| SROIE | droits d'usage non établis | **non téléchargé** |", "",
            "Le dépôt ne contient **aucun fichier `LICENSE`** : le choix de la licence du projet relève de son auteur (décision listée dans la checklist de livraison).", ""]
    (ROOT / "docs" / "v3" / "LICENCES.md").write_text("\n".join(doc), encoding="utf-8")
    print(f"python {len(py)} · npm {len(npm)} · à examiner {len(review)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
