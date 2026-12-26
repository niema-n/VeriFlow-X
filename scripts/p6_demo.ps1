# Démonstration finale VeriFlow X (P6.9) : pile Docker « vitrine » isolée, comptes et documents FICTIFS, entièrement locale.
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 start | seed | status | stop | accounts
#   start    crée (si besoin) les secrets aléatoires hors dépôt, démarre la pile, crée l'administrateur initial
#   seed     crée les comptes de démonstration et le jeu de données (idempotent ; -Force pour réimporter)
#   accounts affiche les identifiants de démonstration (fichier hors dépôt) ; stop arrête SANS supprimer les données
# Projet Compose « veriflowx-vitrine », port 18084, volumes propres : n'affecte ni la démonstration historique (18080) ni la pile V3 (18082).
param([ValidateSet("start", "seed", "status", "stop", "accounts")][string]$Action = "status", [switch]$Force)
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\.."
$work = "$env:LOCALAPPDATA\VeriFlowX-P6"; New-Item -ItemType Directory -Force $work | Out-Null
$envFile = "$work\demo.env"; $adminFile = "$work\demo-admin.json"; $accountsFile = "$work\demo-accounts.json"
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$port = 18084
$dc = @("compose", "-p", "veriflowx-vitrine", "-f", "$root\compose.v3.yaml", "--env-file", $envFile)
function Random-Hex($n) { -join ((1..$n) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) }) }
function Wait-Ready {
    foreach ($i in 1..60) {
        try { if ((Invoke-RestMethod "http://127.0.0.1:$port/api/v1/health/ready" -TimeoutSec 3).status -eq "ready") { return } } catch { }
        Start-Sleep 3
    }
    throw "La pile ne répond pas sur http://127.0.0.1:$port (voir docs/v3/DEPANNAGE.md)."
}
switch ($Action) {
    "start" {
        if (-not (Test-Path $envFile)) {
            $bytes = New-Object byte[] 32; [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
            $fernet = [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')    # clé Fernet = base64 URL-safe de 32 octets
            "POSTGRES_PASSWORD=$(Random-Hex 24)`nCONNECTOR_TOKEN_KEY=$fernet`nUI_PORT=$port`nV3_SUBNET=10.213.80.0/24" | Set-Content -Encoding ascii $envFile
            Write-Host "Secrets de démonstration créés dans $envFile (hors dépôt)."
        }
        $existing = (docker volume ls --format '{{.Name}}' | Select-String -SimpleMatch "veriflowx-vitrine_models")
        if (-not $existing -and (docker volume ls --format '{{.Name}}' | Select-String -SimpleMatch "veriflowx-demo_models")) {
            # modèles EasyOCR : copiés EN LECTURE SEULE depuis le volume existant (utile hors connexion)
            docker volume create veriflowx-vitrine_models | Out-Null
            docker run --name vitrine-seed -v veriflowx-demo_models:/src:ro -v veriflowx-vitrine_models:/dst --entrypoint cp veriflowx-demo:p1-tesseract -a /src/. /dst/ | Out-Null
            docker container rm vitrine-seed | Out-Null
        }
        & docker @dc up -d
        Wait-Ready
        if (-not (Test-Path $adminFile)) {
            $pw = "Demo-Admin-" + (Random-Hex 12)
            $pw | & docker @dc exec -T api python -m backend.app.cli_users bootstrap --username demo.admin --password-file /dev/stdin
            if ($LASTEXITCODE -ne 0) {   # la base contient déjà des comptes (fichier d'administrateur perdu) : on réinitialise le mot de passe de demo.admin
                $pw | & docker @dc exec -T api python -m backend.app.cli_users reset-password --username demo.admin --password-file /dev/stdin
                if ($LASTEXITCODE -ne 0) { throw "Impossible de créer ou de réinitialiser demo.admin (voir docs/v3/DEPANNAGE.md)." }
            }
            $json = @{ base_url = "http://127.0.0.1:$port"; username = "demo.admin"; password = $pw } | ConvertTo-Json
            [System.IO.File]::WriteAllText($adminFile, $json, (New-Object System.Text.UTF8Encoding($false)))   # UTF-8 sans BOM
            # mot de passe provisoire : p6_demo_seed.py le remplace par un mot de passe aléatoire dès la première connexion (étape « seed »)
        }
        Write-Host "Pile prête : http://127.0.0.1:$port/  (étape suivante : p6_demo.ps1 seed)"
    }
    "seed" {
        Wait-Ready
        $fixtures = "$env:LOCALAPPDATA\VeriFlowX-P4\fixtures"
        $extra = @(); if (Test-Path "$fixtures\desk-1440p.mp4") { $extra = @("--fixtures", $fixtures) }
        $forceArgs = @(); if ($Force) { $forceArgs = @("--force") }
        & $py "$root\scripts\p6_demo_seed.py" --admin-file $adminFile --out $accountsFile @extra @forceArgs
        Write-Host "Identifiants : p6_demo.ps1 accounts"
    }
    "accounts" {
        $a = Get-Content $accountsFile -Raw | ConvertFrom-Json
        Write-Host "Adresse : $($a.base_url)/"
        $a.accounts.PSObject.Properties | ForEach-Object { "{0,-22} {1,-10} {2}" -f $_.Name, $_.Value.role, $_.Value.password }
        Write-Host "(fichier hors dépôt : $accountsFile)"
    }
    "status" { & docker @dc ps; try { (Invoke-RestMethod "http://127.0.0.1:$port/api/v1/health/ready").status } catch { "non joignable" } }
    "stop" { & docker @dc stop; Write-Host "Arrêtée ; les données sont conservées (reprise : start). Ne jamais utiliser « down -v »." }
}
