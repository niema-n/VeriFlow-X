# VeriFlow X — Roadmap finale (reconstituée le 2026-12-22)

> Document maître (créé le 2026-12-22 depuis les rapports `docs/v3/`), tenu à jour à chaque lot. Dernière mise à jour : P7.B1–B2 — extraction documentaire (2026-12-25).

## Statuts

| Phase | Statut | Décision | Preuve |
|---|---|---|---|
| P1.1–P1.6 Document AI de base, garde P1.5 | Terminé | GO | `docs/v3/P1-qualification-document-ai.md` |
| P1.7 Prétraitement (150 DPI, deskew, débruitage, binarisation) | Terminé, **désactivé par défaut** | GO module / bénéfice non démontré sur réel | `P1-7-a-10-finalisation.md` |
| P1.8 Tesseract vs EasyOCR | Terminé | GO hybride (PDF scannés → Tesseract ; images → EasyOCR) | idem ; `data/p1_ocr/final/` |
| P1.9 Corpus public | Terminé | GO CORD v2 (30 tickets, CC BY) ; SROIE non téléchargé (licence) | `data/p1_ocr/p19-cord/` |
| P1.10 Matrice sujet 4 | Terminé | GO | `P1-7-a-10-finalisation.md` |
| P1.11–P1.15 Hybride, extracteur, export | Terminé | GO (image : surcouche `p1-tesseract`) | `P1-11-a-15-finalisation.md` |
| P2.12–P2.14 Proxy public, qualification | Terminé | P2.14 **NO-GO** | `P214-qualification-finale.md` |
| P2.15 Campagne corrective | **Report formalisé le 2026-12-23**, non exécutée, artefacts hachés | — (aucun entraînement GPU) | `p215-deferral.json`, `P215-P218-preparation.md` |
| P2.16 Optimisation ONNX CPU | **Terminée** (candidat P2.14 figé, FP32/INT8, 512/384/256) | INT8 512 : latence OK à 4 threads ; **INT8 non admissible** (désaccord des masques 7,0 % > 1 %, règle gelée) ; contour jamais ≥ 0,90 | `p216-finalise.json/.csv`, `p217-int8-admissibility-legacy-candidate.json` |
| P2.17 Qualification comparative | Protocole figé intact ; **non exécutée** (QUAL non noté, aucun candidat P2.15) | **NO-GO conservé** (candidat P2.14 : contour, DEV encombré, FP non démontrables) | `p217-protocol.json`, `P2-cloture-finale.md` |
| P2.18 Intégration conditionnelle | Porte exécutée (`opencv_manual_confirmation`) ; **P2 CLÔTURÉ TECHNIQUEMENT (GO), aucune tâche de développement P2 restante** | **OpenCV + correction de perspective + confirmation humaine** ; NO-GO scientifique du modèle neuronal conservé | `p218_integration_gate.py` |
| P2.12 validation fonctionnelle (synthétique) | **Terminée** : 15 scénarios sur 15 conformes (perspective, faible luminosité, flou, fond encombré, résolution, distracteurs, doublons, capture manuelle) ; défaut de message « scène sombre » corrigé ; fond encombré dégradé (IoU 0,91) | GO fonctionnel ; **validation physique (webcam, factures papier) reportée à P6** | `P2-cloture-finale.md` §A, `data/p2_product_captures/functional/` |
| Pipeline MP4/webcam | Vérifié de bout en bout (synthétique) | GO technique, revue humaine obligatoire | `P1-P2-cloture-et-preparation-P3.md` |
| P3.1–P3.6 Acquisition (PDF/images, lots, dossiers surveillés, Hugging Face, webcam, MP4 ; provenance, déduplication, persistance, états asynchrones) | **Terminé** (réutilisation + parcours simulé de bout en bout) | **GO** ; webcam physique reportée à P6 | `P3-cloture-rapport.md` §0 ; `tests/test_p3_end_to_end.py` |
| P3.7 Configuration et cycle de vie des connexions ; routes `/api/v1/connectors` (local uniquement) | **Terminé** | **GO** (fournisseurs simulés) | `test_connector_control.py` (21) ; smoke HTTP réel sur PostgreSQL isolé |
| P3.8 OAuth (PKCE, state, renouvellement, révocation, jetons absents/expirés/révoqués) | **Terminé** (simulé) ; assistant guidé `p3_oauth_guided.ps1` prêt | **GO avec réserves** : aucune connexion réelle (identifiants à fournir, **P6**) | `P3-oauth-configuration.md` |
| P3.9 Permissions minimales (lecture seule) et filtrage PDF/images/pièces jointes | **Terminé** | **GO** | `test_p3_scheduler_and_hygiene.py` (scopes) ; `test_external_ingestion.py` |
| P3.10 Protection des secrets (réponses API et journaux) | **Terminé** | **GO** | test des journaux (429, 401, expiration, révocation, déconnexion) |
| P3.11 Synchronisation incrémentale et résilience (curseur, pagination, reprise, 401/429/5xx, backoff borné, idempotence, concurrence, première synchronisation = ligne de base) | **Terminé** (réutilisé, vérifié sur PostgreSQL isolé) | **GO** | `test_external_ingestion.py` (34), `test_connector_control.py` |
| P3.12 Synchronisation périodique configurable, **désactivée par défaut** (double verrou : `CONNECTOR_SCHEDULER_ENABLED` + intervalle 15–1440 min) | **Ajoutée** (migration `b5d7e2a91c44`, route `PUT /connectors/{id}/schedule`) | **GO** | `test_p3_scheduler_and_hygiene.py` (8) |
| P3.13 Qualification globale (parcours simulé → export, contrats P4, routes connecteurs) | **Terminé** | **GO avec réserves** (aucune synchronisation réelle) | `P3-cloture-rapport.md` ; suite complète finale |
| P3 (verdict de la phase) | **Développement clôturé le 2026-12-23, aucune tâche de développement P3 restante** | **GO avec réserves** : validations réelles (OAuth, webcam) reportées à P6 | `docs/v3/P3-cloture-rapport.md` §0.6 (checklist P6) |
| Image Docker | Surcouche `veriflowx-demo:p1-tesseract` (Tesseract 5.5 + code P3) ; à reconstruire pour inclure le planificateur (facultatif, désactivé par défaut) | GO | `Dockerfile.overlay-tesseract` |
| Image Docker | Surcouche `veriflowx-demo:p1-tesseract` (Tesseract 5.5 + code P3) | GO | `Dockerfile.overlay-tesseract` |
| P4.1 Architecture et design system (React, TS, Vite, Tailwind, thèmes clair/sombre, responsive) | **Terminé** ; D1 conservé en secours | **GO** | `P4-cloture-rapport.md` ; captures 01, 19, 20 |
| P4.2 Dashboard (KPI réels) | **Terminé** | **GO** | e2e : KPI = API ; capture 02 |
| P4.3 Gestion documentaire (import, lots, filtres, suivi, téléchargement) | **Terminé** | **GO** | e2e import → « Terminé » ; captures 03-04 |
| P4.4 Visionneuse (PDF/images, zoom, rotation, multipage) | **Terminé** | **GO** | e2e PDF 3 pages ; captures 05, 21 |
| P4.5 Webcam et vidéo (permission, MP4, quatre coins éditables, qualité/résolution, OCR) | **Terminé** (caméra simulée, vidéo synthétique) | **GO** ; essais physiques → **P6** | e2e capture ; captures 14-17 ; routes `/captures/*` + 14 tests |
| P4.6 Document Intelligence (texte, provenance, ambiguïtés, sans score artificiel) | **Terminé** | **GO** | capture 06 |
| P4.7 Revue humaine (validation, motif, historique, conflit 409) | **Terminé** ; approbation/rejet volontairement hors interface (P5) | **GO** | e2e conflit réel ; captures 07-08 |
| P4.8 Smart Matching | **Terminé** | **GO** | e2e cohérent / écart ; captures 09-10 |
| P4.9 Centre des anomalies | **Terminé** | **GO** | e2e (doublon et montants incohérents réels) ; capture 11 |
| P4.10 Integrations Hub (OAuth, intervalle, double verrou, état réel) | **Terminé** (« Non configuré » sans identifiants) | **GO avec réserves** : aucune connexion réelle → **P6** | e2e ; capture 12 |
| P4.11 Exports et monitoring | **Terminé** | **GO** | e2e JSON/CSV, réseau coupé ; captures 13, 18 |
| P4.12 Intégration et qualification (proxy étendu, Docker, Playwright, axe) | **Terminé** | **GO** | tsc/lint propres, 25 tests unitaires, **12/12 parcours**, 1006 tests backend, 0 violation axe grave |
| P4 (verdict de la phase) | **Développement clôturé le 2026-12-23 ; aucune tâche de développement P4 restante** | **GO avec réserves** (validations réelles → P6 ; qualification de sécurité → P5, **non commencée**) | `docs/v3/P4-cloture-rapport.md` |
| P5.1 Authentification (sessions opaques, scrypt, verrouillage, écrans React) | **Terminé** ; aucun compte par défaut (`cli_users bootstrap`) | **GO** | `P5-cloture-rapport.md` §2 ; e2e connexion / changement obligatoire / révocation |
| P5.2 RBAC serveur (admin, opérateur, validateur, auditeur) et approbation protégée | **Terminé** : toute route classée (fermé par défaut), séparation des tâches | **GO** | matrice rôles × routes testée en HTTP ; captures 03, 07, 08 |
| P5.3 Sécurisation OAuth (jetons chiffrés, `state` lié à la session) | **Terminé** (mocks) | **GO avec réserves** : aucune connexion réelle (P6) | `P5-cloture-rapport.md` §4 |
| P5.4 Sécurité applicative (fichiers, CSRF, XSS, SSRF, limites, abus) | **Terminé** ; SSRF fermé dès la création des connecteurs | **GO** | tableau §5 |
| P5.5 Audit et traçabilité (chaîne de hachage, déclencheurs, corrélation) | **Terminé** | **GO avec réserves** : pas d'ancrage externe | §6, §13 ; capture 09 |
| P5.6 Secrets et dépendances | **Terminé** : 0 secret ; dnspython corrigé ; npm 0 vulnérabilité ; Node 26 LTS | **GO avec réserves** : Pillow (aucun correctif publié, `ImageMath` inutilisé) | `data/p5/secrets-scan.json`, `dependency-inventory.json` |
| P5.7 Observabilité (prêt/vivant, base, migrations, worker, planificateur, métriques) | **Terminé** | **GO** | capture 10 |
| P5.8 Docker Compose V3 | **Terminé** : 4 parcours e2e, persistance, sauvegarde/restauration vérifiées | **GO** (OAuth réel : pile locale) | `compose.v3.yaml`, §9 ; captures 11–14 |
| P5.9 CI/CD | **Préparé, non publié, non exécuté sur GitHub** ; étapes rejouées localement | **GO avec réserves** | `.github/workflows/ci.yml`, §10 |
| P5.10 Qualification finale | **Terminé** : **1184 tests backend passés, 0 échec** ; Playwright 28/28 (+ 4/4 conteneurisé) ; concurrence multi-processus (25/25 doublons avant, 0/25 après) | **GO avec réserves** | §11 |
| P5 (verdict de la phase) | **Développement clôturé le 2026-12-23 ; aucune tâche de développement P5 restante** | **GO avec réserves** (réserves permanentes §13 ; validations réelles → P6) | `docs/v3/P5-cloture-rapport.md` |
| P6.1 Qualification finale (5 tests P2.10 ignorés, suites, migrations, persistance) | **Terminé** : les 5 tests passent avec les artefacts locaux (aucun téléchargement) ; suites finales **backend 1189 passés / 0 ignoré**, frontend 36 tests, **Playwright 28/28 + Docker 4/4** | **GO** | `docs/v3/P6-recette-finale.md` §1 |
| P6.2 Recette métier de bout en bout (15 étapes, pile Docker vierge, OCR hybride réel) | **Terminé** : **15 étapes sur 15 réussies** sur pile vierge | **GO** (données fictives ; fournisseurs simulés) | `P6-recette-resultats.md`, `data/p6/recette-report.json` |
| P6.3–P6.4 Consolidation scientifique (OCR, OpenCV, U-Net, ONNX, INT8) | **Terminé** : 7 figures et 5 tableaux générés depuis les mesures ; NO-GO neuronal, rejet INT8 et report P2.15 conservés | **GO** | `P6-consolidation-scientifique.md`, `P6-tables-scientifiques.md` |
| P6.5 Cahier des charges final | **Terminé** : 23 EF, 12 ENF, traçabilité, conformité au sujet 4 | **GO** | `P6-cahier-des-charges-final.md` |
| P6.6 UML | **Terminé** : 7 diagrammes (modèle de données généré depuis le code) | **GO** | `docs/v3/uml/` |
| P6.7 Captures | **Terminé** : 38 captures indexées ; un défaut d'interface corrigé et recapturé | **GO** | `docs/v3/captures/INDEX.md` |
| P6.8 Documentation | **Terminé** : README, installation, guides, API (générée), sauvegarde, dépannage, risques, licences | **GO** | `README.md`, `docs/v3/*` |
| P6.9 Démonstration | **Terminé** : scénario de 12–15 min, pile « vitrine » isolée, comptes aléatoires, jeu de données cohérent | **GO** | `P6-demonstration.md`, `scripts/p6_demo.ps1` |
| P6.10 Livraison | **Terminé** : dépôt réduit de ≈ 364 à ≈ 46 Mo (venv et jeux tiers ignorés), licences inventoriées, checklist | **GO avec décisions de l'auteur** (licence, commits, publication) | `P6-checklist-livraison.md` |
| **P6 (verdict de la phase)** | **Clôture du développement : atteinte · Recette académique : atteinte · Aptitude à la production : NON atteinte** | **GO avec réserves** | `docs/v3/P6-recette-finale.md` |
| P7.B1 Extraction documentaire généralisable (représentation commune, Tesseract puis repli EasyOCR, champs, contrôles) | **Développé et évalué** (149 documents inédits : 796 champs exacts contre 378, 18 faux contre 43, 0 faux critique ; recette P6 15/15 sur pile Docker isolée avec le moteur) ; **non activé** (`DOCUMENT_ENGINE=legacy`) | **GO avec réserves** ; critère P2 (taux de faux) **non atteint** ; photos réelles : aide à la saisie seulement | `docs/v3/P7-gestion-documentaire.md` |
| P7.B2 Lignes sur images et scans (aperçu en lecture seule, non enregistré) | **Développé et évalué** ; Smart Matching non activé | **GO avec réserves** sur documents nets ; inutilisable sur photos réelles | idem §4 et §6 |
| P7.B.19 Conservation du texte brut | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.20 Preuves visuelles | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.21 Surlignage OCR | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.22 Réextraction avec moteur alternatif | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.23 Anomalies en français | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.24 Scores OCR natifs | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.25 Visualiseur ajusté | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.26 États des champs | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.27 Onglet Texte et provenance | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.28 Métadonnées OCR et migration | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.29 États de l'interface | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.30 Durée réelle | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.31 Copie et export TXT | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7.B.32 Parcours Playwright | Développé et testé sur pile isolée ; non déployé sur la vitrine | **GO avec réserves** | `docs/v3/P7-gestion-documentaire.md` §8 |
| P7 finalisation T1 Revue humaine des lignes (B2.2) | **Terminé** | **GO** (pile isolée) | `docs/v3/P7-gestion-documentaire.md` §9 |
| P7 finalisation T3 Nouvelle campagne (24 factures fictives) | **Terminé** : recette 116 champs exacts, 0 faux, 66/66 lignes | **GO avec réserves** (même auteur, pas de facture réelle) | §9.4 |
| P7 finalisation T4 Gestion documentaire | **Terminé** | **GO** | §9 |
| P7 finalisation T5 Version de démonstration (18091, image `p7-20261226`) | **Terminé** ; moteur P7 en profil expérimental | **GO avec réserves** | `docs/v3/P7-demonstration.md`, `scripts/p7_demo.ps1` |
| **Clôture globale avant soutenance (2026-12-26)** | 52 exigences P7.B auditées (intitulés B.1–B.18 et B.33–B.52 incertains) ; 13 modules | **Prêt pour la soutenance avec réserves ; non apte à la production** | `docs/v3/P7-cloture-globale.md` |
| **Clôture définitive du développement (2026-12-26)** | Propositions à l'import, relances, opérations groupées, correction multiple, extraction corrigée ; B.1–B.52 : 25 terminées, 27 avec réserves, 0 partielle, 0 non réalisée | **Prêt pour la soutenance avec réserves ; non apte à la production** | `docs/v3/P7-cloture-globale.md` |
| **Tableau de bord : refonte et qualification (2026-12-26, clos le 27)** | DASH.01–54 : 54 GO. Rapprochements enregistrables (migration `f1b7d3a9c5e2`), liste d'anomalies filtrée | **GO** | `docs/v3/P7-dashboard.md` |
| **Capture caméra, téléphone et vidéo (2026-12-27)** | CAM.01–20 : 8 GO, 11 avec réserve (matériel réel non essayé), 1 NO-GO (CAM.18, photos) | **GO avec réserves** | `docs/v3/P7-camera.md` |
| **Capture : corrections après essais physiques (2026-12-27)** | CAM.FIX.01–36 : 23 GO, 13 avec réserve ; modèle arabe intégré ; chaîne P7.5 (échecs réels : total lu, numéro et date non). Captures réelles d'essai encore illisibles ; photo pleine résolution à essayer | **GO avec réserves** | `docs/v3/P7-camera.md` |
| **OCR sur documents physiques (2026-12-28)** | CAP.OCR.01–27 : 16 GO, 8 avec réserve, 3 NO-GO (chiffres arabo-indiens, client, qualification physique). Chaîne P7.6 : un numéro faux corrigé par relecture de zone | **GO avec réserves** | `docs/v3/P7-camera.md` |
| **Module 03 — Capture caméra et vidéo : clôture (2026-12-28)** | Développement arrêté pour la soutenance, moteur figé à `4553365` ; réserves et NO-GO conservés au backlog | **Clôturé avec réserves (pas à 100 %)** | `docs/v3/CLOTURE-03-capture.md` |
| **Documents et Capture : reprise des réserves (2026-12-28, branche d'intégration)** | Périmètre V3 : écriture latine (fr, en, de, es) ; arabe et chiffres arabo-indiens **HORS PÉRIMÈTRE** ; détail dans [P7-cloture-finale](docs/v3/P7-cloture-finale.md) | **Non clôturé** : qualification sur documents réels neufs et essais matériels à faire ; non déployé |
| **Module Documents : consolidation (2026-12-27)** | DOC.01–43 : 42 GO, 1 avec réserve (DOC.38 : photos réelles attendues), 0 NO-GO | **GO avec réserves** | `docs/v3/P7-documents.md` |
| **Smart Matching : finalisation (2026-12-28)** | SM.01–40 ; 2 et 3 documents, plusieurs commandes, décisions, lots, anomalies ; intégré (`25debe9`), non déployé | Fonctions **GO avec réserves** ; **SM.36 NO-GO** (78/104, 0 faux « cohérent ») ; **SM.CLOT.08 partiel** | `docs/v3/SM-smart-matching.md`, `docs/v3/INTEGRATION-2026-12-28.md` |
| **Extraction avancée des tableaux (chantier distinct, lot Documents)** | TAB-01 en-têtes, TAB-02 totaux, TAB-03 pied de page lu comme ligne | **Ouvert, non commencé** | `docs/v3/CHANTIER-extraction-tableaux.md` |
| **Centre des anomalies (2026-12-28)** | ANO.01–35 et ANO.FIN.01–10 ; registre commun aux documents, tableau de bord et exports ; **intégré** (`e5b594d`), non déployé | **GO avec réserves** ; SM.36 **NO-GO** et SM.CLOT.08 **partiel** inchangés | `docs/v3/ANO-centre-anomalies.md`, `docs/v3/MIGRATIONS.md` |
| **Chantier Documents : 6 parcours navigateur** | DOC-NAV-01 à 06 | **Ouvert, non commencé** | `docs/v3/CHANTIER-documents-parcours.md` |
| P7.B3–B6 | Non commencés | — | — |

## Tâches restantes
1. **Validation utilisateur V3–V5 (checklist P6)** : `.\scripts\p3_oauth_guided.ps1 setup google|microsoft`, puis `connect google_drive|graph_drive|graph_mail` (compte et dossier de TEST) : première synchronisation réelle.
2. **Validation utilisateur V1 (checklist P6)** : exécuter `.\scripts\v3_cv\p212_webcam_guided.ps1` (12 sessions, ≈ 30 min, `docs/v3/P212-campagne-webcam.md`) pour valider la politique de capture sur de vraies captures caméra.
3. **Reporté (V2 + P2.15)** : campagne P2.15 non exécutée (Colab prêt, Kaggle en repli, voir `P2-cloture-finale.md`) ; ≈ 150 négatives réelles et pilote de factures réelles pour tout GO opérationnel du modèle neuronal (NO-GO scientifique conservé).
4. `OCR_PREPROCESS=auto` : non implémenté, prétraitement désactivé par défaut.
5. ~~P4~~ **Terminé**. ~~P5~~ **Terminé** (authentification, RBAC, audit, OAuth, Compose V3, CI préparée). Reste : **validations réelles** (checklist unique `docs/v3/P6-checklist-validations-utilisateur.md`, aucune ne bloque le reste) et, avant toute exposition, HTTPS + `SESSION_COOKIE_SECURE`, rôle de base sans droit de modification sur l'audit, exécution du workflow sur GitHub.
6. Reconstruction Docker complète (≈ 1,8 Go) : facultative, la surcouche suffit.
7. **P7 :** moteur en profil expérimental (non activé par défaut : critère P2 en échec) ; réunir des factures réelles (français, MAD) comme nouvel ensemble d'évaluation (EVAL P7 est consommé).

## Blocages
Identifiants OAuth absents (validations V3–V5, à votre charge) ; résultats Colab P2.15 absents (reporté) ; validation humaine P2.12 toujours PENDING ; SROIE : droits non établis.

## Intégrations — correction et qualification ciblée INTG (2026-12-28)

| Volet | État audité | Réserve restante |
| --- | --- | --- |
| OAuth Google Drive, PKCE, chiffrement des jetons, état honnête, RBAC | Implémentés côté application et qualifiés par tests simulés | Aucun client OAuth Google réel installé; aucune connexion réelle qualifiée |
| Portée Drive et navigation | Navigation paginée bornée à l'ascendance du dossier configuré; choix de portée depuis l'interface | L'ancre initiale est un `folder_id`; aucun sélecteur OAuth réel essayé |
| Imports Drive individuels et multiples | UI et API ajoutées; limite de 20; pipeline documentaire et reçus idempotents | API/Playwright avec MockTransport/réponses simulées; accès fournisseur réel absent |
| Déduplication, reprises, suppressions, historique, concurrence | Suites ciblées réexécutées sur PostgreSQL isolé; sélection répétée = rejouée | Simulation fournisseur; pas de preuve contre Google réel |
| Surveillance des dossiers locaux | Démarrage/arrêt UI/API; chemin isolé; publication `.ready`; import PDF réel en test local | Un seul watcher par processus; config volatile perdue au redémarrage de l'API |
| Synchronisation manuelle et périodique | Bouton et intervalle configurables; double verrou conservé et périodique désactivé par défaut | Pas de synchronisation fournisseur réelle observée |
| Hugging Face | CLI de jeux publics, explicitement séparée des connecteurs documentaires | Aucun changement de statut |
| Rapport et preuve d'interface | `docs/v3/INTG-integrations.md`; captures neuves dans `docs/v3/captures-intg/` | Capture Drive étiquetée simulée |

Décision : **fonctionnalités ciblées complétées et tests locaux/simulés passés; qualification Google réelle en attente; aucun GO production**. Cette entrée ne modifie aucune réserve ni décision antérieure. Voir [rapport INTG](docs/v3/INTG-integrations.md).

### Vérification d'intégration INTG (2026-12-28)

Intégration fast-forwardée sur 26c0019. Verdict technique **GO avec réserves** : parcours locaux et simulés vérifiés, connexion OAuth/Drive réelle non qualifiée faute d'identifiants; aucun GO production. Suite backend de la passe précédente : 2 280 passés, 2 ignorés. Les deux skips sont 	ests/test_anomaly_pg.py et 	ests/test_matching_pg.py, tous deux conditionnés par VERIFLOW_P11_TEST_POSTGRES_URL; ces tests PostgreSQL optionnels n'étaient pas configurés lors de cette exécution. Ils concernent les modules Anomalies et Smart Matching, pas les intégrations. Les réserves SM.36 (NO-GO) et SM.CLOT.08 (partiel) restent inchangées.

## Exports et suivi — EXP (2026-12-28)
Audit des exports CSV/JSON existants : les routes et le téléchargement Blob sont câblés; le relais exact et les E2E préexistants les couvrent. Le défaut signalé n'a pas été reproduit statiquement; aucune correction spéculative. XLSX absent et non requis par les contrats connus. GO technique CSV/JSON avec réserves : export de sélection/historique dédié/mesures volumétriques restent partiels. Voir docs/v3/EXP-exports-suivi.md. SM.36 NO-GO et SM.CLOT.08 partiel conservés.

## Exports et suivi — reprise EXP.COR (2026-12-28)
CSV/JSON sont téléchargés en navigateur et le XLSX OOXML a été ajouté avec feuille facture/lignes. GO technique limité aux formats et parcours ciblés; pas de GO de finalisation complète : sélection export, historique persistant, volumes au-delà de la limite 5 000 et suivi/reprises restent réservés. SM.36 NO-GO, SM.CLOT.08 partiel et réserves Google/Anomalies inchangés. Voir docs/v3/EXP-exports-suivi.md.

## EXP.FIN — finalisation Exports (28/12/2026)

Sur `dev/exports`, non fusionné : exports individuels/sélection/filtres CSV, JSON, XLSX ; historique persistant, données Matching enregistrées, lignes et provenance partagées ; pagination et correction du compteur de refus des lots. Limite implicite 5 000 retirée, lecture par 100 et fichier temporaire. Tests locaux actuels et volumes synthétiques 100/1 000/5 000/10 000. **GO technique avec réserves**, aucun GO production : latence grands volumes, charge concurrente, mémoire navigateur et accusé de sauvegarde locale non qualifiés. Migration additive `e5c9f3b7a012` à autoriser avant déploiement. Voir [rapport EXP](docs/v3/EXP-exports-suivi.md). Cette entrée remplace les constats fonctionnels EXP antérieurs ; connexion Google réelle, SM.36 NO-GO et SM.CLOT.08 partiel restent inchangés.

## Intégration EXP (2026-12-28)
La branche dev/exports jusqu'à 3beb483 est intégrée en fast-forward. GO technique avec réserves, détails et mesures dans docs/v3/EXP-exports-suivi.md. Migration e5c9f3b7a012 est unique tête Alembic et reste à autoriser avant toute application aux bases. Latence, charge concurrente, mémoire, Excel bureau et interruption brutale sont des réserves. SM.36 NO-GO, SM.CLOT.08 partiel, Google Drive réel et Capture physique restent réservés.

## FINAL.DOC — clôture avant soutenance (29/12/2026)

Corrections ciblées : rôle de colonne par géométrie/types/relations et preuves, lecture prudente des continuations, référence textuelle seule exclue des lignes de livraison (TAB-03), libellé HT explicite. En-tête inféré : confiance faible et revue requise. « Total amount » sans précision, plusieurs inconnus et géométrie changeante restent réservés. Six parcours Documents préparés/exécutés sur copie PostgreSQL. Détails : [rapport FINAL.DOC](docs/v3/FINAL-DOC-documents.md), gel et protocole indépendant dans `docs/v3/`.

SM.36 reste **NO-GO**, SM.CLOT.08 **partiel**. Aucune nouvelle qualification indépendante, aucune ancienne campagne OCR relancée. Capture physique, Google réel, réserves GEN et Exports conservés. Intégration autorisée conditionnée aux suites ciblées finales ; aucun GO production.

Clôture technique FINAL.DOC : 1 102 backend réussis, 1 skip fcntl Windows, 49 Vitest et 10 Playwright (6 parcours + 4 préparations) passés ; condition d'intégration locale satisfaite. Aucun GO indépendant SM.36 ni levée de SM.CLOT.08. Gel et détails dans docs/v3/FINAL-DOC-documents.md.

## FINAL.SM — qualification indépendante (29/12/2026)

Moteur `da962b6`, A1.2-final/B1.2-final : les trois empreintes du gel sont conformes. Runtime validé et PostgreSQL isolé neuf préparés. **Qualification officielle non exécutée** : aucun corpus neuf avec collecte et annotations indépendantes vérifiables identifié/fourni pendant cette passe. Les trois corpus antérieurs, les fixtures et les pièces de développement sont exclus. Aucune prédiction, aucune tentative officielle consommée ; métriques non mesurées, pas de score de substitution.

**SM.36 reste NO-GO ; SM.CLOT.08 reste partiel.** Les critères et les réserves des autres modules sont conservés. Rapport et preuves : [FINAL-SM-qualification.md](docs/v3/FINAL-SM-qualification.md), [préparation machine](docs/v3/FINAL-SM-preflight.json). Fournir le corpus indépendant et ses annotations avant de lancer l'unique exécution officielle.

## FINAL.GLOBAL — candidate de soutenance (29/12/2026)

Vérifications actuelles : 350 tests backend ciblés réussis, 1 skip fcntl Windows, 7 cas PostgreSQL Anomalies/Matching réussis, 49 Vitest et 15 Playwright (11 scénarios + 4 préparations). Lint, typecheck et build réussis ; huit modules accessibles sur copie isolée. Sauvegardes des deux bases de démonstration restaurées sur l'instance de test, données et pièces contrôlées, candidate e5c9f3b7a012 préparée.

**Réserve globale : campagne backend exhaustive interrompue au budget, non déclarée réussie.** Candidate technique ciblée avec réserves uniquement. SM.36 NO-GO pour absence de corpus indépendant confirmé, SM.CLOT.08 partiel, Capture physique, Google réel, GEN et Exports conservés. Rapport : [FINAL-GLOBAL-soutenance.md](docs/v3/FINAL-GLOBAL-soutenance.md). Aucun push ni déploiement ; vitrines 18084/18091 préservées.
