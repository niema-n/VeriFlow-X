# FINAL.DOC — corrections documentaires et gel avant soutenance

Clôture du 29/12/2026 (travail commencé le 28/12). Branche `dev/final-documents`, base `4089fc7`.

## Résultat technique et réserves

Corrections développées sur le socle existant, sans modèle ni entraînement. **Aucun GO de qualification indépendante : SM.36 reste NO-GO et SM.CLOT.08 reste partiel.** Les tests ci-dessous sont des tests de développement/non-régression ; les anciens scores 56/104, 58/104 et 78/104 ne sont pas réévalués ni remplacés par ces résultats.

Une colonne inconnue peut être identifiée par rôle unique, géométrie et types des valeurs de plusieurs lignes : référence alphanumérique, description, quantité, prix ou montant. Les rôles numériques exigent la relation imprimée quantité × prix = montant, sans changer aucune valeur. Les cellules de devise sont lues par le parseur Decimal existant. Les en-têtes composés utilisent la normalisation et leurs mots de rôle, en complément des synonymes existants. Les exemples de développement ne constituent pas un vocabulaire propre aux documents de démonstration.

Les en-têtes connus rapprochés/fusionnés sont séparés aux limites de mots ; les en-têtes sur deux niveaux sont regroupés par chevauchement. Plusieurs colonnes inconnues, rôles concurrents, chiffres ambigus ou relations non concordantes restent refusés. Toute inférence ajoute preuves d'en-tête et lignes témoins, avertissement et **confiance faible** ; la revue humaine demeure obligatoire. Ce choix permet de lire des données utiles sans donner une fausse qualité de preuve à Smart Matching.

Les continuations de tableaux reprennent prudemment la géométrie de la page précédente ; côté facture, au moins deux cellules numériques doivent être ancrées. Les pages, coordonnées et valeurs imprimées restent dans la provenance. La fin de tableau absente reste signalée ; une mise en page différente, une continuation descriptive seule ou un tableau entièrement sans ancrage ne sont pas déclarés résolus. Aucun nombre ni total n'est créé pour faire réussir un contrôle.

TAB-03 : une référence textuelle isolée ne suffit plus à créer une ligne de livraison. Le pied de page « Copie du transporteur » est couvert par un test de développement et ignoré avec avertissement, sans règle spéciale reconnaissant cette phrase. TAB-02 : « Montant total HT » est reconnu explicitement ; **« Total amount » seul reste sémantiquement ambigu HT/TTC**, aucune promotion automatique en HT. Les sous-totaux/taxes existants et les crédits négatifs conservent leurs contrôles Decimal. Remises globales, frais non explicitement structurés et rôles fiscaux ambigus restent à revoir.

## Six parcours Documents

| Parcours | Cause ou action | Vérification |
|---|---|---|
| DOC-NAV-01 recherche/import/viewer | Numéros de fixtures réutilisés ; références de recherche, historique et nouvel import désormais distinctes, préparées par script | Pièce native neuve, recherche unique, import et comptage strict, viewer, lignes et original téléchargé. |
| DOC-NAV-02 approbation | Pas de défaut de droit reproduit sur la copie ; préparation de nouvelles pièces natives cohérentes à chaque exécution | Approbation, motif obligatoire, correction et séparation des tâches vérifiés sans assouplir les droits. |
| DOC-NAV-03 audit | Événements issus du scénario d'approbation du même lancement, plus dépendance à un ancien historique | Lecture réelle et vérification d'intégrité, traces par utilisateur et export audité. Pas de nouvel événement d'audit artificiel. |
| DOC-NAV-04 historique | Ancienne extraction à métadonnées nulles préparée explicitement par ID, sans recherche de numéro par OCR | Texte conservé, durée non mesurée et zone indisponible affichées explicitement. |
| DOC-NAV-05 proposition d'import | `/batches/inspect` se trouvait à la suite d'un commentaire dans la liste du relais frontend | Route restaurée dans la liste fermée, puis type/fournisseur proposés, doublon et saisie opérateur prioritaires vérifiés. |
| DOC-NAV-06 aperçu/refus/suivi | Même route masquée ; `/retry` était également commentée | Refus expliqué, aperçu, progression, détail du refus ; permissions API et sécurité d'import conservées. |

Le script `scripts/prepare_final_documents.py` travaille uniquement sur `veriflow_final_doc_local`, **copie PostgreSQL dédiée**. Il prépare des pièces de test natives et une extraction historique synthétique ; les comptes proviennent de l'environnement validé, hors Git. Les fixtures P4 d'origine sont copiées dans `%LOCALAPPDATA%/VeriFlowX-FinalDoc/fixtures`, sans les écraser. Les fichiers de test nouveaux sont ajoutés au stockage privé de la pile locale ; aucun fichier métier existant n'est réécrit. La pile utilise les recettes Python 3.11, Node et PostgreSQL déjà validées, API 18090 et UI 18081. `scripts/final_doc_stack.ps1` sépare la base et les PID de la pile P4.

## Suivi FINAL.DOC

