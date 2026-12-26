# VeriFlow X — Cahier des charges final

Version livrée le 2026-12-23. Ce document décrit ce que le produit **fait réellement** ; chaque exigence renvoie à son implémentation et à ses tests. Il distingue le développement terminé, la recette académique et l'aptitude à la production (§9).

## 1. Besoin métier et problématique

Les équipes comptables reçoivent des factures sous des formes hétérogènes (PDF natifs, PDF scannés, photos, pièces jointes de messagerie, dossiers partagés). La saisie manuelle est lente et source d'erreurs ; l'automatisation intégrale est risquée tant que l'extraction n'est pas fiable et qu'une approbation erronée a des conséquences financières.

**Problématique** : extraire de façon fiable les informations structurées d'images et de PDF par OCR (sujet académique n° 4 : *OCR-Based Information Extraction from Images and PDFs*), **sans jamais inventer une valeur** et **sans jamais approuver automatiquement une facture** : le système propose, contrôle et trace ; l'humain décide.

## 2. Objectifs et périmètre

| Dans le périmètre | Hors périmètre (assumé) |
|---|---|
| Acquisition (import, lots, dossiers, vidéo/webcam, connecteurs) ; prétraitement ; OCR hybride ; extraction structurée ; contrôles financiers ; rapprochement ; revue humaine ; approbation authentifiée ; exports ; sécurité, audit, monitoring ; conteneurisation | Exposition publique (HTTPS, MFA, ancrage d'audit : voir §9) ; validation sur factures réelles et connexions OAuth réelles ; modèle neuronal en production (NO-GO scientifique) ; fine-tuning de moteurs OCR ; comptabilité (écritures, paiement) |

## 3. Exigences fonctionnelles et traçabilité

Niveaux : **O** obligatoire (sujet 4), **R** recommandé, **A** fonctionnalité avancée ajoutée. Tests : fichiers sous `tests/` sauf mention (`e2e/…` = Playwright, `src/…` = Vitest). « Recette » = `scripts/p6_recette.py` (étapes R01–R15, `data/p6/recette-report.json`).

| ID | Exigence | Niv. | Implémentation | Tests / preuves |
|---|---|:-:|---|---|
| EF-01 | Importer un PDF ou une image (PDF, JPG, JPEG, PNG ; signature et taille vérifiées) | O | `routes/documents.py`, `document_service` | `test_documents.py`, `test_api.py` ; recette R02–R04, R14–R15 |
| EF-02 | Importer plusieurs fichiers en lot, rejeu idempotent sans doublon | A | `routes/batches.py`, `ingestion_batch_service`, `ingestion_job_service` | `test_ingestion_batches.py`, `test_ingestion_jobs.py`, `test_ingestion_worker.py` ; R05 |
| EF-03 | Surveiller un dossier et ingérer un jeu public (Hugging Face) | A | `ingestion_stream.py`, `huggingface_connector.py` | `test_ingestion_stream.py`, `test_external_ingestion.py` |
| EF-04 | Acquérir par vidéo MP4 ou webcam ; qualité, résolution, déduplication ; confirmation des 4 coins ; correction de perspective | A | `capture_service`, `scripts/v3_cv/{baseline,live_capture}.py`, `CornerEditor`, page Capture | `test_captures.py`, `e2e/p4.spec.ts` (caméra simulée) ; R06–R07 |
| EF-05 | Prétraiter : PDF → images à 150 DPI ; redressement, débruitage, contraste, binarisation (désactivés par défaut) | O/R | `image_preprocessing_service` | `test_image_preprocessing.py`, `data/p1_ocr/p17-experiments.json` |
| EF-06 | OCR sur CPU ; moteur configurable et tracé (PyMuPDF natif, Tesseract PDF scannés, EasyOCR images/repli) | O/A | `ocr_engine_service` (`OCR_ENGINE_POLICY`), `ocr_service`, `hybrid_extraction_service` | `test_ocr_engine.py` ; R03–R04 ; `data/p1_ocr/final/` |
| EF-07 | Extraire n° de facture, date, total et champs étendus (fournisseur, client, HT, TVA, devise) | O/A | `field_extraction_service` | `test_field_extraction_service.py`, `test_extraction_generalisation.py`, `test_document_fields.py` ; R02 |
| EF-08 | Contrôles financiers (HT + TVA = TTC, formats, devises) et abstention en cas d'ambiguïté | A | `field_verification_service`, `invoice_correction_service.check_invoice_values` | `test_field_verification.py` ; R08 |
| EF-09 | Extraire les lignes de facture | A | `line_item_extraction_service`, `invoice_line_item_service` | `test_line_item_extraction.py`, `test_invoice_line_items_a2.py` |
| EF-10 | Rapprocher facture, bon de commande, bons de livraison (quantités, montants, écarts) | A | `matching_service`, `matching_source_service`, `procurement_extraction_service` | `test_matching_b2.py`, `test_matching_c1.py`, `test_procurement_extraction.py` ; R09 |
| EF-11 | Corriger un champ : motif obligatoire, historique, conflit de modification (409) | R | `invoice_correction_service`, `ReviewPanel` | `test_invoice_corrections.py` ; R10 ; `e2e/p4.spec.ts` |
| EF-12 | Approuver ou rejeter : identité authentifiée, rôle validateur, motif, séparation des tâches ; jamais automatique | A | `invoice_validation_service`, `DecisionPanel` | `test_invoice_validation.py`, `test_p5_security.py` ; R11 ; `e2e/p5.spec.ts` |
| EF-13 | Visualiser documents (PDF/images, zoom, rotation, multipage), champs, provenance, anomalies | R | pages Documents, DocumentDetail, Anomalies | `e2e/p4.spec.ts`, `src/components.test.tsx` |
| EF-14 | Exporter en JSON et CSV (statuts, provenance, anomalies, corrections ; formules neutralisées) | R | `export_service`, `routes/exports.py` | `test_exports.py` ; R12 |
| EF-15 | Connecter Google Drive, OneDrive, Outlook (OAuth PKCE, lecture seule) ; synchronisation incrémentale, pagination, reprise, retry/backoff, idempotence | A | `oauth_service`, `connector_control_service`, `drive_connector`, `graph_connector`, `external_ingestion` | `test_connector_control.py`, `test_external_ingestion.py`, `test_p3_end_to_end.py` — **fournisseurs simulés** ; R13 |
| EF-16 | Synchronisation périodique configurable, désactivée par défaut (double verrou), sans exécution concurrente | A | `scheduler_loop`, `begin_run` (verrou de ligne + index unique) | `test_p3_scheduler_and_hygiene.py`, `test_p5_cli_and_concurrency.py`, `scripts/p5_race_probe.py` |
| EF-17 | Authentifier et autoriser par rôle (administrateur, opérateur, validateur, auditeur) | A | `backend/app/security/*`, `routes/auth.py` | `test_p5_security.py` (47 tests) ; R01 ; `e2e/p5.spec.ts` |
| EF-18 | Gérer les comptes ; premier administrateur sans identifiant par défaut | A | `routes/users.py`, `cli_users.py` | `test_p5_security.py`, `test_p5_cli_and_concurrency.py` |
| EF-19 | Journaliser les opérations sensibles (identité, corrélation, ajout seul, chaîne de hachage) | A | `security/audit.py`, migration `c6e8f3a1d2b7` | `test_p5_security.py` ; R14 |
| EF-20 | Surveiller : vivacité, disponibilité, base, migrations, worker, planificateur, file, latence | A | `routes/health.py`, `security/{metrics,heartbeat}.py`, page Système | `test_p5_security.py` ; R14 |
| EF-21 | Tableau de bord à partir de données réelles (aucun indicateur inventé) | R | page Dashboard | `e2e/p4.spec.ts` |
| EF-22 | Interface professionnelle, responsive, thèmes clair/sombre, accessible (WCAG A/AA) | A | `frontend/app` (React, Tailwind) | `e2e/p4.spec.ts`, `e2e/p5.spec.ts` (axe-core : 0 violation grave) |
| EF-23 | Évaluer une segmentation neuronale de documents (expérimental) | A | `scripts/v3_cv/*`, ONNX | `scripts/v3_cv/test_*.py` ; **NO-GO**, non intégré (§8) |

## 4. Exigences non fonctionnelles

| ID | Exigence | Mesure ou preuve |
|---|---|---|
| ENF-01 | **Sécurité d'accès** : toute route classée, refus par défaut ; session révocable ; CSRF ; verrouillage ; limitation des routes coûteuses | `docs/v3/P5-cloture-rapport.md` ; 91 tests P5 ; recette R01, R14 |
| ENF-02 | **Confidentialité des secrets** : mots de passe scrypt, jetons OAuth chiffrés, journaux et réponses sans secret | scan de secrets : 0 occurrence non justifiée ; tests P5 |
| ENF-03 | **Intégrité de l'audit** : ajout seul, chaîne vérifiable | triggers PostgreSQL ; `/audit/verify` ; test de concurrence à 4 processus |
| ENF-04 | **Résistance aux fichiers hostiles** : signatures, tailles, TIFF déguisé, noms de fichiers | recette R14–R15 ; `test_documents.py` ; `test_captures.py` |
| ENF-05 | **Performance OCR (CPU)** : Tesseract ≈ 0,8 s/page, EasyOCR ≈ 15 s/page, RAM 0,35 / 4,3 Go | `data/p1_ocr/final/p115-table.md` (mesures P1.15) |
| ENF-06 | **Reproductibilité** : dépendances épinglées (`requirements.txt`, `package-lock.json`), migrations Alembic montée/descente/montée, Docker Compose, installation depuis zéro | recette sur pile vierge ; P5 §9 ; `INSTALLATION.md` |
| ENF-07 | **Portabilité** : Windows 11 + Docker Desktop (validé) ; Linux non validé | `docs/v3/DEPANNAGE.md` |
| ENF-08 | **Observabilité** : corrélation de requêtes, métriques p50/p95 mesurées, états réels | page « État du système » |
| ENF-09 | **Accessibilité** : navigation clavier, libellés, contrastes ; axe-core A/AA | `e2e/*.spec.ts` |
| ENF-10 | **Maintenabilité** : tests automatisés (1184 backend, 36 frontend, 28 + 4 parcours Playwright), contrats TypeScript typés | `docs/v3/P6-recette-finale.md` |
| ENF-11 | **Honnêteté des données** : aucun score de confiance artificiel, aucune valeur inventée, provenance affichée, données synthétiques / publiques / réelles distinguées | `docs/v3/P6-consolidation-scientifique.md` |
| ENF-12 | **Licences et dépendances** : inventaire généré, vulnérabilités suivies | `docs/v3/LICENCES.md`, `data/p5/dependency-inventory.json` |

## 5. Conformité au sujet académique n° 4 — *OCR-Based Information Extraction from Images and PDFs*

Quatre étapes, 13 lignes de conformité (O obligatoire · R recommandé · E extension) tenues à jour depuis `P1-7-a-10-finalisation.md` §P1.10, avec le statut final :

| Étape | Exigence | Niv. | Statut final | Preuve |
|---|---|:-:|---|---|
| Acquisition | Jeu de données public type SROIE / Receipt OCR | O | **Couvert** : CORD v2 (CC BY 4.0, 30 tickets) et IEB v1 (CC BY, jeu public de factures) ; SROIE écarté (droits non établis) | `data/p1_ocr/p19-*` |
| Acquisition | Import PDF/images par l'application | O | Couvert (EF-01, EF-02) | recette R02–R05 |
| Prétraitement | PDF → images à 150 DPI | O | Couvert, plateau mesuré | `p17-experiments.json` |
| Prétraitement | Redressement | R | Couvert (option) | `test_image_preprocessing.py` |
| Prétraitement | Débruitage, contraste, binarisation | E | Implémentés et mesurés, **non activés** (aucun gain démontré sur données réelles) | idem |
| OCR | Tesseract sur CPU | O | **Couvert**, intégré (Docker) | recette R03 |
| OCR | Comparaison avec un autre moteur | E | Couvert (EasyOCR ; factures et tickets) | P6-tables-scientifiques §1–2 |
| OCR | Choix de moteur configurable et tracé | E | Couvert | `test_ocr_engine.py` |
| Extraction | Regex : date, total, n° de facture | O | **Couvert** | `test_field_extraction_service.py` |
| Extraction | Champs étendus | E | Couvert avec contrôles financiers | EF-07, EF-08 |
| Extraction | Contrôle par l'utilisateur et export | R | Couvert (EF-11, EF-14) | R10, R12 |
| Évaluation | Métriques sur échantillon | R | CER, WER, F1 mots, P/R/F1 champs, latence, RAM | P6-tables-scientifiques §1 |
| Limites | Reconnaître ce qui n'est pas qualifié | R | Couvert (§8–9) | ce document |

**Verdict académique** : les exigences obligatoires sont toutes couvertes ; les recommandations le sont ; les extensions avancées (comparaison de moteurs, politique hybride, capture vidéo, connecteurs, rapprochement, sécurité complète) vont bien au-delà du sujet.

## 6. Fonctionnalités avancées ajoutées (au-delà du sujet)

Politique OCR hybride qualifiée par catégorie · lots idempotents et worker avec reprise · capture vidéo/webcam avec correction de perspective et confirmation humaine · rapprochement facture/commande/livraison · connecteurs OAuth (PKCE, jetons chiffrés, synchronisation incrémentale, double verrou) · authentification, quatre rôles, séparation des tâches, audit chaîné · interface React accessible · Docker Compose reproductible · évaluation scientifique d'une segmentation neuronale (non retenue).

## 7. Limites

1. Les montants et champs sont extraits de documents **fictifs et publics** ; aucune mesure sur factures réelles anonymisées (checklist `P6-checklist-validations-utilisateur.md`).
2. Les étiquettes de la vérité terrain SmartDoc (segmentation) sont officielles mais **non revues par un humain** ; la validation humaine initiale P2.12 reste en attente.
3. Les connecteurs n'ont **jamais** été synchronisés avec un fournisseur réel.
4. La webcam physique n'a pas été essayée ; la caméra est simulée.
5. Le français est peu représenté dans les corpus d'évaluation ; l'extracteur abstient plutôt que de deviner.
6. EasyOCR est lent sur CPU (≈ 15 s/page) et lourd (4,3 Go de RAM) ; il n'est retenu que pour les images, où Tesseract est moins bon sur les tickets mesurés.

## 8. Perspectives

Validation sur factures réelles anonymisées · campagne d'entraînement P2.15 (reportée, notebook prêt) avec fond encombré et validation croisée par fond · HTTPS, MFA, ancrage externe de l'audit · publication GitHub et exécution du CI · pilote d'exploitation avec un volume de documents réel.

## 9. Trois niveaux de maturité (à ne pas confondre)

| Niveau | Verdict | Signification |
|---|---|---|
| **Clôture du développement** | **Atteinte** (P1 à P6) | toutes les fonctionnalités prévues sont implémentées et testées ; aucune tâche de développement ouverte |
| **Recette académique** | **Atteinte** | démonstrable de bout en bout sur données fictives, reproductible depuis zéro, évaluation scientifique documentée (y compris les résultats négatifs) |
| **Aptitude à la production / exposition publique** | **Non atteinte** | pas de HTTPS ni de MFA, journal d'audit sans ancrage externe, CI non exécuté sur GitHub, aucune validation sur données et fournisseurs réels, modèle neuronal NO-GO |
