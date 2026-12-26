# Licences des dépendances

Généré par `scripts/p6_licenses.py` depuis les métadonnées des paquets installés (Python : `requirements.txt` ; npm : `frontend/app`). Inventaire technique, **pas un avis juridique**.

## Python (98 paquets épinglés)

| Licence | Paquets |
|---|--:|
| MIT | 34 |
| BSD-3-Clause | 17 |
| Apache-2.0 | 13 |
| BSD License | 4 |
| MIT License | 3 |
| BSD | 3 |
| Apache 2.0 | 2 |
| BSD-2-Clause | 2 |
| LGPL-3.0-only | 2 |
| inconnue | 2 |
| MPL-2.0 | 1 |
| MIT-0 | 1 |
| Apache-2.0 OR BSD-3-Clause | 1 |
| 0BSD | 1 |
| ISC | 1 |
| Apache License 2.0 | 1 |
| Unlicense | 1 |
| BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 1 |
| Apache-2.0 OR BSD-2-Clause | 1 |
| MIT-CMU | 1 |
| 3-Clause BSD License | 1 |
| Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | 1 |
| GNU Library or Lesser General Public License (LGPL) | 1 |
| ISC License | 1 |
| texte de licence intégral (voir le paquet) | 1 |
| PSF-2.0 | 1 |

## npm (85 paquets distincts installés, dépendances transitives comprises ; `npm ls` en compte davantage car il recompte les paquets partagés)

| Licence | Paquets |
|---|--:|
| MIT | 68 |
| ISC | 12 |
| Apache-2.0 | 2 |
| BSD-3-Clause | 1 |
| 0BSD | 1 |
| MIT AND ISC AND BSD-3-Clause | 1 |

## Licences à examiner avant toute redistribution

| Écosystème | Paquet | Version | Licence déclarée |
|---|---|---|---|
| python | certifi | 2026.10.23 | MPL-2.0 |
| python | psycopg | 3.3.6 | LGPL-3.0-only |
| python | psycopg-binary | 3.3.6 | LGPL-3.0-only |
| python | pymupdf | 2.0 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License |
| python | python-bidi | 0.6.12 | GNU Library or Lesser General Public License (LGPL) |

## Données, modèles et logiciels non Python/npm

| Élément | Licence / droits | Remarque |
|---|---|---|
| Tesseract OCR 5 et données `fra`, `eng` | Apache 2.0 | installé dans l'image Docker |
| EasyOCR et modèles de reconnaissance | Apache 2.0 (code) | modèles copiés depuis le volume de démonstration, non redistribués par le dépôt |
| PyMuPDF (MuPDF) | **AGPL-3.0 ou licence commerciale** | à examiner avant toute distribution ou service en réseau ouvert à des tiers |
| CORD v2 (30 tickets) | CC BY 4.0 | échantillon de test, jamais mêlé aux factures |
| IEB v1 | CC BY | jeu public de factures (benchmark OCR) |
| SmartDoc 2015 (segmentation) | usage de recherche, voir les conditions officielles | archive hors dépôt ; non redistribuée |
| Open Images (négatifs) | licences individuelles vérifiées une à une (46 négatifs) | `data/p212_public_proxy_v2/negatives*.json` |
| SROIE | droits d'usage non établis | **non téléchargé** |

Le dépôt ne contient **aucun fichier `LICENSE`** : le choix de la licence du projet relève de son auteur (décision listée dans la checklist de livraison).
