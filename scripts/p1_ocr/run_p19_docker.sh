#!/bin/sh
# P1.9 : benchmark tickets CORD (échantillon de 30) + captures, dans le conteneur backend éphémère.
set -e
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng >/dev/null
pip install -q rapidfuzz 2>&1 | tail -1 || true
export OCR_BENCH_ROOT=/cord CORD_ROOT=/cord
for c in tesseract-psm6 tesseract easyocr; do
  python /work/scripts/p1_ocr/bench_ocr.py run /cord/cord-manifest.json $c raw /out/cord-$c-raw.json
done
OCR_BENCH_ROOT=/data python /work/scripts/p1_ocr/p1_captures.py /data/p1-ocr-bench-manifest.json /cord/cord-manifest.json /out/captures
echo DONE > /out/DONE-p19
