"""P6.2 — rapport lisible de la recette, généré depuis data/p6/recette-report.json (verdicts et preuves mesurées, rien de saisi à la main)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fmt(value, limit=260):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    report = json.loads((ROOT / "data" / "p6" / "recette-report.json").read_text(encoding="utf-8"))
    out = ["# Recette métier — résultats mesurés", "",
           f"Généré par `scripts/p6_gen_recette_md.py` depuis `data/p6/recette-report.json` (exécution `{report['run']}`, pile Docker vierge, politique OCR : {report['ocr_policy']}).",
           f"**Bilan : {report['summary']['pass']} étapes réussies, {report['summary']['fail']} en échec.** Documents fictifs ; webcam simulée ; fournisseurs de synchronisation simulés (aucune connexion réelle).", "",
           "| Étape | Parcours | Verdict | Durée (s) | Preuve mesurée |", "|---|---|---|--:|---|"]
    for r in report["results"]:
        proof = fmt(r.get("evidence")) if r["verdict"] == "PASS" else f"**{r.get('error', '')[:200]}**"
        out.append(f"| {r['id']} | {r['title']} | {'✅ PASS' if r['verdict'] == 'PASS' else '❌ FAIL'} | {r['seconds']} | `{proof.replace('|', '/')}` |")
    out += ["", "Ce que la recette **ne** prouve **pas** : exactitude sur factures réelles, connexions OAuth réelles, webcam physique (voir `P6-checklist-validations-utilisateur.md`).", ""]
    (ROOT / "docs" / "v3" / "P6-recette-resultats.md").write_text("\n".join(out), encoding="utf-8")
    print(report["summary"])


if __name__ == "__main__":
    main()
