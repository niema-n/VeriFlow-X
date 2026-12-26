# VeriFlow X : image unique pour l'API, le worker d'ingestion et l'interface D1 (démonstration locale).
# Aucun secret dans l'image : toute la configuration vient de l'environnement à l'exécution.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    EASYOCR_MODULE_PATH=/models/EasyOCR \
    UPLOAD_DIR=/data/uploads

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && apt-get clean \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data/uploads /models/EasyOCR \
    && chown -R app:app /data /models

WORKDIR /app

# Dépendances d'abord : cette couche n'est reconstruite que si requirements.txt change.
# torch CPU (index PyTorch CPU déclaré dans requirements.txt) : environ 200 Mo, aucun GPU.
COPY requirements.txt .
RUN pip install -r requirements.txt

# P1.11 : Tesseract APRES les dépendances Python, et OCR_ENGINE_POLICY après les ENV d'origine, pour que la reconstruction
# réutilise le cache existant (apt de base + torch/EasyOCR ≈ 1,8 Go) et n'ajoute qu'une couche d'environ 31 Mo.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
ENV OCR_ENGINE_POLICY=hybrid

COPY alembic.ini ./
COPY backend ./backend
COPY frontend ./frontend

USER app
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000"]
