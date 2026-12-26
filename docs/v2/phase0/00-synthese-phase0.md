# VeriFlow X 2.0 — Phase 0 : audit, données et benchmark initial — synthèse

2026-12-10 — commit `bf3b95d`, arbre de travail courant, rien n'est commité.

## Livrables

| # | Livrable | Fichier |
|---|---|---|
| 1 | Inventaire technique V1 | [01-inventaire-v1.md](01-inventaire-v1.md) |
| 2 | Compatibilité matériel / ML | [02-compatibilite-materiel-ml.md](02-compatibilite-materiel-ml.md) |
| 3 | Catalogue des API et jeux de données vérifiés | [03-catalogue-sources.md](03-catalogue-sources.md) |
| 4 | Protocole de benchmark reproductible | [04-protocole-benchmark.md](04-protocole-benchmark.md) |
| 5 | Résultats mesurés | [05-resultats-mesures.md](05-resultats-mesures.md) |
| 6 | Risques et dépendances pour la Phase 1 | ci-dessous |
| 7 | Verdict et tâches proposées pour la Phase 1 | ci-dessous |

Scripts : `scripts/v2_phase0/`. Données et preuves : `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\`.

## Ce qui a été respecté

- Aucune modification des clusters 5432, 55432, 55433 ni 45434.
- Aucune migration, aucune connexion à une base.
- Aucune modification du code A1, A2, B1, B2, C1 ou D1.
- Le `.env` n'a pas été modifié.
  - **Incident :** une première tentative du générateur, lancée depuis la racine du dépôt, a fait charger le `.env` par `Settings`. Le garde-fou `check_settings` a stoppé le processus avant toute connexion (« DEBUG et SQL_ECHO sont interdits en production »). Aucune valeur n'a été affichée ni journalisée.
  - **Correction :** le générateur s'exécute maintenant dans un répertoire neutre, comme en P2.
- Aucune installation et aucun modèle téléchargé.
- Un seul téléchargement public : 37,3 Mo, sous le plafond de 50 Mo, avec une révision figée et 181 empreintes SHA-256 contrôlées.
- `uploads/` n'a pas été lu.
- Aucun secret dans les rapports, aucun commit.

## Chiffres clés (mesurés)

| Mesure | Valeur |
|---|---|
| Non-régression | **618 passed** |
| Robustesse | 191 documents, **0 échec**, 0 rejet |
| Temps par document | PDF natif : médiane **0,014 s**<br>Image via OCR EasyOCR CPU : médiane **24,7 s**, p95 45 s<br>RSS jusqu'à **4,8 Go** |
| Champs, périmètre V1 (synthétique FR) | **100 %** justes sur les PDF natifs<br>71 % justes et 29 % d'abstentions sur les rendus OCR<br>0 erreur affirmée |
| Champs, hors domaine (IEB, anglophone, multi-devises) | 4,9 % justes, 93,7 % d'abstentions, **1,4 % faux (18)**<br>Revue demandée sur 100 % des documents |
| Lignes A1 | PDF natif IEB : F1 0,75 avec un critère lâche<br>**Aucune ligne extraite sur les documents OCR** (72/72 en abstention) |

## 6. Risques et dépendances pour la Phase 1

| # | Risque | Gravité | Preuve | Parade proposée |
|---|---|---|---|---|
| R1 | **Erreurs OCR affirmées d'un ordre de grandeur** : un symbole monétaire est lu comme un chiffre de tête (15 104,64 → 515 104,64). | Haute | 6 cas, livrable 5 | Contrôle de vraisemblance : un TTC sans HT ni TVA cohérents ne doit jamais être présenté sans alerte. À traiter dans le moteur de règles, sans toucher l'OCR qualifié. |
| R2 | **Dates JJ/MM et MM/JJ confondues sans signalement** | Haute dès qu'il y a des fournisseurs hors FR | 7 cas | Toute date dont le jour et le mois sont ≤ 12, sans indice de locale, doit passer en abstention ou en alerte. |
| R3 | Devise déduite d'une mention isolée ; ZAR, NAD et USD non reconnus par les champs | Moyenne | 4 cas | Liste ISO étendue, abstention en cas de devises multiples. |
| R4 | Coût CPU et mémoire de l'OCR : environ 25 s et jusqu'à 4,8 Go par image ; pas de GPU | Haute pour le Batch | Livrable 5 | Moteur de jobs avec 1 à 2 travailleurs OCR, borne de résolution, file persistante, reprise. |
| R5 | Aucune ligne d'article sur les documents scannés ou photographiés | Haute fonctionnellement | 72/72 abstentions | Hors Phase 1 : c'est le sujet de l'évaluation PaddleOCR-VL / analyse de tableau. |
| R6 | MinIO archivé et non maintenu | Moyenne | GitHub `archived: true` | Connecteur S3 générique. Choisir SeaweedFS, Garage ou Versity après vérification de leurs notifications. |
| R7 | Le push Drive, Graph et Gmail exige un HTTPS public, incompatible avec l'API sur 127.0.0.1 | Moyenne | Docs officielles | Polling (jeton de page, delta, `historyId`). Aucune exposition réseau. |
| R8 | Aucune authentification : la sécurité repose sur l'écoute en local | Haute si exposé | Inventaire | Le Streaming reste local tant qu'une authentification n'est pas conçue. |
| R9 | PaddleOCR-VL : second framework ML, environ 1,9 Go de poids, CPU seul, conflits de dépendances | Moyenne | Fiche modèle | venv ou conteneur séparé, accord explicite avant le téléchargement des poids. |
| R10 | Biais de benchmark : l'IEB est publié par un éditeur, en anglais, sans BC ni BL | Moyenne | Fiche IEB | Construire un corpus synthétique FR/MA plus large (factures, BC, BL) avec une vérité terrain générée. |
| R11 | Accès aux autres jeux : Kaggle (compte), DocILE (jeton, conditions non vérifiées), provenance Voxel51 contradictoire | Faible | Livrable 3 | Demander à l'utilisateur s'il crée ces comptes ; lire les conditions avant tout usage. |
| R12 | Code V1 non commité | Moyenne | `git status` | Un commit de référence, décidé par l'utilisateur, avant toute modification de Phase 1. |
| R13 | D1 sur PostgreSQL : démonstration fonctionnelle sur PostgreSQL réalisée par l'utilisateur dans le navigateur (information de l'utilisateur, mise à jour du 2026-12-11). Il s'agit d'une démonstration, pas d'une campagne de tests : aucun test de production, de charge ou de sécurité n'a été réalisé, et aucun journal de cette démonstration n'a été versé aux preuves de la Phase 0. | Faible | Déclaration de l'utilisateur | Pas de parade nécessaire pour la Phase 1. Des tests de production restent à définir avant toute mise en service. |

## 7. Verdict

### **GO avec réserves**

**Raisons du GO :**

- la base V1 est stable : 618 tests verts et 0 échec sur 191 documents variés ;
- elle est exacte sur son périmètre (factures FR natives) et prudente hors domaine, avec 94 % d'abstentions et une revue demandée systématiquement ;
- l'environnement suffit pour un moteur de jobs sur CPU ;
- un protocole et un corpus reproductibles existent maintenant.

**Réserves, à lever ou à cadrer dans la Phase 1 :**

1. Les erreurs affirmées R1 et R2 doivent être couvertes par des garde-fous **avant** tout traitement en Batch à grand volume.
2. Le débit OCR (R4) impose un moteur de jobs séquentiel et borné. Aucune promesse de volume n'est possible sur ce poste.
3. Pas de connecteur Streaming exposé tant que R8 n'est pas traité : connecteurs en polling uniquement.
4. Le code V1 doit être figé par un commit de référence (R12) avant la Phase 1. C'est la décision de l'utilisateur.

## Tâches proposées pour la Phase 1 (non démarrée)

| Tâche | Objet | Critère d'acceptation |
|---|---|---|
| **P1.0 Référence** | Commit de référence de V1, à décider par l'utilisateur. Archivage du manifeste et du résumé du benchmark de Phase 0 comme base de comparaison. | 618 verts ; empreinte SHA-256 du manifeste notée. |
| **P1.1 Modèle de job** | Tables `job` et `job_item` : statut, tentatives, empreinte SHA-256 du fichier pour l'idempotence, horodatages, erreur. Migration écrite et testée sur SQLite. **Application sur le cluster 45434 seulement avec l'accord explicite de l'utilisateur.** | Tests de transitions d'état ; aucun doublon pour un même SHA-256. |
| **P1.2 Moteur d'exécution commun** | Travailleur local en processus séparé, réutilisant tels quels `extract_hybrid_document`, `extract_invoice_fields` et `extract_line_items`. Parallélisme OCR configurable (défaut : 1). Reprise après arrêt. Délai maximal par document. | Arrêt brutal puis reprise sans perte ni double traitement ; temps par document comparables à ceux de la Phase 0. |
| **P1.3 Entrée Batch** | Dossier ou liste de fichiers, puis un job. Lecture du manifeste. Rapport de lot (succès, échecs, abstentions, revues). | Rejouer le corpus de Phase 0 donne les mêmes résultats par document que `benchmark_v1`. |
| **P1.4 Entrée Streaming par polling** | Interface de connecteur commune. Premier connecteur : **dossier local surveillé**. Un connecteur S3 générique est conçu mais pas branché sur MinIO. Drive et Graph en polling sont reportés. | Un dépôt de fichier produit un job item unique, sans exposition réseau. |
| **P1.5 Garde-fous d'erreurs affirmées** (R1–R3) | Règles de vraisemblance sur le montant et la date (ambiguïté JJ/MM), devise multiple. Ajouts uniquement : abstention ou alerte, aucune modification de l'OCR qualifié. | Les 18 erreurs de la Phase 0 deviennent des abstentions ou des alertes ; 618 tests et le corpus synthétique inchangés. |
| **P1.6 Suivi dans D1** | Écran de lecture seule des jobs : état, progression, erreurs. Ajout à la liste de routes fermée, sans action d'approbation. | Tests du serveur relais et E2E. |
| **P1.7 Corpus synthétique étendu** | Générateur de factures, BC et BL FR/MA avec variations (mise en page, TVA multiples, avoirs), plus des rendus raster et dégradés. Lot `dev` séparé du lot `eval`. | Manifeste versionné, vérité terrain générée. |
| **P1.8 Évaluation isolée de PaddleOCR-VL-1.6** (optionnelle, sur accord) | venv dédié ou Docker CPU, poids environ 1,9 Go en révision figée, même manifeste. Comparaison avec EasyOCR : temps, mémoire, champs et lignes sur images. | Rapport comparatif. Aucune modification du venv validé. |
