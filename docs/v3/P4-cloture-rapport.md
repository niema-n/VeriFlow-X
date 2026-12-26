# P4 — Interface React : rapport consolidé

**Clôture du développement de P4 : 2026-12-23. Verdict : GO avec réserves.** Les réserves sont toutes des validations réelles reportées à P6 (connexions OAuth, webcam physique, factures réelles) et la qualification de sécurité de P5. P5 n'est pas commencée.
Périmètre respecté : P1 à P3 non refaits, TEST/QUAL et bases existantes intacts (seule la base isolée `veriflow_p3_local` a reçu les données de test), aucun entraînement, aucun accès cloud, aucune approbation financière automatique, ni commit ni push.

## 0. Verdicts P4.1 à P4.12

| Tâche | Verdict | Preuve exécutée |
|---|---|---|
| **P4.1** Architecture et design system | **GO** | React 19, TypeScript strict, Vite 8, Tailwind 4, composants de type shadcn/ui, TanStack Query, React Router, Recharts, Zod, pdf.js. Identité VeriFlow X (indigo + turquoise), sidebar, topbar, thèmes clair/sombre (+ système), responsive, navigation clavier, lien d'évitement. D1 conservé (`--ui d1`). Captures 01, 19, 20 |
| **P4.2** Dashboard | **GO** | KPI égaux aux réponses de l'API (test e2e), montants TTC en BigInt par devise, documents par jour, source du texte, moteurs OCR (« non enregistré » si absent), activité, lots suivis, état des connecteurs. Aucun indicateur estimé. Captures 01, 02 |
| **P4.3** Gestion documentaire | **GO** | Import PDF/JPG/PNG (glisser-déposer, multiple, lot, 10 Mo/50 fichiers), recherche, filtres, pagination, statuts, suivi de lot réel jusqu'à « Terminé », téléchargement de l'original. Captures 03, 04 |
| **P4.4** Visionneuse | **GO** | PDF et images : zoom, rotation, navigation multipage (PDF de 3 pages testé), champs et provenance à côté, cellules de lignes (positions réellement fournies par l'extraction) en option ; aucun emplacement de champ inventé. Captures 05, 21 |
| **P4.5** Webcam et vidéo | **GO** (caméra simulée, vidéo synthétique ; physique → P6) | Permission explicite, résolution demandée vs négociée, capture manuelle et automatique assistée (qualité, résolution, doublons), import MP4 (sélection serveur), import d'image, **édition des quatre coins** (souris/tactile/clavier), redressement OpenCV, agrandissement ×1,5 mesuré, capture originale conservée, transmission à l'OCR. Captures 14 à 17 |
| **P4.6** Document Intelligence | **GO** | Texte brut par page, JSON structuré, mode d'extraction, moteur OCR, provenance par page, valeurs manquantes et ambiguïtés, gardes (accepté/vérifié/retenu) ; **aucun score de confiance artificiel**. Capture 06 |
| **P4.7** Revue humaine | **GO** | Formulaire par champ validé comme le serveur, motif obligatoire, valeur attendue envoyée (conflit **409** testé sur l'API réelle), historique des corrections. Pas d'approbation ni de rejet dans l'interface (décision humaine authentifiée : P5). Captures 07, 08 |
| **P4.8** Smart Matching | **GO** | Facture + bon de commande + bons de livraison, résultat global, liens, comparaison ligne à ligne, écarts (`invoiced_vs_delivered_discrepancy`), éléments non rapprochables, `financial_approval` affiché tel que renvoyé. Captures 09, 10 |
| **P4.9** Centre des anomalies | **GO** | Anomalies de l'API + calculées (doublons probables, champs absents, factures non analysées), filtres, lien vers le document. Capture 11 |
| **P4.10** Integrations Hub | **GO avec réserves** | Configuration, connexion (ouvre l'autorisation du fournisseur), déconnexion confirmée, synchronisation, historique, statistiques, erreurs lisibles, intervalle, **double verrou** et état réel du planificateur, URI de redirection, « Non configuré » sans identifiants, aucun secret au navigateur. Hugging Face et dossier surveillé : présentés pour ce qu'ils sont (ligne de commande ; réceptions observées). **Aucune connexion réelle** (P6). Capture 12 |
| **P4.11** Exports et monitoring | **GO** | JSON et CSV (filtre de statut), progression des lots, réceptions locales, historique des synchronisations, toasts, bandeau « serveur injoignable » et reprise automatique, rafraîchissement 2–20 s. Captures 13, 18 |
| **P4.12** Intégration et qualification | **GO** | Voir §1 à §4 |

## 1. Qualification exécutée

| Contrôle | Résultat |
|---|---|
| `tsc --noEmit` (inclut `frontend/contracts/veriflow-api.ts` et des assertions schéma ↔ contrat) | 0 erreur |
| ESLint (0 avertissement ; `dangerouslySetInnerHTML` et `eval` interdits par règle) | propre |
| Vitest | **25 tests** : schémas validés sur des **réponses réelles de l'API** (fixtures capturées), montants BigInt, géométrie des coins, règles de correction, dHash, analytique, erreurs API, composants (revue : validation locale puis 409 ; import ; éditeur de coins ; hub : « Non configuré », verrou, absence de secret) |
| Build Vite | OK, `frontend/dist` 3,6 Mo (pdf.js chargé à la demande) |
| **Playwright, 12 parcours sur la pile réelle** (proxy + API + worker + PostgreSQL isolé, Edge installé, caméra simulée) | **12/12** |
| axe-core (WCAG 2 A/AA) | 0 violation grave ou critique sur : tableau de bord clair et sombre, détail du document, intégrations, exports |
| Backend + non-régression, PostgreSQL isolé actif | **1006 tests passés, 0 ignoré, 0 échec** (dont 14 nouveaux sur les captures et 10 sur le relais) |
| Image Docker | surcouche `veriflowx-demo:p1-tesseract` reconstruite en 5 s sans téléchargement : contient `frontend/dist`, les 4 fichiers du pipeline OpenCV ; import des routes de capture vérifié ; interface servie par un conteneur jetable (repli SPA 200, 502 sans API) |

Défauts réels trouvés par ces contrôles et corrigés : (1) bouton de zoom dont le nom accessible ne contenait pas le texte visible et zone défilante non focalisable (axe) ; (2) le panneau de capture se réinitialisait après la transmission (lien de suivi disparu) ; (3) débordement horizontal mobile causé par un `sr-only` positionné hors du conteneur défilant ; (4) donut du tableau de bord invisible pendant l'animation ; (5) statut d'extraction « verified » affiché comme avertissement ; (6) **relais** : un POST refusé avant lecture du corps laissait ce corps dans la connexion keep-alive (réponse 501 à la requête suivante) : la connexion est désormais refermée après avoir vidé le corps (test de régression).

## 2. Modifications du backend (indispensables seulement)

- `backend/app/services/capture_service.py`, `backend/app/api/routes/captures.py` : `POST /api/v1/captures/analyze` (détection, netteté, luminosité, DPI estimé, avertissements, décision qu'aurait prise la capture automatique), `/rectify` (quatre coins validés comme le client : convexe, ≥ 2 % de l'image, dans l'image ; ×1,5 seulement entre 90 et 120 DPI ; jamais sous 90 DPI) et `/video` (échantillonnage 1 image/s, 60 s et 50 Mo maximum, 8 candidats, rejets comptés). Pipeline OpenCV existant réutilisé ; modèle neuronal non utilisé ; mode local et garde habituelle ; `review_required: true`, `financial_approval: false` toujours. Enregistrées dans `main.py` (branche locale). Aucun autre fichier backend modifié.
- Tests : `tests/test_captures.py` (14 : coins vrais à < 6 px, scènes vides/sombres/floues/basse résolution, coins dégénérés ou croisés refusés, vidéo avec doublons, MP4 invalide/trop long/trop gros, garde locale).

## 3. Relais same-origin (`frontend/serveur_local.py`) — sécurité préservée

Liste fermée étendue à : lecture des connecteurs, exports, texte extrait ; écritures de connecteurs (création, connexion, déconnexion, synchronisation, intervalle en PUT) ; captures. **Jamais relayés** : approbation, rejet, retour OAuth, OCR forcé, suppression ; PUT refusé (405) hors planification ; origine, Host, `Sec-Fetch-Site` et `Forwarded` contrôlés avant tout relais ; corps bornés. CSP inchangée dans son principe (aucun script ni style en ligne) avec `media-src 'self' blob:` pour l'aperçu ; `Permissions-Policy` limite la caméra à la page elle-même. `tests/test_frontend_server_p4.py` (10) + les 55 tests D1 existants passent.

## 4. Commandes de démarrage

Voir [frontend/README.md](../../frontend/README.md). En bref : `powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 build | start | status | stop`, puis http://127.0.0.1:18081/ (le port 18080 reste celui de la démonstration Docker). La stratégie d'exécution du poste bloque les `.ps1` non signés : toutes les commandes `.ps1` de ce dépôt (y compris `p3_oauth_guided.ps1` et `p212_webcam_guided.ps1`) se lancent avec `-ExecutionPolicy Bypass -File`.

## 5. Dépendances installées (périmètre « stack imposée »)

Node.js absent : version LTS portable v26.15.1 (41 Mo téléchargés, SHA-256 vérifié contre la liste officielle) dans `%LOCALAPPDATA%\VeriFlowX-Node\` ; 51 paquets npm directs (720 au total, 191 Mo) installés dans `%LOCALAPPDATA%\VeriFlowX-Node\modules-app\` et reliés par une jonction (hors OneDrive). Aucun navigateur n'a été téléchargé (Edge installé) ; polices système uniquement ; aucune ressource externe à l'exécution.

## 6. Limitations restantes

1. **Aucune connexion OAuth réelle, aucune webcam physique, aucune facture réelle** : reportées à P6 (checklist dans `P3-cloture-rapport.md` §0.6). Les parcours caméra utilisent la caméra simulée d'Edge (fichier vidéo synthétique) et des vidéos/images synthétiques.
2. **Pas d'approbation ni de rejet dans l'interface** : volontaire (aucune identité authentifiée avant P5) ; la correction de champs et son historique sont disponibles.
3. Le nom d'origine du fichier n'est pas conservé par l'API (nom stocké haché) : les documents sont identifiés par leur numéro, le fournisseur et le n° de facture. Le suivi des lots est mémorisé dans le navigateur (l'API n'a pas de liste de lots).
4. La liste des documents est filtrée et paginée côté navigateur sur l'ensemble renvoyé par l'API (pas de pagination serveur) : adapté à un usage local, à revoir pour de très gros volumes.
5. Hugging Face et la surveillance de dossier n'ont pas d'API de pilotage : l'interface le dit et n'affiche que ce qui est observable.
6. L'analyse détaillée d'une facture issue d'un scan relance l'extraction (OCR possiblement long) : elle est donc chargée à la demande ; pour un PDF natif elle est automatique.
7. La démonstration Docker en cours (port 18080) utilise encore l'ancienne image : relancez `docker compose up -d` pour la remplacer (non fait ici pour ne pas toucher à ses données).
8. L'audit axe-core automatisé ne remplace pas un audit d'accessibilité complet (lecteurs d'écran, contrastes de tous les états).
9. Le planificateur global reste invisible tant qu'aucun connecteur n'a d'intervalle (l'interface l'indique : « non observable »).

## 7. Fichiers

Créés : `frontend/app/` (47 fichiers source, 4 142 lignes TS/TSX/CSS/Python de tests e2e), `frontend/dist/` (build), `backend/app/services/capture_service.py`, `backend/app/api/routes/captures.py`, `tests/test_captures.py`, `tests/test_frontend_server_p4.py`, `scripts/p4_stack.ps1`, `docs/v3/captures-p4/` (21 captures authentiques), ce rapport. Modifiés : `frontend/serveur_local.py`, `frontend/README.md`, `backend/app/main.py` (2 lignes), `.dockerignore`, `Dockerfile.overlay-tesseract`, `.gitignore`, `frontend/contracts/veriflow-api.ts` (inchangé depuis P3), `VERIFLOW_X_ROADMAP_FINALE.md`. Inchangés : `frontend/public/` (D1), tout P1 à P3.
