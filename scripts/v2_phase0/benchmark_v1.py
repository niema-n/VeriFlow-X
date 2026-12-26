"""Phase 0 — benchmark de référence de la chaîne d'extraction V1 (aucune modification du code V1).

Pour chaque document du manifeste :
  validate_document_file -> extract_hybrid_document (PyMuPDF / EasyOCR) -> extract_invoice_fields
  -> extract_line_items (A1).
Mesures : temps par étape (perf_counter), RSS maximal (échantillonnage psutil 10 ms), champs
correct / faux / abstention contre la vérité terrain, lignes (appariement glouton par montant au
centime), statut A1, échecs (exception) et rejets de validation.

Règles de comparaison (documentées dans le protocole) :
  - montants : égalité Decimal au centime, signe compris ;
  - dates : égalité ISO AAAA-MM-JJ ;
  - n° de facture : casse et espaces ignorés ;
  - fournisseur : minuscules, ponctuation retirée, formes juridiques courantes retirées ;
  - devise : code ISO exact ;
  - champ None = abstention, jamais comptée comme juste.
Aucune base de données, aucun réseau, aucun document de uploads/.
Usage : python -B benchmark_v1.py <projet> <racine_phase0> [filtre_source|-] [--garde]
  --garde : applique aussi field_verification_service (P1.5) sur le même texte ; le détail
            contient alors les scores V1 bruts (champs_v1) et après garde-fous (champs).
"""
from __future__ import annotations

import json
import os
import platform
import re
import statistics
import sys
import threading
import time
import traceback
import unicodedata
from decimal import Decimal
from pathlib import Path

import psutil

CHAMPS = {  # clé vérité terrain -> clé V1
    "vendor_name": "supplier", "invoice_number": "invoice_number", "invoice_date": "invoice_date",
    "currency": "currency", "subtotal": "subtotal_ht", "tax": "vat_amount", "total": "total_ttc",
}
MONTANTS = {"subtotal", "tax", "total"}
FORMES = r"\b(ltd|limited|llc|inc|co|company|corp|sarl|sas|sa|gmbh|ag|bv|nv|pty|cc|plc|srl|spa|cie|et)\b"


class Pic:
    def __init__(self):
        self.proc = psutil.Process()
        self.max = 0
        self._stop = threading.Event()

    def __enter__(self):
        self.max = self.proc.memory_info().rss
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def _run(self):
        while not self._stop.wait(0.01):
            self.max = max(self.max, self.proc.memory_info().rss)

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        self.max = max(self.max, self.proc.memory_info().rss)


def norm_fournisseur(v: str) -> str:
    v = unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode().lower()
    v = re.sub(r"[^\w\s]", " ", v)
    v = re.sub(FORMES, " ", v)
    return " ".join(v.split())


def egal(cle: str, attendu, obtenu) -> bool:
    if cle in MONTANTS:
        try:
            return Decimal(str(obtenu)).quantize(Decimal("0.01")) == Decimal(str(attendu)).quantize(Decimal("0.01"))
        except Exception:
            return False
    if cle == "invoice_number":
        return re.sub(r"\s", "", str(obtenu)).lower() == re.sub(r"\s", "", str(attendu)).lower()
    if cle == "vendor_name":
        return norm_fournisseur(str(obtenu)) == norm_fournisseur(str(attendu))
    return str(obtenu) == str(attendu)


def score_lignes(attendues: list, obtenues: list) -> dict:
    restantes = list(obtenues)
    vp = 0
    for a in attendues:
        cibles = [Decimal(str(a["amount"])).quantize(Decimal("0.01"))]
        cibles += [Decimal(str(x)).quantize(Decimal("0.01")) for x in a.get("alt_amounts") or []]
        for i, o in enumerate(restantes):
            try:
                m = Decimal(str(o.get("line_total"))).quantize(Decimal("0.01"))
            except Exception:
                continue
            if m in cibles:
                vp += 1
                del restantes[i]
                break
    return {"attendues": len(attendues), "obtenues": len(obtenues), "vp": vp}


