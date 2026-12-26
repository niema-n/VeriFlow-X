#!/bin/sh
# P1.7 dans le conteneur backend éphémère (Tesseract installé à la volée, comme run_benchmark_docker.sh).
set -e
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng >/dev/null
pip install -q rapidfuzz 2>&1 | tail -1 || true
python /work/scripts/p1_ocr/p17_experiments.py ${MANIFEST:-/data/p1-ocr-bench-manifest.json} /out/p17-experiments.json ${EXTRA}
echo DONE > /out/DONE-p17
