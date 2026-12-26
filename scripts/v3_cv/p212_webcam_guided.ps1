# Lance la campagne webcam guidée (reprise automatique). Usage : .\scripts\v3_cv\p212_webcam_guided.ps1 [-Camera 1] [-Redo S03,S05]
param([int]$Camera = -1, [string[]]$Redo = @())
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
Set-Location (Resolve-Path "$PSScriptRoot\..\..")
$env:OCR_ENGINE_POLICY = "easyocr"
$a = @("-m", "scripts.v3_cv.p212_webcam_guided")
if ($Camera -ge 0) { $a += @("--camera", $Camera) }
if ($Redo.Count) { $a += @("--redo") + $Redo }
& $py @a
