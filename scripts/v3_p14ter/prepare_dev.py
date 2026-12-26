"""Stage the three previously used DEV cohorts with a single annotation schema."""

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(root, filename, sha=None):
    if Path(filename).name != filename:
        raise ValueError(filename)
    path = root / filename
    if path.resolve().parent != root.resolve() or (sha and digest(path) != sha):
        raise ValueError(f"Fichier DEV inattendu : {path}")
    return path


def prepare(local, destination):
    destination.mkdir()
    manifest = []

    def add(cohort, path, annotation, fields, lines):
        shutil.copyfile(path, destination / path.name)
        manifest.append(dict(cohort=cohort, file=path.name, sha256=digest(path),
                             annotation_sha256=digest(annotation), fields=fields, lines=lines))

    p14 = local / "VeriFlowX-P14-eval" / "dev"
    for label in sorted(p14.glob("p14d-*.json")):
        path, = [p for p in p14.glob(label.stem + ".*") if p.suffix in {".pdf", ".png", ".jpg"}]
        gold = load(label)
        add("p14", path, label, gold["fields"], gold["lines"])

    p19 = local / "VeriFlowX-P19-qualification"
    for row in load(p19 / "partition.json")["documents"]:
        path = checked(p19 / "reserve", row["file"], row["sha256"])
        label = checked(p19 / "reserve", row["annotation"], row["annotation_sha256"])
        gold = load(label)
        add("p19", path, label, gold["fields"], gold["lines"])

    p20 = local / "VeriFlowX-P20-qualification"
    for row in load(p20 / "partition.json")["cases"]:
        path = checked(p20 / "reserve", row["file"], row["sha256"])
        label = checked(p20 / "reserve", row["annotation"], row["annotation_sha"])
        gold = load(label)
        fields = dict(vendor_name=gold["vendor"], invoice_number=gold["invoice_id"],
                      invoice_date=gold["date"], currency=gold["currency"], subtotal=gold["subtotal"],
                      tax=gold["vat_amount"], total=gold["total"])
        lines = [(item["description"], item["quantity"], item["amount"]) for item in gold["line_items"]]
        add("p20", path, label, fields, lines)

    if len({row["sha256"] for row in manifest}) != len(manifest):
        raise ValueError("Document DEV dupliqué")
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                                               encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    prepare(Path(os.environ["LOCALAPPDATA"]), parser.parse_args().destination)
