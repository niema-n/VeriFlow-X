"""Phase 0 — essai de téléchargement isolé et plafonné du jeu public
Invoice Extraction Benchmark v1 (drew-ipp/invoice-extraction-benchmark, CC-BY-4.0).

- Révision figée (commit HF) pour la reproductibilité.
- Plafond dur de 50 Mo : arrêt avant dépassement.
- Seuls corpus/, scorer/ et les fichiers de licence/citation sont récupérés.
- Les fichiers sont des données non fiables : écrits dans un dossier dédié,
  jamais exécutés. Vérification SHA-256 contre corpus/v1/manifest.json.

Usage : python -I telecharger_ieb.py <dossier_cible>
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO = "drew-ipp/invoice-extraction-benchmark"
REVISION = "446bab08662790cb39457792243bff5704373b95"
PLAFOND = 50 * 1024 * 1024
UA = {"User-Agent": "VeriFlowX-Phase0-audit"}
GARDER = ("corpus/", "scorer/")
FICHIERS_RACINE = {"DATA_LICENSE", "LICENSE", "README.md", "CITATION.cff"}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def main(cible: Path) -> int:
    racine = cible / REVISION[:12]
    racine.mkdir(parents=True, exist_ok=True)
    meta = json.loads(get(f"https://huggingface.co/api/datasets/{REPO}/revision/{REVISION}?blobs=true"))
    a_prendre = [s for s in meta["siblings"]
                 if s["rfilename"].startswith(GARDER) or s["rfilename"] in FICHIERS_RACINE]
    prevu = sum(s.get("size") or 0 for s in a_prendre)
    print(f"fichiers={len(a_prendre)} octets_prevus={prevu}")
    if prevu > PLAFOND:
        print("REFUS : dépasse le plafond de 50 Mo")
        return 2
    total = 0
    for s in a_prendre:
        nom = s["rfilename"]
        dest = (racine / nom).resolve()
        if racine.resolve() not in dest.parents:
            raise SystemExit(f"chemin refusé : {nom}")
        data = get(f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{nom}")
        total += len(data)
        if total > PLAFOND:
            raise SystemExit("plafond de 50 Mo atteint, arrêt")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    print(f"octets_telecharges={total}")

    manifest = json.loads((racine / "corpus/v1/manifest.json").read_text(encoding="utf-8"))
    docs = manifest["documents"] if isinstance(manifest, dict) and "documents" in manifest else manifest
    ok = ko = absent = 0
    for d in docs:
        chemin = racine / "corpus/v1" / d["file"] if "file" in d else racine / "corpus/v1" / d["file_name"]
        if not chemin.exists():
            absent += 1
            continue
        if hashlib.sha256(chemin.read_bytes()).hexdigest() == d["sha256"]:
            ok += 1
        else:
            ko += 1
            print("SHA256 DIFFERENT :", chemin.name)
    rapport = {"repo": REPO, "revision": REVISION, "fichiers": len(a_prendre),
               "octets": total, "documents_manifest": len(docs),
               "sha256_ok": ok, "sha256_ko": ko, "absents": absent}
    (cible / "verification-ieb.json").write_text(json.dumps(rapport, indent=2), encoding="utf-8")
    print(json.dumps(rapport))
    return 0 if ko == 0 and absent == 0 else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
