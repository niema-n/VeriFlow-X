# Guide utilisateur

Public : opérateurs, validateurs et auditeurs. Les captures citées sont dans `docs/v3/captures/INDEX.md`. Toutes les données de la démonstration sont **fictives**.

## 1. Se connecter

1. Ouvrez l'adresse de l'application (pile Docker : <http://127.0.0.1:18082/>).
2. Saisissez l'identifiant et le mot de passe fournis par l'administrateur. À la **première connexion** (mot de passe provisoire), l'écran « Choisir votre mot de passe » est obligatoire : 12 caractères minimum, différent de l'identifiant.
3. Après 5 échecs en 15 minutes, le compte est verrouillé 15 minutes (même avec le bon mot de passe) ; l'administrateur peut le débloquer.
4. La session se ferme après 30 minutes d'inactivité de votre part, ou à la déconnexion (icône en haut à droite).

Ce que vous voyez dépend de votre rôle :

| Rôle | Peut faire | Ne peut pas |
|---|---|---|
| **Opérateur** | importer, capturer (vidéo/webcam), lire, corriger, rapprocher, déclencher une synchronisation | approuver/rejeter, exporter, administrer |
| **Validateur** | lire, corriger, rapprocher, **approuver ou rejeter**, exporter | importer, capturer, administrer |
| **Auditeur** | tout lire, exporter, consulter l'audit et l'état du système | modifier quoi que ce soit |
| **Administrateur** | comptes, connecteurs, audit, état du système, export | corriger ou approuver des factures |

## 2. Importer des documents (opérateur)

- **Documents → Importer** : glissez-déposez des PDF, JPG, JPEG ou PNG (10 Mo par fichier, 20 fichiers et 50 Mo par lot). Renseignez le fournisseur.
- Le suivi du lot s'affiche (« Terminé » ou « En échec » avec le motif). Un lot renvoyé deux fois n'est **jamais** traité en double.
- Le texte est lu automatiquement : PDF avec texte → lecture directe ; PDF scanné → Tesseract ; image → EasyOCR. La source figure dans l'onglet « Texte et provenance ».

## 3. Capturer une facture avec la caméra ou une vidéo (opérateur)

1. **Capture caméra / vidéo** → choisissez *Vidéo MP4*, *Image* ou *Webcam* (le navigateur demande explicitement l'autorisation de la caméra).
2. L'application propose des captures nettes et dédupliquées, affiche les avertissements (flou, sombre, résolution) et les **quatre coins** détectés.
3. **Vérifiez et déplacez les coins** (souris ou clavier ; Maj = pas de 10 px). Rien n'est envoyé à l'OCR avant votre confirmation.
4. Validez : l'image est redressée (refusée sous 90 DPI estimés, agrandie ×1,5 entre 90 et 120 DPI) puis importée. Vous pouvez conserver la capture d'origine.

Conseil : la page doit occuper l'essentiel de l'image, bien éclairée, à plat.

## 4. Relire, corriger, rapprocher

- **Document → Champs extraits** : chaque valeur indique sa provenance ; une valeur absente ou ambiguë est **laissée vide** (le système ne devine pas). L'onglet « Lignes » liste les lignes de facture.
- **Revue humaine → Corriger un champ** : choisissez le champ, la nouvelle valeur (formats contrôlés), puis un **motif obligatoire**. Si quelqu'un d'autre a modifié la même valeur entre-temps, un conflit est signalé : rechargez et recommencez. L'historique (auteur, date, motif) est conservé.
- **Anomalies** : montants incohérents, champs manquants, doublons ; un clic ouvre le document.
- **Smart Matching** : choisissez une facture, un bon de commande et un ou plusieurs bons de livraison (PDF) ; le résultat détaille les écarts de quantités et de montants.

## 5. Approuver ou rejeter (validateur)

Dans **Revue humaine → Décision humaine** : saisissez un **motif** puis *Approuver* ou *Rejeter*. L'approbation est refusée si la revue est requise, si un champ est invalide ou manquant, si les montants sont incohérents, ou si **vous avez vous-même corrigé** la facture (un autre validateur doit alors décider). La décision est définitive, signée par votre identité et inscrite au journal d'audit. Il n'existe aucune approbation automatique.

## 6. Exporter (validateur, auditeur, administrateur)

**Exports et suivi** → *Télécharger JSON* ou *CSV* : statuts, provenance OCR, anomalies, historique des corrections. Les cellules CSV pouvant déclencher une formule sont neutralisées. Chaque export est journalisé.

## 7. Auditeur et administrateur

- **Journal d'audit** : filtres par action, acteur, résultat ; *Vérifier l'intégrité* contrôle la chaîne de hachage.
- **État du système** : base, migrations, worker, planificateur (désactivé par défaut), file d'attente, latence mesurée.

## 8. Messages fréquents

| Message | Signification |
|---|---|
| « Session absente ou expirée » | reconnectez-vous |
| « Permission insuffisante » | votre rôle n'autorise pas l'action (normal) |
| « Séparation des tâches… » | un autre validateur doit approuver cette facture |
| « Trop de tentatives » | patientez (verrouillage 15 min) ou contactez l'administrateur |
| « Le serveur local ne répond pas » | l'API est arrêtée ou redémarre : la page se rafraîchit seule |
