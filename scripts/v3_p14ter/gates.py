"""Apply the frozen P1.3 thresholds to DEV measurements."""

import argparse
from fractions import Fraction
import json
from pathlib import Path

from .prepare_dev import load


def evaluate(baseline, hybrid, *, isolated_replay):
    if baseline["mode"] != "baseline" or hybrid["mode"] != "hybrid":
        raise ValueError("Ordre attendu : baseline, hybride")
    if baseline["dev_manifest_sha256"] != hybrid["dev_manifest_sha256"]:
        raise ValueError("Les deux campagnes doivent partager le même manifeste DEV")
    if [row["file"] for row in baseline["documents"]] != [row["file"] for row in hybrid["documents"]]:
        raise ValueError("Les deux campagnes doivent partager les mêmes documents dans le même ordre")
    v2, candidate = baseline["groups"], hybrid["groups"]
    overall, images = candidate["all"], candidate["image"]
    lines = images["lines"]
    def exact_accuracy(group):
        counts = group["fields"]
        return Fraction(counts.get("correct", 0), sum(counts.values()))

    gain = exact_accuracy(images) - exact_accuracy(v2["image"])
    required_gain = Fraction(1, 5)
    peak_bytes = max(overall["peak_rss_bytes"], hybrid["cold"]["peak_rss_bytes"])
    latency = overall["wall_per_page_s"]
    cold = hybrid["cold"]
    gates = {
        "G1": overall["financial_false"] == 0 and overall["financial_false"] <= v2["all"]["financial_false"],
        "G2": images["accuracy"] >= .8 and gain >= required_gain,
        "G3": images["coverage"] >= .8 and (images["precision"] or 0) >= .98,
        "G4": lines["expected"] >= 100 and lines["f1"] >= .8 and lines["unsupported_amounts"] == 0,
        "G5": peak_bytes <= 12_000_000_000,
        "G6": (latency["median"] <= 120 and latency["p95"] <= 240
               and cold["seconds"] / cold["pages"] <= 120),
        "G7": (overall["pages_done"] / overall["pages"] >= .95 and not cold["error"]
               and not any((row["error"] or "").startswith("TimeoutError") for row in hybrid["documents"])),
        # No dedicated layout model: the licence clause for that model is inapplicable.
        # Attestation is made after checking isolated execution and the V2 source footprint.
        "G8": isolated_replay,
    }
    if all(gates.values()):
        decision = "GO adoption"
    elif (all(gates[key] for key in ("G1", "G5", "G7", "G8"))
          and gain >= required_gain and images["accuracy"] < .8):
        decision = "GO partiel"
    else:
        decision = "NO-GO"
    return dict(scope="DEV", decision=decision, image_accuracy_point_gain=float(100 * gain), gates=gates,
                cold_samples=1, line_sample_sufficient=lines["expected"] >= 100)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("hybrid", type=Path)
    parser.add_argument("--isolated-replay", action="store_true",
                        help="Atteste l’exécution isolée reproductible et l’intégrité de V2.")
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.baseline), load(args.hybrid), isolated_replay=args.isolated_replay),
                     indent=2, ensure_ascii=False))
