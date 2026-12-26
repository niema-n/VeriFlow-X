#!/usr/bin/env bash
# P7 — exécute une commande dans l'image locale (Tesseract + EasyOCR), réseau coupé, dépôt en lecture seule.
# Aucune base, aucun volume de la vitrine. Usage : bash scripts/p7/conteneur.sh <arguments de python...>
# Variables : P7_CODE (arbre à exécuter, défaut : le dépôt), P7_IEB (corpus tiers), P7_NAME (nom du conteneur).
set -euo pipefail
LAB="${LOCALAPPDATA//\\//}/VeriFlowX-P7"
CODE="${P7_CODE:-$(cd "$(dirname "$0")/../.." && pwd -W)}"
REPO="$(cd "$(dirname "$0")/../.." && pwd -W)"
IEB="${P7_IEB:-${LOCALAPPDATA//\\//}/VeriFlowX-Dev/v2-phase0}"
MODELS="${USERPROFILE//\\//}/.EasyOCR/model"
mkdir -p "$LAB/resultats"
MSYS_NO_PATHCONV=1 docker run --rm ${P7_NAME:+--name "$P7_NAME"} --network none --pull never --memory 8g \
  --user 0 --workdir /travail \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/travail -e EASYOCR_MODULE_PATH=/ocr \
  -e OCR_ENGINE_POLICY="${P7_POLICY:-hybrid}" -e DATABASE_URL=sqlite+pysqlite:///:memory: -e APP_ENV=test -e AUTH_ENABLED=false \
  --mount "type=bind,source=$CODE/backend,target=/travail/backend,readonly" \
  --mount "type=bind,source=$REPO/scripts,target=/travail/scripts,readonly" \
  --mount "type=bind,source=$REPO/tests,target=/travail/tests,readonly" \
  --mount "type=bind,source=$REPO/pytest.ini,target=/travail/pytest.ini,readonly" \
  --mount "type=bind,source=$LAB/corpus,target=/corpus,readonly" \
  --mount "type=bind,source=$LAB/regression,target=/regression,readonly" \
  --mount "type=bind,source=$IEB,target=/ieb,readonly" \
  --mount "type=bind,source=$LAB/resultats,target=/resultats" \
  --mount "type=bind,source=$MODELS,target=/ocr/model,readonly" \
  --entrypoint python veriflowx-demo:p1-tesseract "$@"