| ID | Verdict de livraison |
|---|---|
| 01 | Worktree isolé créé depuis `4089fc7` ; runtime validé et copie PostgreSQL réutilisés. |
| 02 | Reprise directe de TAB-01/02/03 et DOC-NAV-01 à 06, sans nouvel audit général ni qualification ancienne. |
| 03 | Inférence structurée légère ajoutée ; abstention si le rôle n'est pas unique, confiance faible si inférence. |
| 04 | Rapprochement/fusion/multiligne existants conservés et étendus aux pièces de commande/livraison ; plusieurs inconnus restent une réserve. |
| 05 | Quantité/prix/montant peuvent être identifiés par relation ; références/descriptions et autres nombres conservés par le parseur. Remises/taxes/avoirs existants préservés, pas de correction automatique. |
| 06 | TAB-03 corrigé sans phrase codée en dur ; totaux et parasites restent filtrés ou signalés, pas de promesse de couverture universelle des pieds de page. |
| 07 | Continuation géométrique conservatrice développée ; bordures non nécessaires. Géométries différentes et continuations sans preuve numérique restent réservées. |
| 08 | Relations Decimal pour contrôle, preuves et revue obligatoire ; valeurs incohérentes non modifiées. |
| 09 | Six parcours exécutés réellement sur copie locale ; données de départ natives préparées par script versionné. |
| 10 | Français prioritaire, normalisation/synonymes existants FR/EN/DE/ES conservés ; aucune nouvelle qualification de langue, arabe hors périmètre V3. |
| 11 | Aucune réécriture de documents/corrections existants ; sécurité, persistance A2 et droits testés ; moteurs Matching, Capture, Intégrations et Exports inchangés. |
| 12 | Suites ciblées et non-régressions exécutées ; détail final des résultats ci-dessous. Aucun ancien corpus promu en preuve indépendante. |
| 13 | Moteur figé A1.2-final/B1.2-final ; empreintes et critères dans `FINAL-DOC-gel.json`, protocole indépendant préparé séparément. |
| 14 | Rapport, roadmap, backlog et chantiers actualisés ; commit et bundle autonome de livraison avec restauration vérifiée. |
| 15 | Intégration conditionnelle autorisée uniquement après tests ciblés passés ; résultat et référence finale dans le message de livraison. |

## Tests, gel et limites

Une première suite tableaux/procurement/généralisation a donné 140 réussites et deux assertions de version obsolètes. Une suite élargie a donné 1 032 réussites et une assertion de trace de version à actualiser. Les valeurs métier de cette assertion ont passé ; les versions attendues sont désormais A1.2-final/B1.2-final, y compris le nom de trace d'extraction persistante.

Le gel couvre les trois fichiers d'extraction dans `FINAL-DOC-gel.json` (SHA-256 UTF-8 avec fins de ligne LF pour permettre la vérification après restauration Windows). Les critères SM restent 0 faux cohérent, statuts exacts ≥ 90 %, anomalies attendues ≥ 90 %, médiane ≤ 2 s/dossier et une seule exécution officielle sur pièces neuves indépendantes. Le protocole exclut tous les documents utilisés pour ces corrections, les corpus 1 à 3 et les fixtures présentes. Les résultats des unités Matching sont des diagnostics de développement.

Résultat final : **1 102 tests backend réussis, 1 ignoré en 430,28 s**. Le seul skip est `tests/test_p7_documents.py:119` : verrou `fcntl`, module Unix indisponible sous Windows. Aucun succès Linux n'est déduit de ce skip. La suite inclut tableaux, procurement, généralisation, unités Matching B2/final, persistance A2, relais frontend, sécurité P5 et Documents P7.

Les six parcours passent dans un même lancement : **10 Playwright réussis** (4 préparations de sessions et 6 parcours). Une dernière dépendance du test P5 à un ancien événement `access.denied` a été supprimée en exécutant explicitement une tentative d'approbation opérateur, dont le refus 403 et l'audit sont vérifiés. Aucune assertion de droit n'a été retirée. Lint, **49 tests Vitest**, build TypeScript/Vite et typecheck final ont réussi. Les captures P4/P5 ont été renouvelées et trois nouvelles captures P7 sont dans `captures-final-documents/`.

Le moteur gelé et ces résultats satisfont la condition d'intégration technique demandée : aucun échec bloquant dans les suites ciblées. L'intégration locale se fait par fast-forward depuis `4089fc7`, après commit et contrôle des empreintes. Les bundles de livraison et le clone de restauration incluent la branche de développement et/ou la branche intégrée au commit communiqué. Aucun résultat indépendant SM.36 n'est revendiqué.

Réserves conservées : qualification indépendante SM.36 non réalisée ; SM.CLOT.08 partiel ; Total amount sans qualification HT/TTC ; plusieurs inconnus simultanés ; géométrie changeant entre pages ; OCR/scans non améliorés ; Capture physique, Google réel, Exports (latence, concurrence, mémoire, Excel et interruption) et réserves GEN inchangés. La suite serveur complète exigée par le chantier initial n'est pas revendiquée : cette clôture exécute les suites ciblées autorisées, dans le délai de soutenance. Aucun push ni déploiement.
