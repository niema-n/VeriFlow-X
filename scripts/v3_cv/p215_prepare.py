"""P2.15 preparation CLI: extract the 60 off-diagonal TRAIN/VAL-document videos from the archive already on disk,
select frames with the frozen protocol, assemble manifest-p215.json (no DEV row, ever) and the distractor bank."""

import argparse
import json
import os
from pathlib import Path

from scripts.v3_cv.p212_public_v2 import CORPUS, META, sha_file
from scripts.v3_cv.p212_smartdoc_inventory import extract
from scripts.v3_cv import p215_data as d

BASE = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P212-public"
CORPUS15 = BASE / "corpus-p215"


def plan():
    e = json.loads((BASE / "extraction-evidence.json").read_text(encoding="utf-8"))
    return {"doc_split": e["doc_split"], "bg_split": e["bg_split"]}


def base_rows():
    gone = {x["id"] for x in json.loads((META / "exclusions-v2.json").read_text(encoding="utf-8"))["excluded"]}
    rows = []
    for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]:
        if r["split"] == "DEV" or r["id"] in gone:
            continue  # DEV is sealed: its rows are not even copied
        r = dict(r)
        r["document"] = r["source_id"] if r["positive"] else None
        rows.append(r)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("extract", "manifest", "bank", "qual-extract", "qual-manifest"))
    a = ap.parse_args()
    p = plan()
    if a.stage == "extract":
        pairs = set(d.needed_pairs(p))
        archive = BASE / "smartdoc-full" / "testDataset.tar.gz"
        keep = {f"testDataset/{b}/{doc}.avi" for b, doc in pairs} | {f"testDataset/{b}/{doc}.gt.xml" for b, doc in pairs}
        written = extract(archive, BASE / "extract-p215", lambda n: n in keep)
        print(json.dumps({"pairs": len(pairs), "files": len(written)}))
    elif a.stage == "qual-extract":
        # P2.17 independent qualification set: the 6 DEV documents on backgrounds 01-04, never trained on, never scored
        # (DEV frames on background05 were scored once in P2.14 and are not independent any more).
        import re
        mem = [m["name"] for m in json.loads((BASE / "smartdoc-full" / "inventory-members.json").read_text(encoding="utf-8"))["members"]]
        keep = {n for n in mem if p["doc_split"].get(re.search(r"/([a-z]+\d+)\.", n)[1] if re.search(r"/([a-z]+\d+)\.", n) else "") == "DEV"
                and re.search(r"background0[1-4]/", n) and n.endswith((".avi", ".gt.xml"))}
        written = extract(BASE / "smartdoc-full" / "testDataset.tar.gz", BASE / "extract-qual", lambda n: n in keep)
        print(json.dumps({"files": len(written)}))
    elif a.stage == "qual-manifest":
        seed = [dict(r, document=r["source_id"]) for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["split"] == "DEV" and r["positive"]]
        qplan = {"doc_split": {k: ("QUAL" if v == "DEV" else v) for k, v in p["doc_split"].items()}, "bg_split": p["bg_split"]}
        rows = d.build_extra_rows(BASE / "extract-qual", BASE / "corpus-qual", qplan, seed)
        for r in rows:
            r["origin"] = "p217_qual_dev_documents_backgrounds_01_04"
        manifest = {"schema": "P217-qualification-set", "status": "SEALED until the P2.17 freeze: extracted and hashed only, never viewed, trained on or scored",
                    "documents": sorted({r["document"] for r in rows}), "backgrounds": sorted({r["background"] for r in rows}),
                    "frame_selection": "protocol-v2.1 rules, de-duplication seeded with the DEV frames of the same documents", "frames": rows}
        (META / "manifest-qual.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        print(len(rows), "frames", len(manifest["documents"]), "documents", manifest["backgrounds"])
    elif a.stage == "manifest":
        base = base_rows()
        new = d.build_extra_rows(BASE / "extract-p215", CORPUS15, p, base)
        frames = base + new
        assert not any(r["split"] == "DEV" for r in frames)
        counts = {}
        for r in frames:
            if r["positive"]:
                key = (r["split"], r["background"])
                counts[key] = counts.get(key, 0) + 1
        manifest = {"schema": "P215-manifest", "sealed": "DEV rows (30 positives, 7 negatives) and every video of the 6 DEV documents are excluded",
                    "protocol": "frame selection and de-duplication of protocol-v2.1, seeded with the frames already kept",
                    "base_manifest_sha256": sha_file(META / "manifest-v2.json"), "exclusions_sha256": sha_file(META / "exclusions-v2.json"),
                    "new_pairs": 60, "frames": frames}
        (META / "manifest-p215.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        print(json.dumps({f"{s}/{b[-2:]}": n for (s, b), n in sorted(counts.items())}), len(new), "new frames")
    else:
        manifest = json.loads((META / "manifest-p215.json").read_text(encoding="utf-8"))["frames"]
        v2 = {r["id"]: r for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
        rows = [v2[r["id"]] for r in manifest if not r["positive"]]
        bank = d.build_distractor_bank(rows, CORPUS, CORPUS15 / "distractors")
        print(len(bank), "distractor objects from", len({b["author_group"] for b in bank}), "TRAIN authors")


if __name__ == "__main__":
    main()
