# P2 — Clôture finale (2026-12-23, mise à jour de clôture technique)

Rapport consolidé des tâches restantes de P2. Rien n'a été entraîné ni téléchargé, TEST/QUAL non touchés, backend/frontend/Git inchangés.

## Tableau des statuts

| Tâche | Statut | Verdict technique | Verdict scientifique |
|---|---|---|---|
| P2.12 validation | **Fonctionnelle terminée** (15 scénarios synthétiques) ; validation **physique reportée à P6** (ni factures papier ni matériel) | GO fonctionnel | non évalué sur webcam ni factures réelles ; validation humaine P2.12 initiale toujours PENDING |
| P2.15 entraînement correctif | **Report formalisé** (`p215-deferral.json`) ; non exécutée | paquet et notebook préservés, hachés | aucun résultat |
| P2.16 optimisation CPU | **Terminée** pour le candidat figé (FP32/INT8, 512/384/256) | INT8 512 : latence OK à 4 threads, **non admissible** (règle gelée) | sans objet |
| P2.17 qualification | **Non exécutée** (QUAL non noté) | protocole figé intact | **NO-GO conservé** |
| P2.18 intégration | **Clôturée** : OpenCV + perspective + capture manuelle + revue humaine obligatoire, vérifiée par la matrice fonctionnelle et le parcours OCR → export | GO technique | modèle neuronal **non intégré** (NO-GO) |

## P2.15 — vérification et alternative à Colab

