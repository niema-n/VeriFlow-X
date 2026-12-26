"""T3 — recette de bout en bout par l'API sur une pile ISOLÉE : import, OCR, champs, lignes, preuves, anomalies,
correction et validation humaines.

    python -m scripts.p7.campagne <admin.json> <dossier_campagne> <DEV|RECETTE> <resultat.json>
"""

import collections
import json
import sys
import time
import uuid
from pathlib import Path

from scripts.p6_recette import Client, invoices, submit, wait_batch
from scripts.p7.evaluer import verdict
from scripts.p7.prepare_e2e import account

FIELDS = ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc", "currency")


def amounts(values):
    return sorted(f"{float(v):.2f}" for v in values if v not in (None, ""))


def main(admin_file, folder, split, output):
    config = json.loads(Path(admin_file).read_text(encoding="utf-8"))
    admin = Client(config["base_url"], config["username"], config["password"])
    run = uuid.uuid4().hex[:5]
    _, operator = account(admin, "operator", run)
    _, validator = account(admin, "validator", run)
    documents = [d for d in json.loads((Path(folder) / "references.json").read_text(encoding="utf-8"))
                 if d["split"] == split]
    groups = collections.defaultdict(list)
    for d in documents:
        groups[d["expected"]["supplier"]].append(d)
    started, jobs = time.monotonic(), {}
    for supplier, group in groups.items():  # import multifournisseur : un lot par fournisseur
        files = [(f"{run}-{d['id']}.pdf", (Path(folder) / d["path"]).read_bytes(), "application/pdf") for d in group]
        batch = submit(operator, files, supplier=supplier)
        batch_id = batch.get("batch_id") or batch.get("id")
        wait_batch(operator, batch_id)
        for item in operator.get(f"/api/v1/batches/{batch_id}/items?limit=100").json()["items"]:
            jobs[item["name"].removesuffix(".pdf").removeprefix(f"{run}-")] = item
    elapsed = time.monotonic() - started
    rows, totals = [], collections.Counter()
    records = {record["document_id"]: record for record in invoices(operator)}
    for d in documents:
        job = jobs.get(d["id"], {})
        row = {"id": d["id"], "template": d["template"], "scan": d["scan"], "case": d["case"], "status": job.get("status")}
        totals["documents"] += 1
        document_id = job.get("document_id")
        if job.get("status") != "succeeded" or document_id not in records:
            totals["import_failed"] += 1
            rows.append(row)
            continue
        totals["imported"] += 1
        record = records[document_id]
        shown = operator.get(f"/api/v1/documents/{document_id}/text-provenance").json()
        views = {item["name"]: item for item in shown["fields"]}
        row["duration_ms"] = shown["run"]["duration_ms"]
        row["fields"] = {}
        for name in FIELDS:
            result = verdict(name, d["expected"][name], record["fields"].get(name))
            totals[f"field_{result}"] += 1
            row["fields"][name] = result
            if result == "correct":
                totals["asserted_correct"] += 1
                totals["with_area"] += bool((views[name].get("evidence") or {}).get("value_area"))
        flagged = any("HT + TVA" in message for message in record["anomalies"])
        if d["case"] == "inconsistent":
            totals["inconsistent"] += 1
            totals["inconsistent_flagged"] += flagged or record["fields"].get("total_ttc") is None
        elif flagged:
            totals["false_anomaly"] += 1
        review = operator.send("POST", f"/api/v1/documents/{document_id}/line-review").json()
        got = [line["line_total"] for line in review.get("lines", [])]
        expected = amounts(line["amount"] for line in d["lines"])
        remaining = list(amounts(got))
        hit = 0
        for amount in expected:
            if amount in remaining:
                remaining.remove(amount)
                hit += 1
        totals.update(lines_expected=len(expected), lines_read=len(got), lines_exact=hit,
                      lines_with_area=sum(any(c.get("area") for c in line["cells"].values()) for line in review.get("lines", [])))
        admissible = review["controls"]["admissible"]
        row["lines"] = {"expected": len(expected), "read": len(got), "exact": hit, "admissible": admissible}
        totals["reviews_admissible"] += admissible
        if admissible and hit == len(expected) == len(got):
            done = validator.send("POST", f"/api/v1/documents/{document_id}/line-review/validate",
                                  json={"expected_version": review["version"]})
            totals["reviews_validated"] += done.status_code == 200
        elif admissible:
            totals["admissible_but_wrong"] += 1
        rows.append(row)
    # correction humaine d'un champ et d'une ligne sur le premier document importé
    target = next((r for r in rows if r.get("lines")), None)
    if target:
        document_id = jobs[target["id"]]["document_id"]
        record = records[document_id]
        corrected = operator.send("PATCH", f"/api/v1/invoices/{record['invoice_id']}/correct", json={
            "field_name": "customer_name", "new_value": "Client relu en recette", "reason": "recette T3",
            "expected_value": record["fields"]["customer"]})
        again = operator.send("POST", f"/api/v1/documents/{document_id}/analyze-and-save")
        review = operator.get(f"/api/v1/documents/{document_id}/line-review").json()
        if review["status"] == "validated":
            review = validator.send("POST", f"/api/v1/documents/{document_id}/line-review/reopen",
                                    json={"expected_version": review["version"], "reason": "recette T3"}).json()
        edited = operator.send("PATCH", f"/api/v1/documents/{document_id}/line-review/lines/1", json={
            "changes": {"description": "Désignation relue"}, "reason": "recette T3", "expected_version": review["version"]})
        totals.update(correction_field=corrected.status_code == 200, reanalysis_refused=again.status_code == 409,
                      correction_line=edited.status_code == 200)
    summary = {"split": split, "seconds": round(elapsed, 1), "totals": dict(totals), "documents": rows}
    Path(output).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"seconds": summary["seconds"], **summary["totals"]}))
    for row in rows:
        bad = {k: v for k, v in row.get("fields", {}).items() if v not in ("correct", "correct_absent")}
        if split == "DEV" and (bad or row.get("status") != "succeeded"):
            print(row["id"], row.get("status"), bad, row.get("lines"))


if __name__ == "__main__":
    main(*sys.argv[1:5])
