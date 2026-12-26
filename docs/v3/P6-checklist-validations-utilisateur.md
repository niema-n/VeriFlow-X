# Checklist unique des validations nécessitant votre intervention

Aucune de ces validations n'a été faite : elles exigent du matériel, des documents réels ou vos comptes. **Elles ne bloquent aucune autre tâche de P6** : le produit est livré et démontrable sans elles, et ne doit **pas** être présenté comme validé sur ces points tant qu'elles ne sont pas faites. Rien de ce qui suit ne doit se faire sur une adresse exposée à Internet.

Règles communes : comptes et dossiers **de test** uniquement ; aucun mot de passe, jeton ou identifiant dans un fichier du dépôt, une capture ou un message ; si vous hésitez sur une donnée personnelle, ne l'utilisez pas.

| # | Validation | Durée | Prérequis | Ce que cela lèverait |
|---|---|---|---|---|
| V1 | Webcam physique | ≈ 30 min | une webcam couleur, 4 factures fictives imprimées | politique de capture (refus < 90 DPI, ×1,5 entre 90 et 120 DPI), faux positifs, qualité réelle |
| V2 | Factures réelles anonymisées | ≈ 1 h + anonymisation | 20 à 40 factures (PDF, scans, photos) | exactitude des champs, taux d'abstention, comparaison Tesseract/EasyOCR sur du réel |
| V3 | Google Drive réel | ≈ 30 min | un compte Google de **test** et un dossier de test | première synchronisation réelle, jetons, pagination |
| V4 | OneDrive réel | ≈ 30 min | un compte Microsoft de **test** et un dossier de test | idem (Microsoft Graph) |
| V5 | Outlook réel | ≈ 30 min | une boîte de **test** contenant 2 à 3 e-mails avec pièces jointes PDF/image | filtrage des pièces jointes, lecture seule |

## V1 — Webcam physique

1. Imprimez les 4 factures fictives (`%LOCALAPPDATA%\VeriFlowX-P212-real-campaign\print\` ; régénérables avec `scripts\v3_cv\p212_webcam_campaign.py`).
2. Lancez l'assistant : `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\v3_cv\p212_webcam_guided.ps1` (il repère la caméra couleur — évitez la caméra infrarouge —, déroule **12 sessions** : 8 positives et 4 négatives, puis produit le rapport). Guide détaillé : `docs/v3/P212-campagne-webcam.md`.
3. Ouvrez `…\report\contact-sheet.jpg` et notez les sessions où la page est coupée ou tordue.
4. **À me transmettre** : le rapport JSON/CSV, la planche de contact, vos observations. **Critère de réussite** : aucune capture sur scène négative ; résolution négociée correcte ; coins corrects sur ≥ 7 des 8 positives. Sinon la capture reste manuelle avec confirmation des coins (déjà le mode opérationnel).

## V2 — Factures réelles anonymisées

1. **Anonymisez** : remplacez noms, adresses, IBAN, numéros de TVA et de client par des valeurs fictives **en conservant la mise en page** (ou utilisez des factures de votre propre société sans données personnelles). Gardez les originaux hors du dépôt et hors OneDrive.
2. Créez un tableur de vérité terrain, une ligne par facture : `fichier, numero_facture, date (AAAA-MM-JJ), fournisseur, total_ttc, devise, nature (pdf natif / scan / photo), langue`. Remplissez-le **à la main, avant** de lancer l'application.
3. Démarrez la pile (`INSTALLATION.md`), importez les fichiers avec le compte opérateur, laissez le traitement finir.
4. **À me transmettre** : le tableur de vérité terrain et l'export JSON (compte validateur ou auditeur : *Exports et suivi*). Je calcule alors exactitude par champ, abstentions, valeurs fausses, et la comparaison des moteurs sur du réel. **Critère de lecture** : une valeur fausse pèse plus qu'une abstention (l'application doit s'abstenir plutôt que se tromper).
5. Si des factures sont en français, signalez-le : la couverture française est la plus faible de nos mesures.

## V3 — Google Drive réel

1. Suivez `docs/v3/P3-oauth-configuration.md` (§ Google) : projet Google Cloud de test, écran de consentement, **portée `drive.readonly` uniquement**, client OAuth « application de bureau ».
2. Dans un terminal : `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p3_oauth_guided.ps1 setup google` (colle l'identifiant client ; secret saisi masqué).
3. Démarrez la **pile locale** (`scripts\p4_stack.ps1 start`) — pas Docker V3 (le retour OAuth n'y est pas disponible).
4. Créez le connecteur (rôle administrateur, page *Intégrations*), `Connecter`, autorisez dans le navigateur **avec la même session** de VeriFlow X.
5. Première synchronisation : elle pose une **ligne de base sans rien importer**. Déposez **un** document de test dans le dossier, relancez : le résultat attendu est `created = 1`. Puis relancez encore : `replayed`, aucun doublon.
6. `Déconnecter` : le jeton local est supprimé et la révocation est tentée côté fournisseur. **À me transmettre** : l'historique des synchronisations (copie d'écran sans secret) et tout message d'erreur affiché.

## V4 — OneDrive réel
Identique à V3 avec Microsoft Entra : `p3_oauth_guided.ps1 setup microsoft`, portée `Files.Read`, fournisseur `graph_drive` (identifiants `drive_id` et `folder_id` du dossier de test).

## V5 — Outlook réel
Identique avec la portée `Mail.Read`, fournisseur `graph_mail`. Placez 2 à 3 e-mails de test avec pièces jointes PDF/image **et** une pièce jointe d'un autre type : seule la lecture des pièces PDF/images est attendue ; rien ne doit être envoyé ni modifié dans la boîte.

## Critères d'arrêt (à respecter)
Arrêtez et **ne poursuivez pas** si : une demande d'autorisation réclame une portée d'écriture ; l'application affiche un jeton ou un secret ; un document réel non anonymisé apparaît dans une capture ; une erreur inattendue touche le compte de test. Dites-le-moi : je corrige ou je documente, sans minimiser.

## Après vos validations
Transmettez les éléments demandés ; je mettrai à jour `P6-recette-finale.md`, le cahier des charges (limites) et la roadmap avec les **résultats réels**, y compris négatifs.