Recherche d'artefacts : aucun `progressive-decisions.json`, aucun résultat ou checkpoint P2.15 sur cette machine ni sur le Bureau. Seuls existent le paquet (`P215-colab-input.zip`) et les checkpoints P2.14 (8 modèles, T1-T4 × 2613/2614). **P2.15 reste explicitement non exécutée.** L'entraînement local est NO-GO (HP CPU, ≈ 12 à 25 × plus lent qu'un T4).

Alternatives gratuites (recherche web du jour, sources de blogs comparatifs dont les chiffres divergent : à confirmer sur le site de chaque fournisseur) :

| Option | Quota annoncé | Adéquation |
|---|---|---|
| **Kaggle Notebooks** | ≈ 30 h GPU/semaine (P100 ou T4), sessions ≤ 12 h, sans carte bancaire (vérification téléphone) | **la plus réaliste** : la campagne progressive (≈ 2,2 h T4) tient largement dans une semaine ; paquet de 619 Mo importable en jeu de données privé |
| Lightning AI Studio | ≈ 15 crédits/mois (≈ 22 h T4) | possible, quota plus serré |
| Colab gratuit | T4, aléatoire, sessions ≤ 12 h | déjà préparé, disponibilité non garantie |
| SageMaker Studio Lab | fermé aux nouveaux inscrits (30/07/2026) | écartée |
| Paperspace/DigitalOcean | crédits ≈ 15 à 30/mois | trop petit |

Recommandation : Colab (notebook prêt) en premier, **Kaggle en repli**, avec adaptation du notebook (chemins `/kaggle/input` et `/kaggle/working` à la place de Drive, GPU T4/P100 activé). Cette adaptation n'est pas faite : elle n'a de sens que si vous décidez de lancer P2.15. Téléverser le paquet vers un autre service est une action externe à autoriser par vous (le paquet contient des images SmartDoc et Open Images, aucun DEV/QUAL/TEST).

## P2.16 — FP32 vs INT8 (candidat figé T2-seed2613, VAL uniquement)

Source : `data/p212_public_proxy_v2/p216-finalise.json` et `.csv` (script `scripts/v3_cv/p216_finalise.py`). Réutilise les ONNX FP32/INT8 de l'étude P2.16 ; **les 7 autres checkpoints n'ont pas été quantifiés** (le paquet `onnx` n'est pas installé ; je n'ai rien téléchargé). 30 positives + 6 négatives VAL.

| Taille | Précision | IoU | Dice | Rappel | Contour | FP (6 nég.) | Médiane/p95, 2 threads | Médiane/p95, 4 threads | Taille | IoU des masques vs FP32 |
|---|---|---|---|---|---|---|---|---|---|---|
| 512 | FP32 | 0,887 | 0,939 | 0,967 | 0,651 | 0 | 0,357 / 0,556 s | 0,219 / 0,360 s | 5,97 Mo | 1 |
| 512 | INT8 | 0,874 | 0,931 | 0,960 | 0,625 | 0 | 0,219 / 0,263 s | **0,081 / 0,107 s** | 1,93 Mo | 0,958 |
| 384 | FP32 | 0,832 | 0,903 | 0,918 | 0,555 | 0 | 0,203 / 0,288 s | 0,091 / 0,129 s | 5,97 Mo | 1 |
| 384 | INT8 | 0,794 | 0,878 | 0,886 | 0,490 | 0 | 0,156 / 0,190 s | 0,050 / 0,066 s | 1,93 Mo | 0,909 |
| 256 | FP32 | 0,666 | 0,753 | 0,770 | 0,362 | 1 | 0,104 / 0,157 s | 0,087 / 0,127 s | 5,97 Mo | 1 |
| 256 | INT8 | 0,635 | 0,731 | 0,765 | 0,333 | 0 | 0,066 / 0,100 s | 0,056 / 0,139 s | 1,93 Mo | 0,828 |

- **Mémoire isolée (processus neuf, 512)** : FP32 349 Mo, INT8 333 Mo (≪ 4 Go).
- **Perte INT8 à 512** : IoU −0,013, rappel −0,007, contour −0,026. Divergence moyenne des masques : 0,78 % de l'image ; pire image `openimages_945782e5…` (6,9 %).
- **Règle d'admissibilité INT8 du protocole P2.17** (gelée : pertes IoU et rappel ≤ 0,02, désaccord moyen des masques ≤ 1 % des pixels de page, VAL de `manifest-p215`, 142 positives) : critères de perte respectés (sur ces 142 images l'INT8 est même meilleur : IoU +0,016, rappel +0,023 ; sur les 30 positives VAL du manifeste v2 il est légèrement moins bon, −0,013 et −0,007), **désaccord moyen 7,0 % > 1 % : INT8 NON ADMISSIBLE** (`p217-int8-admissibility-legacy-candidate.json`). Cela corrige la mention « INT8 512 retenu techniquement » de la roadmap : elle ne tient que pour la latence.
- **Latence** : la mesure est instable sur ce HP (même modèle INT8 512, 2 threads : 0,093 s dans l'étude P2.16, 0,219 s ici, sous charge de la machine). Seuils 0,150 / 0,300 s : INT8 512 les respecte à 4 threads (0,081 / 0,107 s) ; FP32 512 les manque à 2 threads. 384 et 256 respectent la latence mais perdent 0,04 à 0,22 d'IoU.
- **Lecture** : aucune variante ne franchit à la fois précision (contour ≥ 0,90 jamais atteint, 0,65 au mieux) et latence ; la quantification ne change pas le verdict scientifique.

## P2.17 — qualification

- Le protocole figé (`p217-protocol.json`, seuils inchangés : IoU 0,85, Dice 0,92, rappel 0,95, contour 0,90, FP ≤ 2 %, latence 0,150/0,300 s, RAM 4 Go, robustesse 0,99) est intact. QUAL **n'a pas été noté** (une seule notation autorisée, réservée au candidat P2.15 gelé) ; TEST scellé.
- Les résultats ci-dessus et ceux de P2.14 portent sur le **modèle P2.14** et ne constituent **pas** une qualification de P2.15.
- Application des seuils au candidat P2.14 : VAL IoU/Dice/rappel passent en FP32 (0,887/0,939/0,967), mais contour 0,651 < 0,90 ; DEV public (fond encombré) IoU 0,209 (P2.14, FP32 seulement, DEV consommé) ; faux positifs non démontrables (7 négatives). **NO-GO conservé.**

## P2.18 — intégration et clôture

- `scripts/v3_cv/p218_integration_gate.py` renvoie `opencv_manual_confirmation` (« no P2.17 qualification yet ») ; aucun modèle neuronal n'est intégré. Test de la porte : refus des signataires `ai`, du hachage non gelé, du mode principal sans pilote réel (tests existants, passés).
- Pipeline opérationnel : OpenCV propose le quadrilatère → correction de perspective → refus automatique < 90 DPI, ×1,5 entre 90 et 120 DPI, capture manuelle (touche `s`) toujours possible → déduplication → lot local → OCR hybride → extraction → contrôles financiers → facture « pending » → export JSON/CSV. Validé de bout en bout avec OCR réel en P3 (`data/p3_full_path/`, 3 documents) ; aucune approbation automatique.
- **Reste pour P4 (interface)** : la confirmation humaine du quadrilatère (déplacer les coins) et la revue de la facture sont des écrans à construire ; côté API, les captures arrivent déjà en `review_required: true`, `financial_approval: false`.
- Validation technique ≠ validation scientifique : la chaîne est vérifiée sur vidéos synthétiques et sur 2 PDF/images synthétiques ; aucune webcam physique, aucune facture réelle.

## Tests exécutés

- `scripts/v3_cv/test_p212_campaign.py` (4 nouveaux), `test_live_capture.py`, `test_p215_218.py`, `test_video.py` : 39 passés.
- Dry-run de l'analyse de campagne sur 2 vidéos synthétiques avec OCR réel (EasyOCR) : chaîne fonctionnelle (capture, rapport, 0 faux positif sur le négatif ; à 97 DPI, EasyOCR n'extrait aucun champ, ce qui concorde avec les mesures P3).
- Suite complète `tests/` sur PostgreSQL isolé (12 tests auparavant ignorés inclus) : terminée à 100 %, aucun échec (code de sortie 0, `-x`).

