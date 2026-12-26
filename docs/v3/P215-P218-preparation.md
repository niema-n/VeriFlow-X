# P2.15 – P2.18 — Préparation du lot corrective, optimisation CPU, qualification et intégration conditionnelle

22 décembre 2026. **Rien d'entraîné, TEST scellé intact, backend V2 et frontend non touchés, seuils inchangés, résultats historiques préservés, aucun commit.** Tout ce qui suit est de la préparation, plus des mesures CPU légères (P2.16) sur le candidat P2.14 déjà figé. Point de départ : [P214-qualification-finale.md](P214-qualification-finale.md) (NO-GO : fond encombré non appris, latence, contours, faux positifs sur distracteurs).

## P2.15 — Campagne corrective

**Fond encombré réel, sans toucher à DEV.** Le fond 05 contient 30 documents ; P2.12 n'en avait gardé que 6 (DEV) et écarté les 24 autres comme paires croisées. Ces 24 vidéos de documents TRAIN/VAL étaient dans l'archive déjà téléchargée : 60 vidéos extraites (aucun téléchargement), **292 nouvelles frames** par la règle de sélection du protocole 2.1, dédupliquées par document en tenant compte des frames déjà retenues. Résultat ([manifest-p215.json](../../data/p212_public_proxy_v2/manifest-p215.json)) : TRAIN 86 / 87 / 64 / 90 / **90** frames sur les fonds 01-05, VAL 29 / 28 / 25 / 30 / **30**. **Les 6 documents DEV et leurs 37 images ne sont pas copiés dans ce manifeste** (testé).

**Séparation par document physique.** Trois ensembles de documents disjoints, 18 TRAIN, 6 VAL, 6 réservés à la qualification (testé sur les manifestes). Dans chaque pli de validation croisée par fond, l'entraînement utilise les 18 documents TRAIN sur quatre fonds et le rapport les 6 documents VAL sur le fond écarté : **document et fond disjoints** (assertion et test). Négatives : un auteur par image, jamais partagé.

**Le DEV P2.14 est consommé.** DEV public (fond 05) a été noté une fois pour un autre modèle : il n'est plus une évaluation indépendante. Il est exclu de la décision P2.17 et ne sert que de contrôle historique. À sa place, un **ensemble de qualification scellé QUAL** : les 6 documents DEV sur les fonds 01-04, **105 frames de 24 vidéos**, jamais entraînés, jamais vus, jamais notés (extraits et hachés seulement : [manifest-qual.json](../../data/p212_public_proxy_v2/manifest-qual.json)). Limite assumée : ses fonds sont vus à l'entraînement ; l'encombrement inconnu est couvert par le pli « fond 05 écarté » (24 documents sur le fond 05, jamais entraînés dans ce pli) et par VAL.

**Distracteurs rectangulaires.** Banque de 30 objets (livres, boîtes, tablettes, portables) découpés avec leurs masques sources dans les négatives **TRAIN** (30 auteurs ; ni VAL, ni DEV, ni exclues). Augmentation `full_clutter` : 1 à 3 objets collés **autour** de la page, jamais dessus, masque inchangé (testé, un défaut de débordement du flou a été trouvé et corrigé par un test).

**Bras** ([p215_config.json](../../scripts/v3_cv/p215_config.json)) : A1 = recette T2 sur les 5 fonds ; A2 = A1 + distracteurs + négatives à 2,0 ; A3 = démarrage à chaud depuis le candidat P2.14 ; A2_384 et A2_256 pour P2.16. Validation croisée par fond : 5 plis × (A1, A2), 8 époques, graine 2615. Final : A1/A2/A3 × 2 graines (2615, 2616), 12 époques, export ONNX et parité. Graines nouvelles (pas de réutilisation de 2613/2614).

Vérification : le dry-run CPU depuis le paquet exécute un pli (fond 05) et un entraînement final à chaud, avec validation, rapport par fond, export ONNX et parité vraie ; un second dry-run exerce le bras 384 px (export et parité vrais). Indication non exploitable (2 pas) : le candidat P2.14 donne IoU ≈ 0,32 sur les documents VAL du fond 05 contre 0,86-0,96 sur les fonds 01-04.