def main(projet: Path, racine: Path, filtre: str | None, garde: bool = False) -> None:
    sys.path.insert(0, str(projet))
    from backend.app.services import ocr_service
    from backend.app.services.document_file_service import validate_document_file
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document
    from backend.app.services.line_item_extraction_service import extract_line_items
    if garde:
        from backend.app.services.field_verification_service import verify_extraction_fields

    manifeste = json.loads((racine / "corpus-manifeste.json").read_text(encoding="utf-8"))
    docs = [d for d in manifeste["documents"] if not filtre or d["source"] == filtre]
    horodatage = time.strftime("%Y%m%d-%H%M%S")
    prefixe = "benchmark-p15-garde" if garde else "benchmark-v1"
    (racine / "resultats").mkdir(exist_ok=True)
    sortie = racine / "resultats" / f"{prefixe}-{horodatage}.jsonl"

    proc = psutil.Process()
    rss_initial = proc.memory_info().rss
    t0 = time.perf_counter()
    with Pic() as pic_modele:
        ocr_service.get_ocr_reader()
    chargement_modele = time.perf_counter() - t0

    with sortie.open("w", encoding="utf-8") as f:
        for n, d in enumerate(docs, 1):
            chemin = racine / d["chemin"]
            r = {"doc_id": d["doc_id"], "source": d["source"], "format": d["format"], "rendu": d.get("rendu"),
                 "categorie": d.get("categorie"), "type_document": d.get("type_document")}
            try:
                with Pic() as pic:
                    t = time.perf_counter()
                    validate_document_file(chemin)
                    r["t_validation"] = time.perf_counter() - t
                    t = time.perf_counter()
                    ext = extract_hybrid_document(chemin)
                    r["t_texte"] = time.perf_counter() - t
                    t = time.perf_counter()
                    champs = extract_invoice_fields(ext["text"])
                    r["t_champs"] = time.perf_counter() - t
                    r["t_garde"] = 0.0
                    champs_v1 = champs
                    if garde:
                        t = time.perf_counter()
                        champs = verify_extraction_fields(champs_v1, ext)
                        r["t_garde"] = time.perf_counter() - t
                    t = time.perf_counter()
                    lignes = extract_line_items(chemin)
                    r["t_lignes"] = time.perf_counter() - t
                r["rss_max"] = pic.max
                r["t_total"] = r["t_validation"] + r["t_texte"] + r["t_champs"] + r["t_garde"] + r["t_lignes"]
                r["statut"] = "ok"
                r["pages"] = ext["page_count"]
                r["pages_ocr"] = ext["ocr_pages"]
                r["longueur_texte"] = len(ext["text"])
                r["champs_obtenus"] = {k: champs.get(k) for k in CHAMPS.values()}
                r["requires_review_champs"] = champs["requires_review"]
                if garde:
                    r["champs_obtenus_v1"] = {k: champs_v1.get(k) for k in CHAMPS.values()}
                    r["requires_review_v1"] = champs_v1["requires_review"]
                    r["verification"] = {k: {"statut": v["status"], "raisons": v["reasons"]}
                                         for k, v in champs["verification"]["fields"].items()}
                r["a1_statut"] = lignes["status"]
                r["a1_abstention"] = lignes.get("abstention_reason")
                exp = d.get("expected")
                if exp:
                    for cle_sortie, source in (("champs", champs), ("champs_v1", champs_v1)):
                        if cle_sortie == "champs_v1" and not garde:
                            continue
                        scores = {}
                        for cle, cle_v1 in CHAMPS.items():
                            if cle not in exp.get("scored", CHAMPS) or exp.get(cle) is None:
                                continue
                            obtenu = source.get(cle_v1)
                            scores[cle] = "abstention" if obtenu is None else (
                                "correct" if egal(cle, exp[cle], obtenu) else "faux")
                        r[cle_sortie] = scores
                    if exp.get("lines"):
                        r["lignes"] = score_lignes(exp["lines"], lignes.get("lines") or [])
            except Exception as e:  # noqa: BLE001 — un échec est une mesure, pas un arrêt
                nom = type(e).__name__
                r["statut"] = "rejet_validation" if nom == "InvalidDocument" else "echec"
                r["erreur"] = f"{nom}: {str(e)[:200]}"
                if r["statut"] == "echec":
                    r["trace"] = traceback.format_exc(limit=3)[-600:]
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            f.flush()
            print(f"[{n}/{len(docs)}] {d['doc_id']} {r['statut']} {r.get('t_total', 0):.2f}s", flush=True)

    resume = resumer(sortie)
    if garde:
        resume["avant_garde_meme_passage"] = resumer(sortie, cle="champs_v1")
    resume["environnement"] = {
        "python": platform.python_version(), "os": platform.platform(), "cpu": platform.processor(),
        "threads_logiques": os.cpu_count(), "ram_go": round(psutil.virtual_memory().total / 2**30, 1),
        "rss_initial_mo": round(rss_initial / 2**20), "chargement_easyocr_s": round(chargement_modele, 2),
        "rss_apres_modele_mo": round(pic_modele.max / 2**20)}
    resume["fichier_detail"] = sortie.name
    (sortie.with_suffix(".resume.json")).write_text(json.dumps(resume, ensure_ascii=False, indent=1),
                                                     encoding="utf-8")
    print(json.dumps(resume, ensure_ascii=False, indent=1))


