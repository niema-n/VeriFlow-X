# VeriFlow X 2.0 — Phase 0 — Livrable 2 : compatibilité matériel et ML

Relevé fait le 2026-12-10 par lecture seule : `platform`, `psutil`, `torch`, `pip list`, recherche de `nvidia-smi` et `ffmpeg`. Rien n'a été installé.

## 1. Poste

| Élément | Valeur mesurée |
|---|---|
| OS | Windows 11 Pro 10.0.26300 |
| CPU | Intel Core i7-1365U : 10 cœurs, 12 threads logiques (2 P + 8 E) |
| RAM | 31,6 Go au total, 12,7 Go libres au moment du relevé |
| GPU | Intel Iris Xe (intégré) seulement. **Pas de GPU NVIDIA, pas de `nvidia-smi`, pas de CUDA.** |
| Disque C: | 242 Go libres |
| Outils | git, docker et wsl présents. **ffmpeg et ffprobe absents** en ligne de commande. |

## 2. Environnement Python validé (`%LOCALAPPDATA%\VeriFlowX\venv`)

Python 3.11.9 et 98 paquets.

| Catégorie | Paquets |
|---|---|
| ML et vision | torch 2.15.0+cpu (`cuda` = False, `xpu` = False, 10 threads)<br>torchvision 0.29.2<br>easyocr 1.7.2<br>opencv-python-headless 5.1.0.95 (backend FFMPEG intégré : YES)<br>onnxruntime 1.31.1<br>scikit-image 0.26.0, scipy 1.17.1, shapely 2.2.0, pyclipper<br>pillow 13.0.0<br>numpy 2.4.6 |
| PDF | pymupdf 2.0, pymupdf4llm 2.0 |
| Web et données | fastapi 0.162.0, uvicorn 0.54.0, SQLAlchemy 2.1.6, alembic 1.20.1, psycopg 3.3.6, pydantic 2.14.2, httpx 0.28.1 |
| Divers | psutil 7.2.2, pytest 9.2.0 |
| **Absents** | transformers, paddle, paddleocr, datasets, pandas, pyarrow |

Modèles déjà présents sur le poste :

- EasyOCR : `craft_mlt_25k.pth` (83 Mo) et `latin_g2.pth` (15 Mo), dans `~/.EasyOCR/model`.
- Le cache HF contient bge-m3 (2,2 Go) et clip-ViT-B-32 (579 Mo). Ils ne sont pas utilisés par VeriFlow.

## 3. Mesures de la référence OCR, poste réel

Voir le livrable 5 pour le détail.

| Mesure | Valeur |
|---|---|
| Chargement EasyOCR (fr+en, CPU) | 4,5 s ; RSS de 121 Mo à 930 Mo (passage sans charge concurrente) |
| OCR d'une page A4 rendue à 150 dpi | environ 9 s |
| OCR de la même page à 300 dpi | environ 17 s |
| RSS maximal observé | > 4 Go sur une page à 300 dpi |

Ces valeurs viennent du passage complet, fait sans charge concurrente. Sur les images IEB (photos, scans), la médiane monte à 24,7 s et le RSS à 4,8 Go (livrable 5).

**Conséquence.** Sur ce poste, l'OCR coûte de l'ordre de 10 s par page et plusieurs Go de mémoire. Un Batch OCR doit être séquentiel ou faiblement parallèle (1 à 2 travailleurs au plus), avec une borne de résolution.

## 4. PaddleOCR-VL-1.6 : contraintes d'inférence sur ce poste

| Voie | Prérequis (fiche officielle) | Faisabilité ici | Statut |
|---|---|---|---|
| Officielle PaddleOCR | PaddlePaddle ≥ 3.2.1 et `paddleocr[doc-parser]` ≥ 3.6.0, plus un safetensors spécifique | Variante CPU possible selon Paddle. C'est un second framework ML complet, en conflit potentiel avec numpy, opencv et safetensors du venv validé. | **NV**. Environnement isolé obligatoire. |
| Serveur vLLM (Docker) | GPU NVIDIA (`--gpus all`) | **Impossible** | Exclu |
| transformers | `transformers` ≥ 5.0.0, environ 1,9 Go de poids bf16 | CPU possible, mais limité à la reconnaissance par élément, pas à l'analyse de page.<br>Le bf16 n'a pas d'accélération matérielle sur l'i7-1365U (pas d'AMX). En fp32, environ 3,6 Go de poids. | **NV**. Latence attendue élevée, non mesurée. |
| GGUF / llama.cpp | Environ 1,8 Go (modèle + mmproj) | Voie CPU la plus légère a priori | **NV** |

Règles pour l'évaluation de PaddleOCR-VL (Phase 1 ou plus tard) :

- jamais dans le venv validé ;
- dans un venv dédié (`%LOCALAPPDATA%\VeriFlowX-Eval\paddleocr-vl`) ou un conteneur Docker CPU ;
- poids téléchargés dans un cache dédié, révision figée, avec accord préalable (le volume dépasse le plafond Phase 0) ;
- évaluation sur le même manifeste, comparée à la référence EasyOCR.

## 5. FFmpeg

Aucun besoin dans la V1. Si une source vidéo ou audio apparaît, OpenCV embarque déjà un backend FFMPEG pour la lecture.
La CLI ffmpeg serait une dépendance système à ajouter. Elle n'est pas requise pour des factures.
