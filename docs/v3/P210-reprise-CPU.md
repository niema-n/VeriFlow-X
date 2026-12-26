# P2.10 — Reprise Colab entièrement sur CPU

Le correctif `P210-dev-fix-v2.zip` reste valable. La reprise utilise le checkpoint sauvegardé, les masques DEV vérifiés et `CPUExecutionProvider`. Elle ne lance aucun entraînement. Exécuter les six cellules ci-dessous **dans l'ordre dans le notebook Colab actuel**. Si `%pip` demande un redémarrage, redémarrer puis reprendre à la cellule 1 ; les trois archives sont dans Drive.

Compatibilité vérifiée localement sur CPU : le checkpoint P2.8 issu de Colab se charge strictement avec `map_location='cpu'` et infère sans GPU ; la comparaison appariée avec masques vérifiés passe sur 16 frames ; l'export ONNX opset 18 à 512 × 512 et l'inférence ONNX Runtime CPU passent ; la concordance PyTorch/ONNX sur 16 frames donne un écart maximal inférieur à `1e-3` et aucun désaccord de masque. Le checkpoint P2.10, présent uniquement dans votre sauvegarde Colab, est contrôlé par la cellule 4 avant l'évaluation longue.

## Cellule 1 — Monter Drive et vérifier les archives

```python
from google.colab import drive
drive.mount('/content/drive')

from pathlib import Path
import hashlib, json, os, shutil, subprocess, sys, zipfile

DRIVE = Path('/content/drive/MyDrive/VeriFlowX-P210')
INPUT = DRIVE / 'P210-colab-input.zip'
BACKUP = DRIVE / 'P210-partial-backup.zip'
PATCH = DRIVE / 'P210-dev-fix-v2.zip'

def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

assert all(path.is_file() for path in (INPUT, BACKUP, PATCH))
assert sha256(INPUT) == '5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2'
assert sha256(PATCH) == '6ad26b8d7984831f812b5b4e164b0d26ddfefb2e98b2a6ab2ad7577a6bb62c6a'
print('Archives présentes et empreintes entrée/correctif valides')
print('Sauvegarde partielle :', BACKUP.name, BACKUP.stat().st_size, 'octets', sha256(BACKUP))
```

## Cellule 2 — Dépendances du runtime

```python
%pip install -q 'torch==2.15.0' 'torchvision==0.29.2' 'onnx==1.24.0' 'onnxscript==0.7.2' 'onnxruntime==1.31.1'
```

## Cellule 3 — Restaurer l'entrée et les checkpoints

```python
ROOT = Path('/content/p210')
if not ROOT.is_dir():
    with zipfile.ZipFile(INPUT) as archive:
        assert all(not name.startswith('/') and '..' not in Path(name).parts for name in archive.namelist())
        archive.extractall('/content')

sources = json.loads((ROOT / 'source-manifests.json').read_text(encoding='utf-8'))
assert sha256(ROOT / 'train/manifest.json') == 'bcbbd6a9ef9a0b88993829b74009ea7cfcd2ca4a173fb5396980992697027c1e'
assert sha256(ROOT / 'dev_historical/manifest.json') == sources['dev_p25']
assert sha256(ROOT / 'dev_new/manifest.json') == sources['dev_p29']
assert sha256(ROOT / 'reference/p28-best.pt') == 'f88986f4792afde5124ddc108b3d42dfcefc5b209f5f017363e6d93fe95038a4'

STAGE = Path('/content/P210-backup-stage')
STAGE.mkdir(exist_ok=True)
with zipfile.ZipFile(BACKUP) as archive:
    assert all(not name.startswith('/') and '..' not in Path(name).parts for name in archive.namelist())
    archive.extractall(STAGE)

candidates = []
for selection in STAGE.rglob('selection.json'):
    if selection.parent.name == 'training':
        candidate = selection.parent.parent
        if (candidate / 'unet-p210.pt').is_file() and (candidate / 'config.json').is_file():
            candidates.append(candidate)
assert len(candidates) == 1, f'Sauvegarde ambiguë ou incomplète : {candidates}'

RESULT = Path('/content/P210-results')
if not (RESULT / 'training/selection.json').is_file():
    if RESULT.exists():
        RESULT = Path('/content/P210-results-recovered')
    assert not RESULT.exists(), f'Destination déjà présente : {RESULT}'
    shutil.copytree(candidates[0], RESULT)

assert (RESULT / 'training/selection.json').is_file()
assert (RESULT / 'unet-p210.pt').is_file()
print('Checkpoint préservé :', RESULT, sha256(RESULT / 'unet-p210.pt'))
```

## Cellule 4 — Appliquer le correctif et vérifier le chargement CPU