## P2.16 — Optimisation CPU ([p216_cpu_opt.py](../../scripts/v3_cv/p216_cpu_opt.py), [résultats](../../data/p212_public_proxy_v2/p216-cpu-optimisation.json))

Mesure sur le **checkpoint P2.14 figé**, VAL seulement, pipeline complet 1920 × 1080 (redimensionnement, remplissage, ONNX Runtime, restauration), 40 frames. Un modèle entraîné à 512 puis exécuté à 384/256 donne une **borne basse** : les bras 384/256 de la campagne tranchent.

| Taille / précision | Fils | Médiane / p95 (s) | IoU VAL | Rappel | Seuils 150/300 ms |
| --- | ---: | ---: | ---: | ---: | --- |
| 512 FP32 | 2 | 0,166 / 0,287 | 0,887 | 0,967 | médiane **non** |
| 512 FP32 | 4 | 0,129 / 0,172 | - | - | oui |
| **512 INT8 statique (QDQ)** | 2 | **0,093 / 0,124** | **0,874** | **0,960** | **oui** |
| 384 FP32 | 2 | 0,087 / 0,162 | 0,832 | 0,918 | oui |
| 384 INT8 | 2 | 0,060 / 0,080 | 0,794 | 0,886 | oui |
| 256 FP32 | 2 | 0,041 / 0,060 | 0,666 | 0,770 | oui |
| 256 INT8 | 2 | 0,028 / 0,039 | 0,635 | 0,765 | oui |

Constats : (1) l'**INT8 à 512 divise la latence par 1,8 pour 0,013 d'IoU et 0,007 de rappel**, modèle de 1,9 Mo : techniquement pertinent, sous la règle d'admissibilité préenregistrée (≤ 0,02 de perte) ; (2) la réduction de taille coûte cher sans réentraînement (0,055 d'IoU à 384, 0,22 à 256) ; (3) le niveau d'optimisation ORT « tout » bat « basique » de 20-35 % ; (4) **la latence est instable** : le même modèle fait 0,166 s ici et 0,294 s en P2.14 ; le protocole P2.17 impose donc trois répétitions et le médian des médianes, au lieu d'un seul passage. Le verdict de latence P2.14 est à réviser sous ce protocole, pas à effacer.

## P2.17 — Qualification comparative, protocole figé ([p217-protocol.json](../../data/p212_public_proxy_v2/p217-protocol.json), SHA-256 `4d905eae…`)

Figé **avant tout entraînement**. Seuils inchangés (IoU 0,85, Dice 0,92, rappel 0,95, contours 0,90, faux positifs 2 %, latence 150/300 ms, RAM 4 Go, robustesse 99 %). Contenu : partitions et statut de chacune ; règles de sélection de bras (portes LOBO diagnostiques : IoU moyen ≥ 0,80, pire pli ≥ 0,60, rappel ≥ 0,85 ; règle appariée de P2.14 ; règle de taille ; admissibilité INT8) ; gel du candidat (checkpoint, ONNX, protocole, manifeste QUAL) **avant** l'événement unique de notation QUAL ; méthodes comparées (candidat, OpenCV, P2.8, P2.10, candidat P2.14) ; protocole de latence ; cas de robustesse (noir, blanc, 1 × 1, niveaux de gris, 4K, portrait) ; règle de décision à trois issues.

[p217_qualify.py](../../scripts/v3_cv/p217_qualify.py) : `freeze`, `run`, `run --smoke`. Le `--smoke` a été exécuté sur VAL (QUAL intact, décision forcée « SMOKE ») : pipeline, six cas de stress, intervalles de Clopper-Pearson et latence fonctionnent. **Limite structurelle** : sans nouvelles négatives réelles (≈ 150 images indépendantes sans faux positif), le critère 2 % **ne peut pas être démontré** ; le meilleur verdict possible est alors « GO avec réserves » (intégration en ombre), jamais un GO opérationnel. Le critère des contours à 3 px peut être structurellement hors de portée pour des masques 512 px ; il est mesuré, pas écarté.

## P2.18 — Intégration conditionnelle ([p218_integration_gate.py](../../scripts/v3_cv/p218_integration_gate.py))

