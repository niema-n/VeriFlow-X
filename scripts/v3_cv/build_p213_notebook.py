"""Generate the autonomous P2.13 Colab notebook. The real campaign cell is locked behind AUTHORISE_P214."""

import json
from pathlib import Path


def cells(zip_sha256):
    return [
        ("md", "# P2.13 - préparation de la campagne U-Net MobileNetV3-Small (T1-T4)\n\n**Ne lance AUCUN entraînement réel tant que `AUTHORISE_P214` vaut `False`.** Les cellules 1 à 5 vérifient l'environnement, les données, le pipeline (dry-run) et mesurent le temps réel (mini-pilote). La cellule 6 est le seul entraînement, réservé à l'autorisation explicite de P2.14.\n\nPréalable : copier `P213-colab-input.zip` dans `Mon Drive/VeriFlowX-P213/` et choisir **Exécution > Modifier le type d'exécution > GPU (T4)**."),
        ("code", "# 1. Environnement\nimport subprocess, sys, torch\nprint(sys.version)\nprint('torch', torch.__version__, 'cuda', torch.cuda.is_available())\nassert torch.cuda.is_available(), 'Choisir un runtime GPU'\nprint(torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory/2**30,1), 'GiB')\nsubprocess.run([sys.executable,'-m','pip','install','-q','onnx==1.24.0','onnxscript==0.7.2','onnxruntime==1.31.1','opencv-python-headless','scipy','psutil'],check=True)"),
        ("code", "# 2. Données : copie, empreinte de l'archive, extraction, empreinte de chaque fichier\nfrom google.colab import drive\ndrive.mount('/content/drive')\nimport hashlib, json, pathlib, shutil, zipfile\nEXPECTED_ZIP_SHA256 = '" + zip_sha256 + "'\nsrc = pathlib.Path('/content/drive/MyDrive/VeriFlowX-P213/P213-colab-input.zip')\ndst = pathlib.Path('/content/P213-colab-input.zip')\nshutil.copyfile(src, dst)\nh = hashlib.sha256()\nwith dst.open('rb') as f:\n    for chunk in iter(lambda: f.read(1<<20), b''): h.update(chunk)\nassert h.hexdigest() == EXPECTED_ZIP_SHA256, 'archive modifiée'\nroot = pathlib.Path('/content/p213'); shutil.rmtree(root, ignore_errors=True)\nzipfile.ZipFile(dst).extractall(root)\nfiles = json.loads((root/'SHA256.json').read_text())\nbad = [n for n, s in files.items() if hashlib.sha256((root/n).read_bytes()).hexdigest() != s]\nassert not bad, bad[:5]\nmanifest = json.loads((root/'public/manifest-p213.json').read_text())\nassert {r['split'] for r in manifest['frames']} == {'TRAIN','VAL'}, 'DEV/TEST interdits'\nprint(len(files), 'fichiers vérifiés ; splits', {s: sum(r['split']==s for r in manifest['frames']) for s in ('TRAIN','VAL')})"),
        ("code", "# 3. Dry-run (aucun entraînement réel : 12 images, 2 époques, export ONNX + parité)\nimport os\nos.chdir('/content/p213')\nr = subprocess.run([sys.executable,'-m','scripts.v3_cv.p213_run','--package','.','--out','/content/p213-dry','--dry-run'],capture_output=True,text=True)\nprint(r.stdout[-1500:]); print(r.stderr[-800:])\nassert r.returncode == 0"),
        ("code", "# 4. Mini-pilote : 1 époque sur 100 paires à 512 px, mesure du temps et de la mémoire\nr = subprocess.run([sys.executable,'-m','scripts.v3_cv.p213_run','--package','.','--out','/content/p213-pilot','--pilot'],capture_output=True,text=True)\nprint(r.stdout[-1500:]); print(r.stderr[-800:])\nassert r.returncode == 0\nimport json\ns = json.load(open('/content/p213-pilot/campaign-summary.json'))\nper_epoch = s['pilot_seconds_per_epoch'] * (2*221) / 100   # 442 échantillons par époque réelle\nprint('époque réelle estimée (s):', round(per_epoch), '| une exécution de 16 époques (min):', round(16*per_epoch/60,1))\nprint('Décision : si une exécution dépasse 15 min (900 s) ou si 12 exécutions dépassent 5 h, réduire les graines avant la cellule 6.')"),
        ("code", "# 5. Contrôle de la porte d'autorisation (doit rester False tant que P2.14 n'est pas autorisé)\nAUTHORISE_P214 = False   # ne passer à True qu'après autorisation explicite et écrite de P2.14\nprint('Autorisation P2.14 :', AUTHORISE_P214)"),
        ("code", "# 6. CAMPAGNE RÉELLE T1-T4 x 3 graines (reprenable ; plafond 18 000 s ; arrêt anticipé et budgets par exécution)\nassert AUTHORISE_P214, 'Autorisation P2.14 absente : cellule verrouillée'\nr = subprocess.run([sys.executable,'-m','scripts.v3_cv.p213_run','--package','.','--out','/content/drive/MyDrive/VeriFlowX-P213/campaign','--i-have-p214-authorisation'],capture_output=True,text=True)\nprint(r.stdout[-3000:]); print(r.stderr[-1500:])"),
        ("code", "# 7. Archive des résultats avec empreintes (sur Drive)\nimport hashlib, json, pathlib, zipfile\nout = pathlib.Path('/content/drive/MyDrive/VeriFlowX-P213/campaign')\nif out.exists():\n    sums = {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file() and p.suffix in {'.json','.onnx','.pt'}}\n    (out/'SHA256.json').write_text(json.dumps(sums, indent=1))\n    print(len(sums), 'fichiers résultats ; ONNX :', [n for n in sums if n.endswith('.onnx')])"),
    ]


def build(destination, zip_sha256):
    nb = {"cells": [{"cell_type": "markdown" if kind == "md" else "code", "metadata": {}, **({} if kind == "md" else {"execution_count": None, "outputs": []}),
                     "source": [line + "\n" for line in text.splitlines()]} for kind, text in cells(zip_sha256)],
          "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "accelerator": "GPU"},
          "nbformat": 4, "nbformat_minor": 5}
    Path(destination).write_text(json.dumps(nb, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    import sys
    build(Path(__file__).with_name("P213_Colab_UNet.ipynb"), sys.argv[1])
