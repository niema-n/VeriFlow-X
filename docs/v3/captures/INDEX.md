# Index des captures d'écran

Toutes les captures sont **authentiques** : produites par les parcours Playwright sur l'application réelle (relais + API + worker + PostgreSQL isolé ; pour 11–14 de P5, la pile Docker V3), avec des documents **fictifs** et des comptes de test. Les cookies de session sont HttpOnly (invisibles) ; aucun jeton, secret ni donnée confidentielle ne figure à l'écran (mots de passe saisis masqués ; seuls des identifiants de test `e2e.*` / `docker.*` apparaissent). Elles sont régénérées par `npx playwright test` (voir `INSTALLATION.md` §D).

Références : **EF-xx** = exigence du cahier des charges (`P6-cahier-des-charges-final.md`) ; **P4-xx / P5-xx** = fichier sous `../captures-p4/` ou `../captures-p5/`.

## Interface et parcours métier (P4)

| Fichier | Légende | Exigence |
|---|---|---|
| [P4-01](../captures-p4/01-dashboard-sombre.png) · [P4-02](../captures-p4/02-dashboard.png) | Tableau de bord (thème sombre / clair) : KPI calculés sur les données réelles | EF-21, EF-22 |
| [P4-03](../captures-p4/03-documents-liste.png) | Liste des documents : recherche, filtres, pagination, statuts | EF-13 |
| [P4-04](../captures-p4/04-documents-import-suivi.png) | Import et suivi d'un lot (« Terminé ») | EF-01, EF-02 |
| [P4-05](../captures-p4/05-document-viewer-champs.png) · [P4-21](../captures-p4/21-viewer-multipage.png) | Visionneuse PDF (zoom, rotation, multipage) et champs extraits | EF-13 |
| [P4-06](../captures-p4/06-document-intelligence.png) | Texte OCR, provenance (moteur utilisé), valeurs manquantes | EF-06, EF-07 |
| [P4-07](../captures-p4/07-revue-conflit.png) · [P4-08](../captures-p4/08-revue-historique.png) | Revue humaine : conflit de modification (409) et historique des corrections | EF-11 |
| [P4-09](../captures-p4/09-matching-coherent.png) · [P4-10](../captures-p4/10-matching-ecarts.png) | Smart Matching : rapprochement cohérent et écart de quantité | EF-10 |
| [P4-11](../captures-p4/11-anomalies.png) | Centre des anomalies (doublon, montants incohérents) | EF-08 |
| [P4-12](../captures-p4/12-integrations.png) | Hub d'intégrations : « Non configuré », double verrou du planificateur | EF-15, EF-16 |
| [P4-13](../captures-p4/13-exports-suivi.png) | Exports JSON/CSV et suivi des traitements | EF-14 |
| [P4-14](../captures-p4/14-capture-video.png) · [P4-15](../captures-p4/15-capture-webcam.png) | Capture : vidéo MP4 et webcam **simulée** (avertissements de qualité) | EF-04 |
| [P4-16](../captures-p4/16-capture-coins.png) · [P4-17](../captures-p4/17-capture-redresse.png) | Confirmation des quatre coins et image redressée | EF-04 |
| [P4-18](../captures-p4/18-reseau-indisponible.png) | API injoignable : bandeau d'état, aucune donnée inventée | ENF-08 |
| [P4-19](../captures-p4/19-mobile-menu.png) · [P4-20](../captures-p4/20-mobile-documents.png) | Mobile : menu et liste de documents | EF-22 |

## Sécurité, administration et déploiement (P5)

| Fichier | Légende | Exigence |
|---|---|---|
| [P5-01](../captures-p5/01-connexion.png) · [P5-02](../captures-p5/02-operateur-connecte.png) | Connexion ; opérateur connecté (identité et rôle affichés) | EF-17 |
| [P5-03](../captures-p5/03-menu-admin.png) · [admin](../captures-p5/03-menu-admin.png) [opérateur](../captures-p5/03-menu-operator.png) [validateur](../captures-p5/03-menu-validator.png) [auditeur](../captures-p5/03-menu-auditor.png) | Menus des quatre rôles (l'API refuse de toute façon ce que le menu masque) | EF-17 |
| [P5-04](../captures-p5/04-administration-utilisateurs.png) | Administration des comptes et des rôles | EF-18 |
| [P5-05](../captures-p5/05-changement-obligatoire.png) · [P5-06](../captures-p5/06-session-revoquee.png) | Changement de mot de passe obligatoire ; session révoquée par l'administrateur | EF-17 |
| [P5-07](../captures-p5/07-decision-validateur.png) · [P5-08](../captures-p5/08-separation-des-taches.png) | Décision du validateur ; refus par séparation des tâches | EF-12 |
| [P5-09](../captures-p5/09-journal-audit.png) | Journal d'audit et vérification de la chaîne de hachage | EF-19 |
| [P5-10](../captures-p5/10-etat-systeme.png) | État du système (base, migrations, worker, planificateur, latence mesurée) | EF-20 |
| [P5-11](../captures-p5/11-docker-administrateur.png) · [P5-12](../captures-p5/12-docker-etat-systeme.png) · [P5-13](../captures-p5/13-docker-document-ocr.png) · [P5-14](../captures-p5/14-docker-audit.png) | **Pile Docker V3** : administrateur, état système, document OCR, audit | ENF-06 |

## Autres captures historiques

`../captures-p1/` (sorties authentiques du prétraitement et des moteurs OCR) ; `../../data/p2_product_captures/` et `../../data/p212_public_proxy_v2/p214-captures/` (planches de segmentation : réussites et échecs).
