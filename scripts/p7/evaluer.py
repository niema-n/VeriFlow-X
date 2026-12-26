"""P7.B1-B2.4 — comparaison avant/après sur les mêmes documents. Aucune base, aucun réseau.

Exécution (un système par processus, pour des mesures de mémoire séparées) :
  python -m scripts.p7.evaluer run <v1|v2> <DEV|EVAL> <sortie.jsonl> [--format png,jpg] [--source synth,ieb]
Résumé (agrégats seulement) :
  python -m scripts.p7.evaluer resume <rows.jsonl> [...]
Le détail par document n'est à consulter que pour DEV.
"""
from __future__ import annotations

import argparse
import collections
import difflib
import hashlib
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

from scripts.p1_ocr.ocr_metrics import cer, wer

FIELDS = ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc",
          "currency")
CRITICAL = ("invoice_date", "subtotal_ht", "vat_amount", "total_ttc", "currency")
IEB_FIELDS = {"vendor_name": "supplier", "invoice_number": "invoice_number", "invoice_date": "invoice_date",
              "currency": "currency", "subtotal": "subtotal_ht", "tax": "vat_amount", "total": "total_ttc"}
SPLIT_SEED = "P112-generalisation-2026-12-22"
CORPUS, IEB = Path("/corpus"), Path("/ieb")


def ieb_split(doc_id):
    return "EVAL" if int(hashlib.sha256(f"{SPLIT_SEED}:{doc_id}".encode()).hexdigest()[:8], 16) % 10 < 4 else "DEV"


def documents(split, sources):
    found = []
    if "synth" in sources:
        for d in json.loads((CORPUS / "manifeste.json").read_text(encoding="utf-8"))["documents"]:
            if d["split"] == split:
                found.append({**d, "source": "synth", "file": CORPUS / d["path"], "scored": list(FIELDS)})
    if "ieb" in sources:
        for d in json.loads((IEB / "corpus-manifeste.json").read_text(encoding="utf-8"))["documents"]:
            expected = d.get("expected")
            if d["source"] != "ieb-v1" or not expected or ieb_split(d["doc_id"]) != split:
                continue
            fields = {IEB_FIELDS[k]: (None if expected.get(k) is None else str(expected[k]))
                      for k in expected.get("scored", IEB_FIELDS) if k in IEB_FIELDS}
            found.append({"id": d["doc_id"], "source": "ieb", "file": IEB / d["chemin"],
                          "format": "pdf_native" if d["format"] == "pdf" else d["format"],
                          "quality": d.get("categorie"), "family": d.get("categorie"), "lang": "en",
                          "currency": d.get("devise"), "expected": fields, "scored": list(fields),
                          "lines": expected.get("lines") or []})
    return found


def run_v1(path):
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.field_verification_service import verify_extraction_fields
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document
    from backend.app.services.line_item_extraction_service import extract_line_items

    extraction = extract_hybrid_document(path)
    fields = verify_extraction_fields(extract_invoice_fields(extraction["text"]), extraction)
    lines = extract_line_items(path)["lines"] if path.suffix.lower() == ".pdf" else []
    return extraction["text"], fields, lines, {}


def run_v2(path):
    from backend.app.services.document_analysis_service import analyze

    result = analyze(path)
    table = result["table"] or {}
    return result["extraction"]["text"], result["fields"], table.get("lines", []), {
        "decisions": result["analysis"]["decisions"], "table_status": table.get("status")}


def run(system, split, output, formats, sources):
    import resource

    runner = run_v1 if system == "v1" else run_v2
    selected = [d for d in documents(split, sources) if not formats or d["format"] in formats]
    with output.open("w", encoding="utf-8") as stream:
        for index, document in enumerate(selected):
            started = time.perf_counter()
            row = {key: document.get(key) for key in ("id", "source", "format", "quality", "family", "lang",
                                                      "currency", "expected", "scored")}
            row.update(system=system, split=split, expected_lines=document["lines"])
            try:
                text, fields, lines, extra = runner(document["file"])
                row.update(extra, error=None, got={name: fields.get(name) for name in FIELDS},
                           lines=[{"description": l.get("description"), "amount": l.get("line_total"),
                                   "qualified": l.get("qualified")} for l in lines],
                           verification=fields.get("verification", {}).get("fields"))
                if document.get("text") and document["format"] != "pdf_native":
                    row.update(cer=cer(document["text"], text), wer=wer(document["text"], text))
            except Exception as failure:  # la robustesse se mesure
                row.update(error=f"{type(failure).__name__}: {failure}"[:300], got=dict.fromkeys(FIELDS), lines=[])
            row["seconds"] = round(time.perf_counter() - started, 3)
            row["peak_mb"] = round((resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                                    + resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss) / 1024)
            stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            stream.flush()
            print(f"{index + 1}/{len(selected)} {row['seconds']}s", file=sys.stderr, flush=True)


