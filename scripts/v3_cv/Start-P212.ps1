$ErrorActionPreference = 'Stop'
$scenarios = @(
  'positive_reference','positive_low_light','positive_perspective','positive_occlusion','positive_clutter','positive_blur',
  'negative_screen_light','negative_screen_dark','negative_book','negative_box','negative_tablet','negative_empty'
)
function Run-P212 {
  param([string[]]$Arguments)
  if (Test-Path -LiteralPath '.venv-p212\Scripts\python.exe') {
    & '.venv-p212\Scripts\python.exe' -m scripts.v3_cv.p212_capture @Arguments
  } else {
    & py -3.11 -m scripts.v3_cv.p212_capture @Arguments
  }
}
function Run-P212-Collection {
  param([string]$Action)
  if (Test-Path -LiteralPath '.venv-p212\Scripts\python.exe') {
    & '.venv-p212\Scripts\python.exe' -m scripts.v3_cv.p212_collection $Action
  } else {
    & py -3.11 -m scripts.v3_cv.p212_collection $Action
  }
}
function Capture-Fields {
  Write-Host 'Scenarios P2.12:'
  for ($i = 0; $i -lt $scenarios.Count; $i++) { Write-Host "$($i + 1). $($scenarios[$i])" }
  $choice = [int](Read-Host 'Numero du scenario')
  if ($choice -lt 1 -or $choice -gt $scenarios.Count) { throw 'Scenario invalide' }
  $script:scenario = $scenarios[$choice - 1]
  $script:sourceId = Read-Host 'ID source physique (facture ou objet)'
  $script:sessionId = Read-Host 'ID session de capture'
  $script:videoId = Read-Host 'ID video unique'
  $script:authorization = Read-Host 'Chemin du fichier autorisation .txt'
  $script:provenance = Read-Host 'Provenance : appareil, lieu, conditions, droit'
  $script:frames = [int](Read-Host 'Nombre de frames a retenir (1-5)')
}
while ($true) {
  Write-Host ''
  Write-Host 'P2.12 - 1: MP4  2: webcam  3: etat  4: ZIP CVAT pilote  5: importer XML CVAT  6: verifier annotations  7: pilote 60  8: generer masques  9: verifier masques  10: importer collecte Bureau  0: quitter'
  $action = Read-Host 'Choix'
  try {
    if ($action -eq '0') { break }
    if ($action -eq '1' -or $action -eq '2') {
      Capture-Fields
      $common = @('--scenario', $scenario, '--source-id', $sourceId, '--session-id', $sessionId,
                  '--video-id', $videoId, '--authorization', $authorization, '--provenance', $provenance,
                  '--frames', [string]$frames)
      if ($action -eq '1') {
        $video = Read-Host 'Chemin du MP4'
        Run-P212 -Arguments (@('import-mp4', '--video', $video) + $common)
      } else {
        Write-Host 'La webcam enregistre 12 secondes sans apercu. Placez la facture ou l objet devant la camera.'
        Run-P212 -Arguments (@('webcam') + $common)
      }
    } elseif ($action -eq '3') {
      Run-P212 -Arguments @('status')
    } elseif ($action -eq '4') {
      Run-P212-Collection -Action 'export-cvat'
    } elseif ($action -eq '5') {
      $xml = Read-Host 'Chemin de annotations.xml exporte par CVAT'
      Run-P212 -Arguments @('import-cvat', '--xml', $xml)
    } elseif ($action -eq '6') {
      Run-P212 -Arguments @('verify')
    } elseif ($action -eq '7') {
      Run-P212 -Arguments @('pilot-check')
    } elseif ($action -eq '8') {
      & '.venv-p212\Scripts\python.exe' -m scripts.v3_cv.p212_corpus export-masks data/p212_real
    } elseif ($action -eq '9') {
      & '.venv-p212\Scripts\python.exe' -m scripts.v3_cv.p212_corpus verify-masks data/p212_real
    } elseif ($action -eq '10') {
      Run-P212-Collection -Action 'ingest'
    } else {
      Write-Host 'Choix inconnu.'
    }
  } catch {
    Write-Host "Erreur : $_"
  }
}
