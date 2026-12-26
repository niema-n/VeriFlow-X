# P3 : API locale pour le pilotage des connecteurs, sur la base PostgreSQL ISOLÉE veriflow_p3_local (conteneur veriflowx-p3-test-pg, port 55460).
# Ne touche ni la base de démonstration (55440) ni aucune base existante. Secrets : %LOCALAPPDATA%\VeriFlowX-Secrets\connectors (hors projet et OneDrive).
$ErrorActionPreference = "Stop"
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$env:DATABASE_URL = "postgresql+psycopg://runner@127.0.0.1:55460/veriflow_p3_local"
$env:APP_ENV = "local"; $env:ENABLE_LOCAL_INVOICE_CORRECTIONS = "true"; $env:DEBUG = "false"
$env:UPLOAD_DIR = "$env:LOCALAPPDATA\VeriFlowX-P3\uploads"
$env:CONNECTOR_SECRETS_DIR = "$env:LOCALAPPDATA\VeriFlowX-Secrets\connectors"
$env:OCR_ENGINE_POLICY = "easyocr"   # pas de Tesseract sur l'hôte Windows ; l'image Docker p1-tesseract utilise la politique hybride
& $py -m alembic upgrade head
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 18090