```python
with zipfile.ZipFile(PATCH) as archive:
    assert all(not name.startswith('/') and '..' not in Path(name).parts for name in archive.namelist())
    archive.extractall('/content')

checks = json.loads((ROOT / 'SHA256-patch.json').read_text(encoding='utf-8'))
assert all(sha256(Path('/content') / name) == expected for name, expected in checks.items())

import torch, torchvision, onnx, onnxscript, onnxruntime, cv2, numpy as np
assert torch.__version__.split('+')[0] == '2.15.0'
assert torchvision.__version__.split('+')[0] == '0.29.2'
assert onnx.__version__ == '1.24.0'
assert onnxscript.__version__ == '0.7.2'
assert onnxruntime.__version__ == '1.31.1'
assert 'CPUExecutionProvider' in onnxruntime.get_available_providers()

config = json.loads((ROOT / 'scripts/v3_cv/p210_config.json').read_text(encoding='utf-8'))
assert json.loads((RESULT / 'config.json').read_text(encoding='utf-8')) == config
selection = json.loads((RESULT / 'training/selection.json').read_text(encoding='utf-8'))
selected = RESULT / 'training' / selection['selected_checkpoint']
assert selected.is_file() and sha256(selected) == sha256(RESULT / 'unet-p210.pt')
assert selection['train_manifest_sha256'] == sha256(ROOT / 'train/manifest.json')
for seed in config['seeds']:
    assert (RESULT / 'training' / f'seed-{seed}' / 'last.pt').is_file()
    assert (RESULT / 'training' / f'seed-{seed}' / 'history.json').is_file()

sys.path.insert(0, str(ROOT))
from scripts.v3_cv.unet import MobileSmallUNet
torch.set_num_threads(2)
for label, checkpoint in [('P2.8', ROOT / 'reference/p28-best.pt'),
                          ('P2.10', RESULT / 'unet-p210.pt')]:
    model = MobileSmallUNet().cpu().eval()
    model.load_state_dict(torch.load(checkpoint, map_location='cpu', weights_only=True), strict=True)
    with torch.inference_mode():
        logits = model(torch.zeros(1, 3, 64, 64))
    assert logits.shape == (1, 1, 64, 64) and torch.isfinite(logits).all()
    print(label, 'CPU OK', sha256(checkpoint))

(RESULT / 'cpu-preflight.json').write_text(json.dumps({
    'device': 'cpu', 'cuda_available': torch.cuda.is_available(),
    'torch': torch.__version__, 'torchvision': torchvision.__version__,
    'onnxruntime': onnxruntime.__version__, 'opencv': cv2.__version__,
    'p210_checkpoint_sha256': sha256(RESULT / 'unet-p210.pt'),
    'backup_sha256': sha256(BACKUP), 'patch_sha256': sha256(PATCH)
}, indent=2), encoding='utf-8')
print('Précontrôles CPU et 534 fichiers du correctif vérifiés')
```

## Cellule 5 — Comparaison, ONNX et archive sur CPU uniquement

```python
assert not (RESULT / 'P210-results.zip').exists(), 'Archive finale déjà présente'
environment = os.environ.copy()
environment['PYTHONPATH'] = str(ROOT)
environment['CUDA_VISIBLE_DEVICES'] = ''
environment['OMP_NUM_THREADS'] = '2'
environment['MKL_NUM_THREADS'] = '2'
subprocess.run(
    [sys.executable, '-m', 'scripts.v3_cv.p210_resume', str(ROOT), str(RESULT)],
    cwd=str(ROOT), env=environment, check=True
)
```

## Cellule 6 — Vérifier et récupérer les résultats

```python
FINAL = RESULT / 'P210-results.zip'
assert FINAL.is_file()
with zipfile.ZipFile(FINAL) as archive:
    final_checks = json.loads(archive.read('SHA256.json'))
    assert all(hashlib.sha256(archive.read(name)).hexdigest() == expected
               for name, expected in final_checks.items())

DESTINATION = DRIVE / 'P210-results-CPU.zip'
assert not DESTINATION.exists(), f'Archive Drive déjà présente : {DESTINATION}'
shutil.copy2(FINAL, DESTINATION)
assert sha256(FINAL) == sha256(DESTINATION)
print('Archive finale :', DESTINATION)
print('SHA-256 :', sha256(DESTINATION))
```

La comparaison utilise les masques DEV originaux matérialisés, leurs SHA-256 et les manifestes figés. Les deux ONNX sont exportés à 512 × 512 sur CPU, comparés aux sorties PyTorch sur les 528 frames DEV et benchmarkés avec `CPUExecutionProvider`. Le temps CPU peut être sensiblement supérieur au pilote GPU ; les checkpoints restent sauvegardés dans Drive pendant l'exécution.
