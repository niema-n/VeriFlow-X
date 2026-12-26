"""P1.5 — audit des erreurs affirmées de la Phase 0 (lecture seule, aucune base de données).

Relit le détail du benchmark de référence, réextrait le texte des documents fautifs avec la chaîne V1
inchangée et consigne la provenance : extrait de texte autour de la valeur, avertissements et
requires_review. Le texte extrait est écrit hors dépôt.
Usage : python -B audit_erreurs_p15.py <projet> <racine_phase0> <fichier_detail.jsonl>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CHAMPS = {"vendor_name": "supplier", "invoice_number": "invoice_number", "invoice_date": "invoice_date",
          "currency": "currency", "subtotal": "subtotal_ht", "tax": "vat_amount", "total": "total_ttc"}


def contexte(texte: str, motif: re.Pattern, largeur: int = 60) -> list[str]:
    return [texte[max(0, m.start() - largeur):m.end() + largeur].replace("\n", " ⏎ ")
            for m in motif.finditer(texte)][:6]


def main(projet: Path, racine: Path, detail: Path) -> None:
    sys.path.insert(0, str(projet))
    from backend.app.services import field_extraction_service as fx
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    manifeste = {d["doc_id"]: d for d in json.loads((racine / "corpus-manifeste.json").read_text("utf-8"))["documents"]}
    fautifs = []
    for ligne in detail.read_text("utf-8").splitlines():
        r = json.loads(ligne)
        for champ, issue in (r.get("champs") or {}).items():
            if issue == "faux":
                fautifs.append((r, champ))
    sortie = racine / "p15" / "audit"
    (sortie / "textes").mkdir(parents=True, exist_ok=True)
    rapport, cache = [], {}
    for r, champ in fautifs:
        d = manifeste[r["doc_id"]]
        if r["doc_id"] not in cache:
            ext = extract_hybrid_document(racine / d["chemin"])
            cache[r["doc_id"]] = ext
            (sortie / "textes" / (r["doc_id"].replace("/", "__") + ".txt")).write_text(ext["text"], "utf-8")
        ext = cache[r["doc_id"]]
        texte = ext["text"].replace("\r\n", "\n").replace(" ", " ").replace(" ", " ")
        champs = fx.extract_invoice_fields(ext["text"])
        if champ == "invoice_date":
            prov = [m.group(0).replace("\n", " ⏎ ") for m in fx.DATE_LABEL.finditer(texte)]
            autres = re.findall(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{4}\b", texte)
        elif champ == "currency":
            prov = contexte(texte, re.compile(fx.CURRENCY, re.IGNORECASE), 40)
            autres = sorted(set(re.findall(r"\b(?:USD|ZAR|NAD|GBP|ZMW|EUR|MAD)\b|[$£€]|\bR ?\d", texte)))
        else:
            prov = contexte(texte, fx.LABELS, 50)
            autres = [m.group(0) for m in fx.MONEY.finditer(texte)][:10]
        rapport.append({
            "doc_id": r["doc_id"], "categorie": r["categorie"], "format": r["format"],
            "chemin_extraction": "easyocr" if ext["ocr_pages"] else "pymupdf",
            "champ": champ, "attendu": d["expected"][champ], "obtenu": champs[CHAMPS[champ]],
            "provenance": prov, "indices_texte": autres,
            "requires_review": champs["requires_review"], "warnings": champs["warnings"],
            "amounts_consistent": champs["amounts_consistent"],
            "autres_champs": {k: champs[k] for k in ("subtotal_ht", "vat_amount", "total_ttc", "currency",
                                                       "invoice_date")},
        })
        print(r["doc_id"], champ, flush=True)
    (sortie / "audit-18-erreurs.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
