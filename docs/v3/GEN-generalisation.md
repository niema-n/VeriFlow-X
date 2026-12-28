# Généralisation du socle : devises, montants, langues (GEN.01–13)

Branche `dev/generalisation-devises` (base `4553365`). Version de soutenance, instances 18084 et 18091 : non modifiées.
Origine : audit du 28/12 face à l'exigence de généralisation.

**Aucune qualification indépendante n'a eu lieu.** Tout ce qui suit est mesuré sur des cas écrits par l'auteur des
règles : cela prouve la non-régression et le fonctionnement sur ces cas, pas le comportement sur des documents inconnus.

## 1. Périmètre supporté

| Sujet | Pris en charge | Non pris en charge |
|---|---|---|
| Devises | codes ISO 4217 ayant une précision définie (liste SIX publiée le 2026-09-17), 0 à 4 décimales | cryptomonnaies, métaux, codes retirés ; aucune conversion |
| Reconnaissance | devises établies (EUR, MAD, USD, GBP, CHF, CAD, AUD, NZD, JPY, CNY, XOF, XAF, TND, DZD, ZAR, NAD, ZMW, BWP) partout ; autres codes collés à un montant à décimales ou milliers, ou après « devise » ; MNT, KGS, SVC, CRC, GIP seulement après « devise » | montant entier sans séparateur dans une devise peu courante : devise non lue |
| Symboles partagés | `$`, `¥`, `kr`, `CFA`, `ريال`, `دينار` levés par une autre mention de la devise (`$` : aussi par une adresse américaine) | sinon devise non affirmée |
| Position | marque avant ou après le montant | |
| Nombres | virgule ou point décimal ; milliers par espace (dont insécables), point, virgule, apostrophe ; groupement indien ; chiffres arabo-indiens et persans dans le **texte** | « 1,234 » sans preuve de convention : non interprété |
| Langues, champs d'en-tête | français, anglais, allemand, espagnol (à qualifier) | arabe : HORS PÉRIMÈTRE (décision du 28/12) ; autres langues |
| Langues, tableaux de lignes | français, anglais, allemand, espagnol (PDF natifs fictifs) | arabe : HORS PÉRIMÈTRE |
| Précision stockée | montants 4 décimales ; prix unitaires et quantités 6 | au-delà : refus, jamais d'arrondi |
| Ventilation de TVA | devises à 2 ou 3 décimales | devises sans décimales : non contrôlée |

Règle transversale : une valeur qui ne peut pas être établie reste vide ; le moteur P7 en donne le motif (symbole
ambigu, nombre ambigu, trop de décimales, plusieurs devises).

## 2. Tolérances (GEN.06)

Fichier `backend/app/core/business_rules.json`, remplaçable par `BUSINESS_RULES_FILE`, version reportée dans les
contrôles. Écart absolu en plus petites unités de la devise (ou montant fixe par devise), écart relatif optionnel.

| Contrôle | Défaut | En EUR (inchangé) | En TND | En JPY |
|---|---|---|---|---|
| montant de ligne | 1 | 0,01 | 0,001 | 1 |
| TVA au taux imprimé | 5 | 0,05 | 0,005 | 5 |
| prix unitaire | 0,5 | 0,005 | 0,0005 | 0,5 |
| montant au rapprochement | 1 | 0,01 | 0,001 | 1 |
| écart expliqué par d'autres taxes | 1 | 0,01 | 0,001 | 1 |

HT + TVA = TTC reste une égalité exacte. Les valeurs pour TND et JPY découlent de la règle : **elles n'ont pas été
validées par un comptable** et sont à ajuster si besoin.

## 3. État des tâches

| Tâche | Contenu | État |
|---|---|---|
| GEN.01 | référentiel unique `core/money.py` + `iso4217.json` | réalisé, testé |
| GEN.02 | migration `b8f4c2d9e1a7`, type `ExactNumeric`, précision par devise | réalisé ; migration vérifiée sur PostgreSQL 16 jetable |
| GEN.03 | marque avant ou après | réalisé, testé |
| GEN.04 | formats numériques et ambiguïtés | réalisé, testé |
| GEN.05 | moteurs, API, correction, export, tableau de bord, frontend | réalisé, tests backend et frontend ; **parcours navigateur non rejoués** |
| GEN.06 | tolérances configurables versionnées | réalisé, testé |
| GEN.07 | libellés FR, EN, AR, DE, ES | réalisé pour l'en-tête ; tableaux DE/ES/AR **non faits** |
| GEN.08 | chiffres arabo-indiens | texte : réalisé et conservé ; lecture OCR : **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) |
| GEN.09 | fournisseur, client | **traité par la branche `dev/cloture-documents-capture`**, non vérifié ici |
| GEN.10 | latence OCR | **traité par la même branche**, non vérifié ici |
| GEN.11 | inconnus et non supportés | réalisé sur le moteur P7 ; le moteur historique s'abstient sans motif détaillé |
| GEN.12 | matrice de développement et mesure sur scans simulés | réalisé ; **qualification indépendante : NO-GO (non faite)** |
| GEN.13 | non-régression des modules consommateurs | suite backend et frontend réussie ; **parcours navigateur (Playwright) non rejoués** |

