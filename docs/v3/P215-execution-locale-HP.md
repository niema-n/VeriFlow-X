# P2.15-P2.18 — Exécution locale sur le HP : verdict et mesures

22 décembre 2026. TEST, QUAL, backend V2, frontend et Git préservés ; aucune dépendance téléchargée ; aucun entraînement lancé.

## 1. Matériel détecté

| Élément | Valeur |
| --- | --- |
| GPU | **Intel Iris Xe Graphics uniquement** (graphique intégré, 2 Go adressables, pilote 32.0.101.7088). **Aucun GPU NVIDIA**, pas de `nvidia-smi`, pas de CUDA |
| CPU | Intel Core i7-1365U, 10 cœurs / 12 fils (portable basse consommation) |
| RAM | 31,6 Go au total, ≈ 9,7 Go disponibles pendant les mesures |
| Python / PyTorch / ONNX Runtime | 3.11.9 / 2.15.0+**cpu** / 1.31.1 (fournisseurs : CPU et Azure) |

L'environnement validé (`%LOCALAPPDATA%\VeriFlowX\venv`) n'a pas été modifié. Compatibilité : PyTorch est une version CPU sans CUDA ; ONNX Runtime n'a aucun fournisseur GPU (ni CUDA, ni DirectML, ni OpenVINO). Le seul accélérateur existant, l'Iris Xe, exigerait `torch-xpu`, DirectML ou OpenVINO : gros téléchargements interdits ici, et un iGPU à mémoire partagée de 2 Go ne ferait pas mieux, au mieux, que les 10 cœurs.

## 2. Mesures locales réelles ([p215-local-probe.json](../../data/p212_public_proxy_v2/p215-local-probe.json))

Sonde de quelques minutes sur le paquet (aucun point de contrôle écrit), CPU 12 fils.

| Mesure | Valeur |
| --- | --- |
| Pas d'entraînement 512 px, lot 8 | 13,05 s, soit **1,63 s par échantillon** (lot 4 : 1,83 s) |
| 384 px, lot 8 | 7,76 s, **0,97 s par échantillon** |
| 256 px, lot 8 | 2,91 s, **0,36 s par échantillon** |
| Chargement + augmentation (1 processus) | 0,36 s par échantillon (base), **0,64 s** (`full_clutter`) |
| Inférence PyTorch 512 px | 0,50 s |
| RAM du processus | pic 0,87 Go à l'entraînement : la RAM n'est pas le facteur limitant |
| VRAM | sans objet (aucun GPU CUDA) |

## 3. Durée de la campagne : local contre Colab T4

Référence T4 mesurée en P2.14 : 0,161 s par échantillon et par époque à 512 px. Local : environ 1,63 s d'entraînement + une partie du chargement qui se recouvre mal avec le calcul sur un CPU partagé, soit ≈ 2,0 s.

| Poste | Échantillons | Colab T4 | HP (CPU) |
| --- | ---: | ---: | ---: |
| Validation croisée par fond | ≈ 48 600 | ≈ 2,5 h | **≈ 27 h** |
| Final (A1, A2, A3 × 2 graines) | ≈ 54 700 | ≈ 2,7 h | **≈ 30 h** |
| Bras 384 et 256 | ≈ 9 100 chacun | ≈ 0,4 h | ≈ 4 h |
| **Total** | | **≈ 5,6 h** | **≈ 61 à 67 h (plus de 2,5 jours)** |

Le HP est **12 fois plus lent** qu'un T4, sans compter la limitation thermique d'un processeur de 15 W en charge continue ni l'immobilisation de la machine.

## 4. Verdict

**NO-GO pour l'entraînement local** (aucun GPU compatible). Je ne lance pas d'entraînement CPU de plusieurs heures. Le mini-pilote GPU n'existe pas ; sa version CPU mesure le temps par époque (section 5). **GO pour tout le reste en local** : dry-runs, P2.16 (déjà mesuré), gel et notation P2.17, porte P2.18, tous exécutables sur CPU.

Alternatives étudiées sans exécution lourde : (a) **Colab T4 reste la voie recommandée** (≈ 5,6 h, notebook prêt) ; (b) campagne **réduite** locale si l'on y tient : pli « fond 05 écarté » seul (A2, 8 époques ≈ 600 échantillons/époque ≈ 2,7 h) pour savoir si le fond encombré s'apprend, sans engager les 60 h ; (c) bras 256 px seul (≈ 0,36 s par échantillon, ≈ 1,5 h pour 12 époques) mais sa qualité mesurée sans réentraînement était de 0,67 d'IoU ; (d) tout autre GPU (autre machine, service cloud) avec le même paquet et le même notebook.

## 5. Correctifs de fiabilité apportés

- **Faux positifs internes alignés sur la définition P2.5** : un négatif n'est un faux positif qu'avec une zone prédite d'au moins 8 % de l'image ; l'ancien critère « un seul pixel » rendait l'éligibilité des points de contrôle inatteignable (aucun `best_eligible.pt` en P2.14). Testé.
- Choix du périphérique explicite : `--device auto|cpu|cuda` ; une exécution réelle sans CUDA est **refusée** sauf `--allow-cpu-hours` ; le pilote mesure aussi la RAM (et la VRAM sous CUDA).
- Déjà en place : lot de 8, précision mixte activée seulement sous CUDA, point de contrôle à chaque époque, reprise, budget cumulé, synchronisation Drive, nom des ONNX selon la taille.
- Paquet recompilé : SHA-256 `c954fa1c5af34ef67bb59d74dd535db47f2cbf77b757444b292c55e45a4d37ad` ; notebook régénéré avec ce hachage ; 47 tests verts (dont 2 nouveaux).

## 6. Commandes exactes

```powershell
$py  = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$pkg = "$env:LOCALAPPDATA\VeriFlowX-P215\package"
# Mesure CPU d'une époque (≈ 100 paires, aucune campagne) :
cd $pkg; & $py -m scripts.v3_cv.p215_run --package . --out ..\pilot-cpu --pilot --device cpu
# Campagne : sur GPU (Colab), ouvrir scripts\v3_cv\P215_218_Colab_UNet.ipynb ; verrous AUTH_* à déverrouiller par vous.
# Locale, déconseillée (≥ 60 h), seulement avec votre autorisation explicite :
# & $py -m scripts.v3_cv.p215_run --package . --out ..\run --lobo --device cpu --allow-cpu-hours --i-have-p215-authorisation --budget-s 36000 --sync-to <dossier de sauvegarde>
```
