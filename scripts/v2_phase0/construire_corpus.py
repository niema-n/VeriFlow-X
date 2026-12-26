"""Phase 0 — construit le corpus d'évaluation versionné et son manifeste.

Sources :
  1. synthétique VeriFlow : PDF générés par les constructeurs des tests B1/B2
     (outil P2 p2_generer_pdf.py), plus des rendus raster (PNG) des factures pour
     exercer le chemin OCR. Vérité terrain connue par construction.
  2. ieb-v1 : Invoice Extraction Benchmark v1 (CC-BY-4.0), déjà téléchargé et
     vérifié par telecharger_ieb.py (révision figée).

Aucun document de uploads/ n'est lu. Aucune base de données n'est utilisée.
Usage : python -B construire_corpus.py <projet> <racine_phase0>
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pymupdf

CORPUS_VERSION = "v2-phase0-corpus-1"
IEB_REV = "446bab086627"

FACTURE_OK = {"lines": [{"description": "Vis inox M6 x 20", "amount": 30.00},
                        {"description": "Rondelle plate", "amount": 8.00}],
              "subtotal": 38.00, "tax": 7.60, "total": 45.60}
FACTURE_SUR = {"lines": [{"description": "Vis inox M6 x 20", "amount": 30.00},
                         {"description": "Rondelle plate", "amount": 10.00}],
               "subtotal": 40.00, "tax": 8.00, "total": 48.00}
COMMUN = {"vendor_name": "Synthetix Fournitures P2", "customer_name": "VeriFlow Essais P2",
          "invoice_date": "2026-11-15", "currency": "EUR", "document_type": "invoice"}
FACTURES = {
    "facture-nominale": ("F2026P0001", FACTURE_OK),
    "facture-surfacturee": ("F2026P0002", FACTURE_SUR),
    "facture-concurrence": ("F2026P0003", FACTURE_OK),
    "facture-instantane": ("F2026P0004", FACTURE_OK),
}
SCORED = ["vendor_name", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generer_synthetique(projet: Path, dossier: Path) -> list[dict]:
    pdf_dir = dossier / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DATABASE_URL": "sqlite+pysqlite:///:memory:", "PYTHONIOENCODING": "utf-8",
           "PYTHONPATH": str(projet)}
    env.pop("VERIFLOW_ENV_FILE", None)
    outil = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-Dev" / "outils" / "p2_generer_pdf.py"
    # cwd neutre (comme P2) : le .env du dépôt n'est jamais lu.
    subprocess.run([sys.executable, "-B", str(outil), str(projet), str(pdf_dir)], check=True, env=env,
                   cwd=str(dossier))
    entrees = []
    for pdf in sorted(pdf_dir.glob("*.pdf")):
        stem = pdf.stem
        kind = "invoice" if stem in FACTURES else ("purchase_order" if "commande" in stem else "delivery_note")
        expected = None
        if stem in FACTURES:
            number, montants = FACTURES[stem]
            expected = {**COMMUN, "invoice_number": number, **montants, "scored": SCORED}
        entrees.append(entree("synthetique-veriflow", pdf, dossier, stem, kind, "pdf_native", expected,
                              "interne (généré, aucune donnée réelle)"))
        if stem in FACTURES and stem in ("facture-nominale", "facture-surfacturee"):
            # Rendus raster : même vérité terrain, chemin OCR EasyOCR.
            for dpi in (150, 300):
                png = dossier / "raster" / f"{stem}-{dpi}dpi.png"
                png.parent.mkdir(parents=True, exist_ok=True)
                with pymupdf.open(pdf) as doc:
                    doc[0].get_pixmap(dpi=dpi).save(png)
                entrees.append(entree("synthetique-veriflow", png, dossier, f"{stem}-{dpi}dpi", kind,
                                      f"raster_{dpi}dpi", expected, "interne (rendu du PDF synthétique)"))
    return entrees


def entree(source, path: Path, base: Path, doc_id, kind, render, expected, licence) -> dict:
    return {"doc_id": f"{source}/{doc_id}", "source": source, "licence": licence,
            "chemin": str(path.relative_to(base.parent)).replace("\\", "/"),
            "format": path.suffix.lower().lstrip("."), "octets": path.stat().st_size,
            "sha256": sha256(path), "type_document": kind, "rendu": render,
            "categorie": "synthetique", "annotation": expected is not None,
            "split": "eval", "expected": expected}


def charger_ieb(racine: Path) -> list[dict]:
    base = racine / "datasets" / "ieb-v1" / IEB_REV / "corpus" / "v1"
    entrees = []
    for ligne in (base / "metadata.jsonl").read_text(encoding="utf-8").splitlines():
        d = json.loads(ligne)
        p = base / d["file_name"]
        if sha256(p) != d["sha256"]:
            raise SystemExit(f"SHA-256 incohérent : {p}")
        entrees.append({
            "doc_id": f"ieb-v1/{d['doc_id']}", "source": "ieb-v1",
            "licence": "CC-BY-4.0 (c) 2026 InvoiceParser Pro",
            "chemin": str(p.relative_to(racine)).replace("\\", "/"),
            "format": p.suffix.lower().lstrip("."), "octets": p.stat().st_size, "sha256": d["sha256"],
            "type_document": d.get("kind"), "rendu": d.get("render"), "categorie": d.get("category"),
            "difficulte": d.get("difficulty"), "pages": d.get("pages"), "devise": d.get("currency"),
            "annotation": True,
            # IEB ne publie qu'un split « test » : tout est évaluation, jamais entraînement.
            "split": "eval", "expected": d["expected"]})
    return entrees


def main(projet: Path, racine: Path) -> None:
    synth = generer_synthetique(projet, racine / "corpus-synthetique")
    ieb = charger_ieb(racine)
    manifeste = {"version": CORPUS_VERSION, "documents": synth + ieb}
    out = racine / "corpus-manifeste.json"
    out.write_text(json.dumps(manifeste, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print("documents", len(manifeste["documents"]))
    print(Counter((d["source"], d["format"]) for d in manifeste["documents"]))
    print("manifeste", out, sha256(out))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
