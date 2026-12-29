# FINAL.SM — qualification indépendante du moteur figé

Date : 29/12/2026. Branche : `integration/documents-capture-gen`. Moteur de référence : `da962b6260c7026a901af4d20bdc7144537d48bb`.

**Verdict : qualification officielle non exécutée, faute de corpus indépendant et d'annotations vérifiables. SM.36 reste NO-GO ; SM.CLOT.08 reste partiel.** Il ne s'agit pas d'un échec mesuré du moteur sur un nouveau corpus. Aucune tentative officielle n'a été consommée, aucun score ni résultat ancien n'est substitué à une nouvelle qualification.

## Préparation effectivement exécutée

Les trois empreintes SHA-256 normalisées UTF-8/LF du manifeste `FINAL-DOC-gel.json` sont conformes :

| Moteur | SHA-256 vérifié |
|---|---|
| A1.2-final, lignes facture | `d0d27eee2693cfab0d432d0463db5b848d113b6a26b008b32c9ec6db734b9eb9` |
| B1.2-final, commandes/livraisons | `01cd10b8ba18ea5fd3f9fa6e7dcebd34eade6fb4dd0d171e76adc77887641316` |
| Inférence structurée | `ef17fae02986c4416ffdf04d9bb3c6d6634e8fff31bc2dd02689878431461b85` |

Runtime Python **3.11.9** réutilisé ; imports SQLAlchemy, psycopg et PyMuPDF réussis. Création de la base PostgreSQL **vide** `veriflow_final_sm_20261229` dans le serveur de test isolé `127.0.0.1:55460`, migration jusqu'à `e5c9f3b7a012`. Contrôles SQL réels : 0 document, 0 correction humaine et 0 résultat Matching. Aucune migration sur une base métier ou de démonstration. Aucun import de pièce ni appel d'extraction ou de rapprochement pour cette qualification.

Les preuves machine de préparation sont conservées dans [FINAL-SM-preflight.json](FINAL-SM-preflight.json) : horodatage UTC, commit, runtime, empreintes attendues/mesurées, compteurs SQL, sources examinées, statut d'exécution et métriques explicitement nulles. Ces données sont des preuves de préparation et de blocage, pas des résultats de qualification.

## Blocage d'indépendance

Le [protocole préparé](PROTOCOLE-SM-apres-FINAL-DOC.md) demande des pièces réunies et annotées par une personne qui n'a pas effectué les corrections, un manifeste fermé avant prédiction et l'exclusion des corpus 1 à 3, des tests et des fixtures de développement. Le nouveau chemin de corpus et l'identité/rôle de son collecteur et annotateur ont été demandés pendant cette passe ; aucun corpus recevable n'a été identifié dans les emplacements examinés au moment de cette clôture.

La recherche ciblée a porté sur les manifestes et annotations du dépôt, les dossiers `VeriFlowX-Dev/data`, `VeriFlowX-Dev/config`, les métadonnées corpus/qualification de `VeriFlowX-P7` et les fixtures `VeriFlowX-FinalDoc`. Les copies historiques de laboratoires ne deviennent pas indépendantes par changement de chemin. Aucun constat d'absence dans tous les supports ou toutes les sources publiques n'est revendiqué.

| Élément trouvé | Décision |
|---|---|
| Scripts et résultats des qualifications Matching 1, 2 et 3 | Exclus expressément ; aucun rejeu ni modification de leurs résultats. |
| `tests/`, corpus de développement et fixtures FINAL.DOC/P4/P7 | Exclus ; connus du développeur et/ou utilisés dans les corrections. |
| Manifestes publics/proxy P212 | Jeu de vision documentaire d'un autre module, sans dossiers liés facture/commande/livraisons ni vérité terrain Matching recevable. Non réaffecté à cette qualification. |
| `data/p212_real/annotations` | Uniquement `.gitkeep` dans ce worktree ; pas de nouvelles annotations Matching fournies. |
| Nouveau corpus et manifeste indépendant | Non reçus/vérifiés ; auteur des pièces et annotations non établi. |

Aucun corpus synthétique supplémentaire n'a été généré pour tenter de satisfaire artificiellement l'indépendance. L'absence de jeu recevable empêche de sceller les pièces, scénarios et annotations avant prédiction ; l'étape officielle demeure donc fermée.

## Métriques et critères

**Dossiers recevables identifiés : 0. Prédictions officielles : 0. Tentatives officielles consommées : 0.** Le dénominateur d'une qualification indépendante n'est pas défini : afficher « 0 faux cohérent » ou « 100 % » serait sans preuve.

| Mesure | Numérateur | Dénominateur | Valeur | Critère gelé / décision |
|---|---|---|---|---|
| Statuts exacts | Non mesuré | Dossiers recevables non définis | N/D | ≥ 90 % : non démontré |
| Anomalies attendues détectées | Non mesuré | Attendus de référence non fournis | N/D | ≥ 90 % : non démontré |
| Faux cohérents | Non mesuré | Corpus non évalué | N/D | Zéro obligatoire : non démontré |
| Abstentions | Non mesuré | Corpus non évalué | N/D | À publier, aucune observation |
| Erreurs d'extraction | Non mesuré | Documents non évalués | N/D | À publier, aucune observation |
| Latence médiane par dossier | Sans observations temporelles | 0 dossier exécuté | N/D | ≤ 2 secondes : non démontré |

Le périmètre temporel conservé est celui du gel SM : **lecture des PDF et rapprochement**, incluant les opérations documentaires nécessaires, et non le seul calcul sur des lignes déjà structurées. Aucun chronométrage d'import de dépendance ou de migration ne remplace cette latence. Les seuils n'ont pas changé.

La couverture deux/trois documents, livraisons partielles, écarts quantité/prix, taxes, remises, avoirs, doublons, pièces manquantes, multipages et structures inconnues reste **non évaluée**. Même statut pour le français prioritaire et les compléments EN/DE/ES ; arabe hors périmètre. Aucune catégorie n'a été supprimée ou adaptée aux capacités connues du moteur.

## Attribution des erreurs et verdicts

Aucune erreur de corpus n'a été observée, puisque le corpus n'a pas été exécuté. Les catégories OCR, reconstruction tabulaire, ambiguïté sémantique et moteur de rapprochement sont toutes **non mesurées**. Les causes des anciens dossiers ne sont pas attribuées à de nouveaux cas imaginaires.

- **SM.36 : NO-GO conservé**, qualification indépendante bloquée, sans nouveau résultat officiel.
- **SM.CLOT.08 : partiel conservé** ; cette passe ne requalifie pas la suite globale P7/Dashboard/Capture/conteneurs.
- Réserves FINAL.DOC, Capture physique, Google réel, GEN et Exports (latence, concurrence, mémoire, Excel bureau, interruption brutale) conservées.

## Traçabilité FINAL.SM.01 à 12

| ID | État |
|---|---|
| 01 | Fait : commit source et trois empreintes conformes. |
| 02 | Fait : runtime validé et base isolée neuve prête ; données métier et corrections existantes préservées. |
| 03 | Appliqué à l'admission : anciens corpus et fixtures exclus. |
| 04 | Bloqué : corpus neuf, collecteur et annotations indépendants non disponibles/vérifiés. |
| 05 | Blocage avant scellement ; moteur et seuils restent gelés, aucun manifeste fictif de documents créé. |
| 06 | Couverture exigée conservée, non démontrée faute de corpus. |
| 07 | Non lancé ; tentative officielle disponible. |
| 08 | Métriques N/D, numérateurs/dénominateurs manquants exposés, pas de calcul fictif. |
| 09 | Seuils inchangés, aucun critère déclaré réussi sans observations. |
| 10 | Catégories d'erreur N/D ; aucun développement ni correction du moteur. |
| 11 | SM.36 NO-GO et SM.CLOT.08 partiel conservés sur absence de preuve recevable. |
| 12 | Rapport, preuves de préparation, roadmap/backlog, contrôle final des empreintes, commit documentaire et sauvegarde restaurable. |

## Reprise requise

Fournir le chemin des nouvelles pièces, leur provenance, la personne indépendante responsable de leur collecte/annotation et un manifeste de référence (types, langues, devises, rattachements, lignes/totaux, statuts et anomalies attendus). Vérifier l'exclusion des documents de développement et fermer les empreintes avant toute prédiction. Le moteur et le protocole restent ceux du gel FINAL.DOC ; l'exécution officielle unique doit conserver ses sorties originales quel que soit le résultat. Le contrôle d'admission doit précéder tout lancement, même si la base et le runtime sont prêts.

Aucune campagne OCR/Matching ancienne relancée, aucun push, aucun déploiement. Aucun résultat officiel remplacé par un diagnostic. La sauvegarde documentaire de cette passe inclut ce rapport et le fichier de preuves machine ; son commit final est communiqué dans le bilan de livraison.

Confirmation reçue pendant la clôture : l'utilisateur indique qu'aucun nouveau corpus annoté indépendamment n'est disponible et demande de conserver SM.36 NO-GO/SM.CLOT.08 partiel, puis de passer à FINAL.GLOBAL. Ce blocage est donc confirmé, pas seulement inféré de la recherche locale.
