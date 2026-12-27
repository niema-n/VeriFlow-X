# Démonstration P7 : pile isolée sur 127.0.0.1:18091, moteur P7 EXPÉRIMENTAL. La démonstration stable (18084) reste intacte.
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p7_demo.ps1 build | clone | start | status | stop | rollback | phone | phone-stop
#   build     construit l'interface puis l'image veriflowx-demo:p7-20261226 (aucun téléchargement)
#   clone     copie la base et les fichiers de la démonstration stable (lecture seule) dans la pile P7 ; mêmes comptes
#   start     démarre (avec -Legacy : même version, moteur historique)
#   phone     ouvre la passerelle téléphone sur l'adresse Wi-Fi de ce PC (HTTPS, port 18443) ; phone-stop la referme
#   rollback  arrête la pile P7 et vérifie que la démonstration stable répond ; rien n'est supprimé
param([ValidateSet("build", "clone", "start", "status", "stop", "rollback", "phone", "phone-stop")][string]$Action = "status", [switch]$Legacy, [string]$Ip)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..").Path
$work = "$env:LOCALAPPDATA\VeriFlowX-P7\demo"; New-Item -ItemType Directory -Force $work | Out-Null
$envFile = "$work\demo.env"; $stable = "$env:LOCALAPPDATA\VeriFlowX-P6\demo.env"
$port = 18091
$env:EASYOCR_MODELS = "$env:USERPROFILE\.EasyOCR\model"
if ($Legacy) { $env:VERIFLOW_ENGINE = "legacy" } else { $env:VERIFLOW_ENGINE = "p7" }
$dc = @("compose", "-p", "veriflowx-p7", "-f", "$root\compose.v3.yaml", "-f", "$root\compose.p7.yaml", "--env-file", $envFile)
$old = @("compose", "-p", "veriflowx-vitrine", "-f", "$root\compose.v3.yaml", "--env-file", $stable)
function Ensure-Env {
    if (Test-Path $envFile) { return }
    if (-not (Test-Path $stable)) { throw "Démonstration stable introuvable : lancez d'abord scripts\p6_demo.ps1 start." }
    # mêmes secrets que la démonstration stable (la base clonée les attend) ; port et sous-réseau propres
    (Get-Content $stable) -replace '^UI_PORT=.*', "UI_PORT=$port" -replace '^V3_SUBNET=.*', 'V3_SUBNET=10.213.93.0/24' |
        Set-Content -Encoding ascii $envFile
}
function Check($code) { if ($code -ne 0) { throw "Commande Docker en échec (voir ci-dessus)." } }
function Wait-Ready($p) {
    foreach ($i in 1..60) {
        try { if ((Invoke-RestMethod "http://127.0.0.1:$p/api/v1/health/ready" -TimeoutSec 3).status -eq "ready") { return } } catch { }
        Start-Sleep 3
    }
    throw "La pile ne répond pas sur http://127.0.0.1:$p."
}
switch ($Action) {
    "build" {
        Push-Location "$root\frontend\app"; try { npm run build; Check $LASTEXITCODE } finally { Pop-Location }
        docker build --network none --pull=false -f "$root\Dockerfile.overlay-p7" -t veriflowx-demo:p7-20261226 $root; Check $LASTEXITCODE
    }
    "clone" {
        Ensure-Env
        if (docker volume ls --format '{{.Name}}' | Select-String -SimpleMatch "veriflowx-p7_pgdata") {
            throw "La pile P7 a déjà des données : clonage refusé (rien n'est écrasé)."
        }
        & docker @dc up -d db; Check $LASTEXITCODE
        foreach ($i in 1..40) { & docker @dc exec -T db sh -c 'pg_isready -p 5441 -q'; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 2 }
        # sauvegarde de la base stable (lecture seule) puis restauration dans la copie
        docker exec veriflowx-vitrine-db-1 sh -c 'pg_dump -p 5441 -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/p7.dump'; Check $LASTEXITCODE
        docker cp veriflowx-vitrine-db-1:/tmp/p7.dump "$work\stable.dump"; Check $LASTEXITCODE
        docker exec veriflowx-vitrine-db-1 rm /tmp/p7.dump
        & docker @dc cp "$work\stable.dump" db:/tmp/p7.dump; Check $LASTEXITCODE
        & docker @dc exec -T db sh -c 'pg_restore -p 5441 -U $POSTGRES_USER -d $POSTGRES_DB /tmp/p7.dump'; Check $LASTEXITCODE
        Remove-Item -Recurse -Force "$work\uploads" -ErrorAction SilentlyContinue
        docker cp veriflowx-vitrine-api-1:/data/uploads "$work\uploads"; Check $LASTEXITCODE
        Write-Host "Base et fichiers copiés. Étape suivante : p7_demo.ps1 start"
    }
    "start" {
        Ensure-Env
        & docker @dc up -d; Check $LASTEXITCODE
        Wait-Ready $port
        if (Test-Path "$work\uploads") {
            & docker @dc cp "$work\uploads\." api:/data/uploads; Check $LASTEXITCODE
            & docker @dc exec -T -u root api chown -R app /data/uploads; Check $LASTEXITCODE
            Move-Item "$work\uploads" "$work\uploads-restaures-$(Get-Date -Format yyyyMMddHHmmss)"
        }
        Write-Host "Prête : http://127.0.0.1:$port/  (moteur : $($env:VERIFLOW_ENGINE)) ; comptes : scripts\p6_demo.ps1 accounts"
    }
    "status" { & docker @dc ps; try { (Invoke-RestMethod "http://127.0.0.1:$port/api/v1/health") } catch { "non joignable" } }
    "phone" {
        Ensure-Env
        if (-not $Ip) {
            $Ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } | Select-Object -First 1).IPv4Address.IPAddress
        }
        if (-not $Ip -or $Ip -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|127\.)') { throw "Adresse locale introuvable ou non privée ($Ip). Précisez-la avec -Ip." }
        $env:MOBILE_BIND = $Ip
        & docker @dc --profile mobile up -d mobile; Check $LASTEXITCODE
        Write-Host "Passerelle téléphone ouverte sur https://${Ip}:18443/ (réseau local). Page Capture, onglet Téléphone, pour obtenir le QR Code."
        Write-Host "Refermez-la après usage : p7_demo.ps1 phone-stop"
    }
    "phone-stop" { & docker @dc --profile mobile rm -sf mobile; Write-Host "Passerelle téléphone fermée." }
    "stop" { & docker @dc --profile mobile stop; Write-Host "Arrêtée ; données conservées. Ne pas utiliser « down -v »." }
    "rollback" {
        & docker @dc stop
        & docker @old start; Check $LASTEXITCODE   # « start » : ne recrée ni ne modifie les conteneurs stables
        Wait-Ready 18084
        Write-Host "Retour à la démonstration stable : http://127.0.0.1:18084/ (jamais migrée)."
    }
}
