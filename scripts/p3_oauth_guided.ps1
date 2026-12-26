# Lance l'API locale isolée (port 18090, PostgreSQL de test 55460), exécute une commande OAuth guidée, puis arrête l'API qu'il a lancée.
# Exemples : .\scripts\p3_oauth_guided.ps1 status | setup google | setup microsoft | connect google_drive | connect graph_drive | connect graph_mail
param([Parameter(Mandatory = $true)][string[]]$Command)
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\.."
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$secrets = "$env:LOCALAPPDATA\VeriFlowX-Secrets\connectors"
$env:CONNECTOR_SECRETS_DIR = $secrets
Set-Location $root
if ($Command[0] -in @("status", "setup")) { & $py -m scripts.p3_oauth_guided @Command; return }
if ((docker ps --format '{{.Names}}') -notcontains "veriflowx-p3-test-pg") { docker start veriflowx-p3-test-pg | Out-Null; Start-Sleep 5 }
$env:DATABASE_URL = "postgresql+psycopg://runner@127.0.0.1:55460/veriflow_p3_local"
$env:APP_ENV = "local"; $env:ENABLE_LOCAL_INVOICE_CORRECTIONS = "true"; $env:DEBUG = "false"
$env:UPLOAD_DIR = "$env:LOCALAPPDATA\VeriFlowX-P3\uploads"; $env:OCR_ENGINE_POLICY = "easyocr"
& $py -m alembic upgrade head
$api = Start-Process $py -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "18090" -PassThru -WindowStyle Hidden
try {
    for ($i = 0; $i -lt 40; $i++) { try { Invoke-WebRequest "http://127.0.0.1:18090/api/v1/connectors" -UseBasicParsing | Out-Null; break } catch { Start-Sleep 1 } }
    & $py -m scripts.p3_oauth_guided @Command
} finally { Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue }
