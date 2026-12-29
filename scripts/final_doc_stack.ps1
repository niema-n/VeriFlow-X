# Pile locale P4 : PostgreSQL isolÃ© (veriflowx-p3-test-pg, port 55460) + API (18090) + worker d'ingestion + interface (18081).
# Tout est local (127.0.0.1). Ne touche ni la base de dÃ©monstration (55440) ni aucune base existante.
# Usage : powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 start | stop | status | build   (la stratÃ©gie d'exÃ©cution du poste bloque les .ps1 non signÃ©s)
param([ValidateSet("start", "stop", "status", "build")][string]$Action = "status")
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\.."
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$node = "$env:LOCALAPPDATA\VeriFlowX-Node\node-v26.15.1-win-x64"
$work = "$env:LOCALAPPDATA\VeriFlowX-FinalDoc"; New-Item -ItemType Directory -Force $work | Out-Null
$pidFile = "$work\pids.json"
$apiPort = 18090; $uiPort = 18081   # 18080 reste rÃ©servÃ© Ã  la dÃ©monstration Docker (compose.yaml)

function Test-Port($p) { [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) }

switch ($Action) {
    "build" {
        $env:PATH = "$node;$env:PATH"
        Push-Location "$root\frontend\app"; try { & npm run build } finally { Pop-Location }
    }
    "start" {
        if ((docker ps --format '{{.Names}}') -notcontains "veriflowx-p3-test-pg") { docker start veriflowx-p3-test-pg | Out-Null; Start-Sleep 5 }
        $env:DATABASE_URL = "postgresql+psycopg://runner@127.0.0.1:55460/veriflow_final_doc_local"
        $env:APP_ENV = "local"; $env:ENABLE_LOCAL_INVOICE_CORRECTIONS = "true"; $env:DEBUG = "false"
        $env:UPLOAD_DIR = "$env:LOCALAPPDATA\VeriFlowX-P3\uploads"; $env:OCR_ENGINE_POLICY = "easyocr"
        $env:CONNECTOR_SECRETS_DIR = "$env:LOCALAPPDATA\VeriFlowX-Secrets\connectors"
        Set-Location $root
        $ErrorActionPreference = "Continue"   # alembic Ã©crit sa progression sur stderr
        & $py -m alembic upgrade head 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "alembic a Ã©chouÃ©" }
        $ErrorActionPreference = "Stop"
        if (-not (Test-Path "$root\frontend\dist\index.html")) { throw "frontend\dist absent : lancez d'abord .\scripts\p4_stack.ps1 build" }
        $ids = @{}
        if (-not (Test-Port $apiPort)) { $ids.api = (Start-Process $py -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", $apiPort -PassThru -WindowStyle Hidden -RedirectStandardError "$work\api.err" -RedirectStandardOutput "$work\api.out").Id }
        $ids.worker = (Start-Process $py -ArgumentList "-m", "backend.app.services.ingestion_worker" -PassThru -WindowStyle Hidden -RedirectStandardError "$work\worker.err" -RedirectStandardOutput "$work\worker.out").Id
        if (-not (Test-Port $uiPort)) { $ids.ui = (Start-Process $py -ArgumentList "-B", "frontend\serveur_local.py", "--port", $uiPort, "--api", "http://127.0.0.1:$apiPort", "--ui", "spa" -PassThru -WindowStyle Hidden -RedirectStandardError "$work\ui.err" -RedirectStandardOutput "$work\ui.out").Id }
        $ids | ConvertTo-Json | Set-Content $pidFile
        for ($i = 0; $i -lt 60; $i++) { if ((Test-Port $apiPort) -and (Test-Port $uiPort)) { break }; Start-Sleep 1 }
        "API http://127.0.0.1:$apiPort Â· Interface http://127.0.0.1:$uiPort/"
    }
    "stop" {
        if (Test-Path $pidFile) {
            $ids = Get-Content $pidFile | ConvertFrom-Json
            foreach ($name in "ui", "worker", "api") { $id = $ids.$name; if ($id) { taskkill.exe /PID $id /T /F 2>&1 | Out-Null } }
            Remove-Item $pidFile
        }
        "ArrÃªtÃ© (seuls les processus lancÃ©s par ce script)."
    }
    "status" { "API $apiPort : $(Test-Port $apiPort) Â· Interface $uiPort : $(Test-Port $uiPort) Â· PIDs : $(if (Test-Path $pidFile) { Get-Content $pidFile -Raw } else { 'aucun' })" }
}