def pct(a, b):
    return None if not b else round(100 * a / b, 1)


def stats(v):
    if not v:
        return None
    v = sorted(v)
    return {"n": len(v), "median_s": round(statistics.median(v), 3),
            "p95_s": round(v[min(len(v) - 1, int(0.95 * len(v)))], 3), "max_s": round(v[-1], 3),
            "total_s": round(sum(v), 1)}


def resumer(chemin: Path, cle: str = "champs") -> dict:
    lignes = [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines()]
    groupes = {}
    for r in lignes:
        mode = "ocr" if r.get("pages_ocr") else ("texte_natif" if r["statut"] == "ok" else "n/a")
        for g in ("global", f"source:{r['source']}", f"format:{r['format']}", f"chemin:{mode}",
                  f"categorie:{r.get('categorie')}"):
            groupes.setdefault(g, []).append(r)
    res = {}
    for g, rs in sorted(groupes.items()):
        ok = [r for r in rs if r["statut"] == "ok"]
        par_champ = {}
        for r in ok:
            for c, s in (r.get(cle) or {}).items():
                par_champ.setdefault(c, {"correct": 0, "faux": 0, "abstention": 0})[s] += 1
        tot = {k: sum(v[k] for v in par_champ.values()) for k in ("correct", "faux", "abstention")}
        n_champs = sum(tot.values())
        lig = [r["lignes"] for r in ok if "lignes" in r]
        vp, att, obt = (sum(x[k] for x in lig) for k in ("vp", "attendues", "obtenues"))
        prec, rapp = (vp / obt if obt else 0.0), (vp / att if att else 0.0)
        a1 = {}
        for r in ok:
            a1[r["a1_statut"]] = a1.get(r["a1_statut"], 0) + 1
        res[g] = {
            "documents": len(rs), "ok": len(ok),
            "echecs": sum(r["statut"] == "echec" for r in rs),
            "rejets_validation": sum(r["statut"] == "rejet_validation" for r in rs),
            "temps_total_doc": stats([r["t_total"] for r in ok]),
            "temps_texte": stats([r["t_texte"] for r in ok]),
            "temps_lignes": stats([r["t_lignes"] for r in ok]),
            "rss_max_mo": round(max((r["rss_max"] for r in ok), default=0) / 2**20),
            "champs_evalues": n_champs,
            "champs_exactitude_pct": pct(tot["correct"], n_champs),
            "champs_abstention_pct": pct(tot["abstention"], n_champs),
            "champs_faux_pct": pct(tot["faux"], n_champs),
            "precision_si_reponse_pct": pct(tot["correct"], tot["correct"] + tot["faux"]),
            "par_champ": par_champ,
            "docs_tous_champs_justes": sum(1 for r in ok if r.get(cle)
                                           and all(s == "correct" for s in r[cle].values())),
            "docs_annotes": sum(1 for r in ok if r.get(cle)),
            "temps_garde": stats([r.get("t_garde", 0.0) for r in ok]),
            "lignes": {"attendues": att, "obtenues": obt, "vp": vp, "precision": round(prec, 3),
                       "rappel": round(rapp, 3),
                       "f1_micro": round(2 * prec * rapp / (prec + rapp), 3) if prec + rapp else 0.0},
            "a1_statuts": a1,
            "revue_requise_champs_pct": pct(sum(r.get("requires_review_champs", False) for r in ok), len(ok)),
        }
    return res


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--garde"]
    filtre = args[2] if len(args) > 2 and args[2] != "-" else None
    main(Path(args[0]).resolve(), Path(args[1]).resolve(), filtre, "--garde" in sys.argv)
