"""P1.8 : précision / rappel / F1 par champ et par moteur, depuis les lignes déjà mesurées (data/p1_ocr/final/*.json).

Définitions (par champ, garde P1.5 active) : TP = valeur juste ; FP = valeur fausse ; FN = abstention ou valeur absente.
précision = TP/(TP+FP) (indéfinie si le moteur ne rend rien) ; rappel = TP/(TP+FP+FN) ; F1 = 2PR/(P+R). Micro-moyenne = somme des comptes.
Sortie : JSON + tableau Markdown. Usage : p18_field_prf.py OUT_JSON OUT_MD FICHIER...
"""
import collections, json, sys
from pathlib import Path


def prf(counts):
    tp, fp, fn = counts["correct"], counts["wrong"], counts["abstention"] + counts.get("other", 0)
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fp + fn) if tp + fp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def analyse(files):
    out = {}
    for f in files:
        run = json.loads(Path(f).read_text(encoding="utf-8"))
        key = f"{run['engine']}:{run['preprocess']}"
        per = collections.defaultdict(collections.Counter)
        per_group = collections.defaultdict(collections.Counter)
        for row in run["rows"]:
            for field, verdict in (row.get("fields") or {}).items():
                v = verdict if verdict in ("correct", "wrong", "abstention") else "other"
                per[field][v] += 1; per["__micro__"][v] += 1
                per_group[row["group"]][v] += 1
        out[key] = {"fields": {k: prf(c) for k, c in sorted(per.items())}, "groups": {k: prf(c) for k, c in sorted(per_group.items())}}
    return out


def markdown(res):
    fmt = lambda v: "-" if v is None else f"{v:.2f}"
    lines = []
    for key, r in res.items():
        lines += [f"\n**{key}**\n", "| Champ | TP | FP | FN | Précision | Rappel | F1 |", "|---|---:|---:|---:|---:|---:|---:|"]
        for k, v in r["fields"].items():
            lines.append(f"| {'micro' if k == '__micro__' else k} | {v['tp']} | {v['fp']} | {v['fn']} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1'])} |")
    return "\n".join(lines)


if __name__ == "__main__":
    res = analyse(sys.argv[3:])
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1), encoding="utf-8")
    Path(sys.argv[2]).write_text(markdown(res), encoding="utf-8")
    print(markdown(res))