Logique pure, **sans aucune modification du backend ni du frontend**. Trois modes : `opencv_manual_confirmation` (défaut et tout NO-GO : OpenCV propose le quadrilatère, l'utilisateur confirme, corrige ou capture manuellement ; aucun résultat de modèle n'est présenté comme décision) ; `candidate_shadow` (le candidat tourne à côté, journalisé, invisible) seulement avec GO avec réserves **et** une autorisation écrite `p218-authorisation.json` signée d'un humain et nommant le hachage du candidat ; `candidate_primary` seulement avec GO opérationnel, pilote de factures réelles réussi et autorisation. Une autorisation signée « ai » est refusée ; un smoke n'ouvre rien. 8 tests.

## Notebook Colab unique ([P215_218_Colab_UNet.ipynb](../../scripts/v3_cv/P215_218_Colab_UNet.ipynb))

Paquet `P215-colab-input.zip` (%LOCALAPPDATA%\\VeriFlowX-P215\\), 619 371 100 octets, SHA-256 `c954fa1c5af34ef67bb59d74dd535db47f2cbf77b757444b292c55e45a4d37ad`, 3 919 fichiers vérifiés un à un ; contient TRAIN/VAL (pages à 960 px), banque de distracteurs, rejeu synthétique, poids P2.10 et candidat P2.14 ; **aucun fichier DEV, QUAL ni TEST** (contrôlé par noms de documents dans le notebook). Dix cellules : environnement, Drive + vérification, dry-run, mini-pilote avec projection du budget, trois verrous `AUTH_LOBO` / `AUTH_FINAL` / `AUTH_SIZES` (False), LOBO, final, tailles, empreintes. **Sauvegarde automatique sur Drive après chaque époque, reprise automatique** (relancer la cellule coupée) et **budget cumulé borné** (`TOTAL_BUDGET_S` = 25 200 s, le reste est recalculé à partir des résumés déjà sur Drive).

## Durée GPU estimée (T4, à confirmer par le mini-pilote)

Base mesurée : P2.14, 0,161 s par échantillon et par époque à 512 px (validation incluse).

| Poste | Calcul | Durée |
| --- | --- | ---: |
| Mini-pilote + dry-run | 1 époque, 100 paires | ≈ 5 min |
| Validation croisée par fond | 10 exécutions × 8 époques × ≈ 110 s | ≈ 2,5 h |
| Final (A1, A2, A3 × 2 graines) | 6 × 12 époques × ≈ 135 s | ≈ 2,7 h |
| Bras 384 et 256 | ≈ 15 min + ≈ 7 min | ≈ 0,4 h |
| **Total** | | **≈ 5,6 h**, plafond 7 h |

Puis, en local et sans GPU : P2.16 sur les ONNX produits, gel du candidat et P2.17.

## Décisions qui nécessitent votre autorisation

1. **Lancer la campagne** : déverrouiller `AUTH_LOBO` (≈ 2,5 h), puis `AUTH_FINAL` (≈ 2,7 h), puis `AUTH_SIZES` (≈ 0,4 h) ; je recommande de commencer par le LOBO, dont le résultat conditionne la suite.
2. **Notation unique de QUAL** (P2.17) après gel : autorisation distincte ; QUAL ne sert qu'une fois.
3. **Négatives réelles** : filmer ou fournir ≥ 150 images indépendantes sans document, faute de quoi le critère 2 % reste non démontrable et le plafond est « GO avec réserves ».
4. **Pilote de factures réelles** (protocole P2.12 initial, validation humaine toujours PENDING) : nécessaire à tout GO opérationnel.
5. **P2.18** : toute intégration (ombre ou principale) exige `p218-authorisation.json` de votre part ; sans NO-GO ni autorisation, **OpenCV avec confirmation utilisateur et capture manuelle reste le chemin de production**. Le développement correspondant du backend et du frontend n'est ni commencé ni autorisé ici.

## Tests exécutés

[test_p215_218.py](../../scripts/v3_cv/test_p215_218.py) (17 tests : plis LOBO et séparation, absence de DEV/QUAL dans le manifeste, QUAL scellé, distracteurs, seuils du protocole, taille d'échantillon du critère 2 %, règle de décision, porte P2.18) ; avec P2.13, P2.14 et P2.12, **72 tests verts**. Dry-runs CPU depuis le paquet : pli, final à chaud avec synchronisation Drive simulée, bras 384 avec export et parité.