## Blocages et décisions

1. **Campagne webcam** : à exécuter par vous (guide : `P212-campagne-webcam.md`).
2. **P2.15** : décider Colab / Kaggle / report ; téléversement du paquet = action externe à autoriser.
3. **INT8** : non admissible sous la règle gelée ; le déployer exigerait un amendement versionné du protocole, que je ne fais pas.
4. Quantification des autres checkpoints : nécessite le paquet `onnx` (petit, à installer dans un dossier isolé sur votre accord).
5. Validation humaine P2.12 initiale : PENDING, inchangée.


---

# Clôture technique de P2 (2026-12-23)

Périmètre : P2 uniquement. Rien d'entraîné, rien de téléchargé, TEST/QUAL intacts, backend/frontend/Git inchangés ; P3 et P4 non touchés. Aucune intervention humaine requise.

## A. P2.12 — validation fonctionnelle (synthétique, **pas** une validation webcam)

Source : le PDF de facture fictive `facture-nominale` (rendu 150 DPI) posé sur un bureau synthétique en 1920 × 1080, 15 images/s, 4 s par scénario, passé dans `live_capture.run` (mêmes sélection, perspective, contrôle de résolution et déduplication que la webcam). Seuls les scénarios non couverts par les tests existants ont été ajoutés (`p2_video_e2e.py --matrix`, fonctions `SCENARIOS`/`functional_matrix`) ; la perspective simple, le flou fort, le noir, le bureau vide et les doublons étaient déjà testés et sont repris dans la matrice. Preuves : `data/p2_product_captures/functional/functional-matrix.json` et `.jpg` (planche : scène à gauche, capture à droite, chaque ligne étiquetée du résultat réel).

| Scénario | Résultat mesuré | Verdict |
|---|---|---|
| Référence ; perspective forte (trapèze prononcé) | 1 capture, perspective corrigée, IoU du quadrilatère avec la vraie page 0,995 | conforme |
| Faible luminosité modérée (gain 0,35) | 1 capture, 0,995 | conforme |
| Luminosité trop faible (gain 0,08) | 0 capture, rejet `quality` | conforme **après correction** (voir D) |
| Flou très léger (σ 0,6) | 1 capture | conforme |
| Flou σ 1,5 et σ 7 | 0 capture, rejet `quality` (netteté 5,5 et ≈ 1, contre 750 pour la référence ; seuil 50 inchangé) | conforme |
| Fond encombré (pile de feuilles sous la page, objets, marqueur en travers) | 1 capture, IoU 0,909, erreur de coins 1,31 % de la diagonale | **dégradé** : la pile élargit le quadrilatère (voir la planche), la revue humaine reste indispensable |
| Distracteurs (livre, téléphone, feuille blanche) à côté du document | 1 capture, IoU 0,995 : le bon rectangle est retenu | conforme |
| Distracteurs **seuls** (dont feuille blanche rectangulaire) ; bureau vide | 0 capture (`no_document`) | conforme |
| Résolution 720p (≈ 64 DPI) | 0 capture, rejet `resolution` | conforme |
| Résolution 1080p (≈ 97 DPI) | 1 capture agrandie ×1,5, `low_resolution` signalée | conforme |
| Séquence figée (doublons) | 1 capture, 3 doublons rejetés | conforme |
| Capture manuelle sur scène floue rejetée en automatique | capture acceptée, pixels d'origine, non redressée, `review_required: true` | conforme |

15 scénarios sur 15 conformes à leur attente. Honnêteté sur la méthode : l'attente du scénario « flou σ 1,5 » était initialement « capture » ; après mesure de la netteté (5,5, soit 100 fois moins que la référence à 97 DPI) je l'ai reclassée en rejet. Aucun seuil n'a été modifié. Aucune capture n'est approuvée financièrement et toutes exigent une revue.

