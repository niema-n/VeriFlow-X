# Démonstration finale — scénario de 12 à 15 minutes

Données **fictives** uniquement (`demo/data/*` et vidéo synthétique). Tout fonctionne **hors connexion** une fois les images Docker et les modèles EasyOCR présents (aucune fonction de la démonstration n'appelle Internet ; seuls les connecteurs réels en auraient besoin, et ils ne sont pas démontrés comme connectés).

## Préparation (la veille, 10 minutes)

```powershell
cd "C:\Users\nassi\OneDrive\Desktop\VeriFlow X"
python frontend\app\e2e\make_fixtures.py                              # vidéo de bureau synthétique et factures de test (optionnel : sinon pas d'étape vidéo)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 start     # pile « vitrine » isolée (http://127.0.0.1:18084/), administrateur initial
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 seed      # 5 comptes, 7 documents, 1 correction, 1 approbation, 1 rejet, 1 connecteur
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 accounts  # identifiants (fichier hors dépôt, mots de passe aléatoires)
```
Le seed dure ≈ 10 min la première fois (OCR sur CPU). Vérifiez : `p6_demo.ps1 status` → `ready`. Ouvrez **deux fenêtres de navigation privée** (opérateur / validateur) pour éviter les reconnexions.

**Arrêt** : `p6_demo.ps1 stop` (conserve les données). **Reprise** : `p6_demo.ps1 start`. Remise à zéro complète : supprimer le projet Compose `veriflowx-vitrine` **et ses volumes** (uniquement ce projet) puis refaire `start` et `seed`.

## Scénario

| Min | Écran / acteur | Action | Message à faire passer |
|---|---|---|---|
| 0:00 | — | Problématique : extraire des informations de factures (PDF, scans, photos) par OCR | trois principes : **ne jamais inventer** une valeur, **ne jamais approuver automatiquement**, **tracer** |
| 1:00 | Connexion (opérateur) | Connexion ; montrer le menu ; ouvrir `/users` à la main | rôles imposés **côté serveur** ; l'écran masqué n'est pas la sécurité |
| 2:30 | Documents (opérateur) | Importer `demo/data/facture-nominale.pdf` ; suivre le lot ; rejouer le même envoi | lot **idempotent**, aucun doublon ; PDF natif lu sans OCR |
| 4:00 | Document → Champs, Texte et provenance | Ouvrir la facture **scannée** puis l'**image** déjà importées | moteur **hybride** : Tesseract (PDF scannés), EasyOCR (images) ; valeurs absentes laissées vides |
| 5:30 | Capture (opérateur) | Vidéo MP4 → candidats → **quatre coins** → redresser → importer | correction de perspective **confirmée par l'humain** ; avertissements de qualité ; caméra **simulée** |
| 7:30 | Anomalies | Facture incohérente ; tentative d'approbation (validateur) | contrôles financiers ; approbation **refusée** (422) |
| 8:30 | Smart Matching | facture nominale puis **surfacturée** avec le bon de commande et le bon de livraison | écart « quantité facturée supérieure à la quantité livrée » |
| 9:30 | Revue humaine (opérateur) | Corriger un champ **avec motif** ; montrer l'historique ; provoquer un conflit depuis un second onglet | correction tracée, auteur et motif ; **conflit de modification** détecté |
| 10:45 | Décision (validateur A puis B) | A corrige puis tente d'approuver → **séparation des tâches** ; B approuve | l'auteur d'une correction n'approuve pas ; décision **signée** et définitive |
| 12:00 | Exports (validateur) puis Audit (auditeur) | Export CSV/JSON ; filtrer l'audit sur `invoice.approve` ; **Vérifier l'intégrité** | exports contrôlés et audités ; journal chaîné, sans secret |
| 13:00 | État du système (auditeur) | base, migrations, worker, planificateur **désactivé** | surveillance réelle, double verrou du planificateur |
| 13:45 | Conclusion | Résultats scientifiques et limites | NO-GO neuronal assumé, INT8 rejeté, **aucune validation sur factures réelles** ; pas prêt pour une exposition publique |

## Plan de secours

| Incident | Réponse |
|---|---|
| OCR lent à l'import en direct | utiliser les documents déjà importés ; l'import natif reste instantané |
| Pas de caméra / vidéo manquante | la capture se démontre avec une **image** (`demo/data/facture-nominale-150dpi.png`) ou une vidéo MP4 quelconque ; dire qu'elle est simulée |
| Docker arrêté | démarrer Docker Desktop puis `p6_demo.ps1 start` ; les données sont conservées |
| Session expirée | se reconnecter ; les comptes sont dans `p6_demo.ps1 accounts` |
| 429 (verrouillage) | patienter 15 min ou `cli_users unlock` (voir `GUIDE-ADMINISTRATEUR.md`) |

## Ce qu'il ne faut pas dire
« Validé sur factures réelles », « le CI GitHub est vert », « prêt pour la production », « le modèle neuronal est intégré », « connecté à Google/Microsoft » : rien de cela n'est vrai à ce jour (`P6-recette-finale.md`).