def verdict(field, expected, got):
    from scripts.v2_phase0.benchmark_v1 import egal

    if expected is None:
        return "correct_absent" if got is None else "wrong"
    if got is None:
        return "abstention"
    key = {"supplier": "vendor_name", "customer": "vendor_name", "subtotal_ht": "subtotal", "vat_amount": "tax",
           "total_ttc": "total"}.get(field, field)
    return "correct" if egal(key, expected, got) else "wrong"


def line_counts(expected, produced):
    remaining = list(produced)
    hit = described = 0
    for line in expected:
        amount = Decimal(str(line["amount"])).quantize(Decimal("0.01"))
        for index, other in enumerate(remaining):
            if other["amount"] is not None and Decimal(other["amount"]).quantize(Decimal("0.01")) == amount:
                hit += 1
                ratio = difflib.SequenceMatcher(None, str(line["description"]).casefold(),
                                                str(other["description"] or "").casefold()).ratio()
                described += ratio >= 0.8
                del remaining[index]
                break
    return hit, described


def summarise(rows):
    out = {"documents": len(rows), "errors": sum(bool(r["error"]) for r in rows)}
    counts = collections.Counter()
    per_field = collections.defaultdict(collections.Counter)
    critical_wrong = perfect = 0
    lines = collections.Counter()
    for r in rows:
        clean = True
        for field in r["scored"]:
            result = verdict(field, r["expected"].get(field), r["got"].get(field))
            counts[result] += 1
            per_field[field][result] += 1
            clean &= result in ("correct", "correct_absent")
            critical_wrong += result == "wrong" and field in CRITICAL
        perfect += clean
        if r["expected_lines"]:
            hit, described = line_counts(r["expected_lines"], r["lines"])
            lines.update(expected=len(r["expected_lines"]), produced=len(r["lines"]), hit=hit, described=described)
        qualified = [l for l in r["lines"] if l.get("qualified")]
        if qualified:
            lines.update(qualified=len(qualified), qualified_hit=line_counts(r["expected_lines"], qualified)[0])
    present = counts["correct"] + counts["abstention"] + counts["wrong"]
    asserted = counts["correct"] + counts["wrong"]
    recall = counts["correct"] / present if present else None
    precision = counts["correct"] / asserted if asserted else None
    out.update(fields=sum(counts.values()), **{k: counts[k] for k in ("correct", "wrong", "abstention",
                                                                      "correct_absent")})
    out.update(recall=recall and round(recall, 3), precision=precision and round(precision, 3),
               f1=round(2 * precision * recall / (precision + recall), 3) if precision and recall else None,
               abstention_rate=round(counts["abstention"] / present, 3) if present else None,
               wrong_rate=round(counts["wrong"] / asserted, 4) if asserted else None,
               critical_wrong=critical_wrong, perfect_documents=perfect)
    if lines:
        p = lines["hit"] / lines["produced"] if lines["produced"] else 0
        rc = lines["hit"] / lines["expected"] if lines["expected"] else 0
        out["lines"] = {**lines, "precision": round(p, 3), "recall": round(rc, 3),
                        "f1": round(2 * p * rc / (p + rc), 3) if p + rc else 0}
    times = sorted(r["seconds"] for r in rows)
    out["latency_median_s"] = times[len(times) // 2]
    out["latency_p95_s"] = times[min(len(times) - 1, int(0.95 * len(times)))]
    out["peak_mb"] = max(r["peak_mb"] for r in rows)
    errors = [r for r in rows if "cer" in r]
    if errors:
        out["cer"] = round(sum(r["cer"] for r in errors) / len(errors), 3)
        out["wer"] = round(sum(r["wer"] for r in errors) / len(errors), 3)
        out["cer_documents"] = len(errors)
    out["by_field"] = {field: dict(c) for field, c in sorted(per_field.items())}
    return out


def report(paths):
    rows = [json.loads(line) for path in paths for line in Path(path).read_text(encoding="utf-8").splitlines()]
    groups = {}
    for r in rows:
        image = r["format"] != "pdf_native"
        keys = [("tout",), ("support", "image_ou_scan" if image else "pdf_natif"), ("format", r["format"]),
                ("langue", r["lang"]), ("qualite", r["quality"]), ("gabarit", r["family"]),
                ("devise", r["currency"])]
        for key in keys:
            groups.setdefault((r["system"], r["split"], r["source"], *key), []).append(r)
    return {"/".join(str(part) for part in key): summarise(value) for key, value in sorted(groups.items(), key=str)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("run", "resume"))
    parser.add_argument("arguments", nargs="+")
    parser.add_argument("--format", default="")
    parser.add_argument("--source", default="synth,ieb")
    args = parser.parse_args()
    if args.command == "run":
        system, split, output = args.arguments
        run(system, split, Path(output), set(filter(None, args.format.split(","))), args.source.split(","))
    else:
        print(json.dumps(report(args.arguments), indent=1, ensure_ascii=False))