## 4. Mesures

### Tests automatisés

| Suite | Avant (code intact) | Après |
|---|---|---|
| backend, SQLite et PostgreSQL | 1231 réussis, 20 ignorés (PostgreSQL non activé) | 1979 réussis, 4 ignorés, 0 échec |
| frontend (vitest) | non relevé | 48 réussis ; types, lint et compilation sans erreur |
| migration `b8f4c2d9e1a7` | — | données conservées, retour arrière refusé si perte, retour puis remontée réussis |

La matrice (`tests/test_generalisation.py`) croise 4 langues, 10 devises, 2 positions, 4 formats et les 2 moteurs, plus
les marques usuelles, l'arabe, les ambiguïtés, les mots pièges et les tolérances.

Attentes anciennes modifiées parce que le comportement change volontairement (7 côté backend, 2 côté frontend) : USD
accepté là où il était refusé, « dirhams UAE » reconnu comme AED, prix unitaire à 4 décimales désormais stocké, colonne
`vat_amount` élargie, facture factice d'un test complétée d'une devise, 45.601 accepté pour le dinar tunisien.

### Scans et photographies simulés (Tesseract seul, 24 factures tirées au hasard, 8 champs)

`scripts/v3_gen/mesure_scans_dev.py`, graine fixée.

| Images | Code | Exacts | Faux | Abstentions |
|---|---|---|---|---|
| scan net | `4553365` | 88 | 3 | 101 |
| scan net | ce lot | 171 | 0 | 21 |
| photo simulée | `4553365` | 0 | 1 | 191 |
| photo simulée | ce lot | 0 | 0 | 192 |

- Les 21 abstentions sur scans sont des montants en TND et JPY.
- **Photos : échec total, avant comme après.** Une inclinaison, un éclairage inégal et un bruit modérés suffisent : après
  prétraitement, Tesseract ne rend qu'une ligne illisible (confiance 0,24), alors que la lecture brute retrouve
  l'en-tête. La chaîne réelle avec repli EasyOCR n'a pas été mesurée ici.
- Médiane 3 s par image, maximum 5 s (Tesseract seul).

## 5. Qualification indépendante : protocole proposé, non exécuté

1. Documents réunis par une personne qui n'a pas écrit les règles, jamais utilisés en développement, hors corpus scellé.
2. Couverture visée : langues et devises du §1, plusieurs mises en page, taxes et remises, PDF, scans et photographies.
3. Vérité saisie avant toute exécution ; seuils d'acceptation fixés avant (notamment le taux de valeurs fausses).
4. Une seule exécution, moteur figé ; mesure par champ : exact, faux, abstention, latence.
5. Aucun réglage sur ces documents ; un document utilisé pour corriger passe en non-régression.

## 6. Réserves et NO-GO antérieurs

| Élément | État après ce lot |
|---|---|
| Audit : devises limitées, deux décimales, tolérances en dur | traités |
| Audit : « total TTC perdu » avec l'USD avant le montant | **constat erroné** (erreur de la sonde, l'ancien moteur le lisait) |
| CAP.OCR.07, CAM.FIX.11 (chiffres arabo-indiens) | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) |
| CAP.OCR.11, 12 (fournisseur, client) ; OCR-01 | branche de clôture |
| CAP.OCR.20, CAM.FIX.19 (latence) | branche de clôture |
| CAP.OCR.26, CAM.18, DOC.38 (documents physiques nouveaux) | NO-GO inchangé : documents à fournir |
| P7.B (27 exigences avec réserves), CAM.* matériel | inchangés, hors de ce lot |
| Jeu d'évaluation P7 consommé | inchangé : aucun jeu indépendant disponible |

## 7. Intégration

- Fusion avec `dev/cloture-documents-capture` : essai à blanc le 28/12, deux conflits d'une ligne d'import chacun
  (`schemas/invoice_correction.py`, `services/document_analysis_service.py`) ; garder les deux lignes. À refaire avant
  fusion, l'autre branche évoluant encore.
- Aucune branche Smart Matching n'existe dans Git : `matching_service.py` n'a reçu que la tolérance configurable.
- Déploiement : sauvegarder la base, puis `alembic upgrade head`. Le retour arrière est refusé si une valeur enregistrée
  serait arrondie.
- Contrats : montants en chaînes, inchangés pour les devises à deux décimales ; une devise à 3 décimales en a 3, une
  devise sans décimales n'en a pas. Tableau de bord : entiers en plus petites unités de chaque devise.