## B. P2.15 — report formalisé

[`p215-deferral.json`](../../data/p212_public_proxy_v2/p215-deferral.json) consigne la décision, ses raisons, les conditions de réouverture et les empreintes conservées : paquet Colab (SHA-256 `4ae78252…`), notebook (`8ff2ff57…`), checkpoint candidat P2.14 (`b61dfd90…`) et les 8 checkpoints de la campagne P2.14. Aucun entraînement, aucun résultat P2.15.

## C. P2.16–P2.17 — consolidation (aucun benchmark relancé)

Les résultats de la section P2.16 ci-dessus sont repris tels quels : INT8 **rejeté** (désaccord des masques 7,0 % contre ≤ 1 % exigé), contour jamais ≥ 0,90, NO-GO scientifique conservé, seuils inchangés. **P2.17 n'est pas exécutée** : il n'existe aucun candidat P2.15 gelé, QUAL n'a pas été noté, et les mesures sur le modèle P2.14 ne sont pas présentées comme telles.

## D. P2.18 — vérification opérationnelle et défaut corrigé

- Porte : `p218_integration_gate` renvoie `opencv_manual_confirmation` ; le pipeline OpenCV est bien la solution opérationnelle (voir A pour la perspective, le contrôle de résolution, la déduplication et la capture manuelle).
- **Défaut présent et corrigé** : dans une scène trop sombre, le détecteur ne voit rien et l'opérateur recevait « no_document » au lieu d'un message de qualité. `process_frame` (scripts/v3_cv/live_capture.py) renvoie maintenant `quality` si la luminosité est sous le seuil existant (20) et qu'aucun document n'est détecté. Aucun seuil modifié.
- **Cas d'échec et abstention** (OCR réel, `data/p2_product_captures/failure-abstention.json`) : capture manuelle d'une scène très floue : 3 caractères lus, 7 champs vides ; page à 87 DPI : aucun montant, aucun numéro, aucune date (seule la devise EUR est lue) ; bureau vide : aucun texte. Aucune valeur n'est inventée ; l'abstention est la règle.
- **Intégration complète jusqu'à l'export** : reprise de la preuve P3 avec OCR réel, intacte car ni l'intégration ni le chemin OCR/extraction/export n'ont changé (`data/p3_full_path/p3-full-path.json` : 1440p et 1080p redressés, PDF natif ; montants exacts, factures « pending », 3 lignes CSV, aucune approbation automatique).
- **Confirmation humaine** : côté pipeline, elle est garantie par `review_required: true` et `financial_approval: false` sur chaque capture et par le statut « pending » des factures. L'écran où l'on confirme ou déplace les quatre coins est une tâche d'interface, hors P2.

## E. Tests exécutés

- `scripts/v3_cv/test_live_capture.py` (+ 6 tests de la matrice fonctionnelle, 17 au total), `test_p215_218.py`, `test_video.py` : **41 passés**.
- Suite complète `tests/` : **913 passés, 12 ignorés, 0 échec**. Les 12 ignorés sont les tests PostgreSQL, car Docker est arrêté sur cette machine ; ils étaient tous verts avec la base isolée lors de P3 (925 tests, aucun ignoré) et rien dans le backend n'a changé depuis. Une première exécution, avec les variables PostgreSQL pointant vers ce Docker arrêté, a donné 10 erreurs de connexion et 2 échecs, tous sur ces tests PostgreSQL.

## F. Validations physiques reportées à P6

Reportées faute de factures papier et de matériel : campagne webcam physique (outil prêt : `p212_webcam_guided.ps1`), pilote de factures réelles, ≈ 150 négatives réelles indépendantes, validation humaine P2.12 initiale (PENDING), campagne GPU P2.15 si elle est décidée. Les résultats synthétiques ci-dessus ne s'y substituent pas.

## G. Verdict final de clôture technique

**P2 est clôturée techniquement : GO.** Le développement attendu de P2 est terminé : pipeline OpenCV de bout en bout, politique de résolution, déduplication, capture manuelle, abstention, matrice fonctionnelle, porte d'intégration. **Il ne reste aucune tâche de développement P2 non terminée.** Restent seulement des validations physiques et une campagne GPU, toutes reportées, et deux limites connues non bloquantes : le fond très encombré dégrade le quadrilatère (IoU 0,91 sur la planche) et le modèle neuronal reste en NO-GO scientifique, donc non intégré.
