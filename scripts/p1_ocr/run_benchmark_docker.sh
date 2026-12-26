#!/bin/sh
# Exécuté DANS le conteneur de l'image backend (veriflowx-demo:local, Debian 13, Python 3.11, EasyOCR 1.7.2, torch CPU).
# Installe Tesseract 5 (apt, ~31 Mio) et rapidfuzz dans le conteneur éphémère uniquement. CONFIGS="tesseract:raw ..." (défaut : cinq).
set -e
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng >/dev/null
pip install -q rapidfuzz 2>&1 | tail -1 || true
tesseract --version 2>&1 | head -1 > /out/versions.txt
python -c "import easyocr,torch,sys;print('easyocr',easyocr.__version__,'torch',torch.__version__,'python',sys.version.split()[0])" >> /out/versions.txt
nproc >> /out/versions.txt
M=${MANIFEST:-/data/p1-ocr-bench-manifest.json}
export MANIFEST=$M
for c in ${CONFIGS:-tesseract:raw tesseract:pre tesseract-psm6:raw easyocr:raw easyocr:pre}; do
  e=${c%%:*}; p=${c##*:}
  python /work/scripts/p1_ocr/bench_ocr.py run $M $e $p /out/$e-$p.json
done
if [ -n "$SMOKE" ]; then SMOKE_OUT=/out/integration-smoke.json python /work/scripts/p1_ocr/docker_integration_smoke.py; fi
echo DONE > /out/DONE
