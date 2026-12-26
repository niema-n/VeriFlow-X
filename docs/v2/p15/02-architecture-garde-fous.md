# VeriFlow X 2.0 — P1.5 — Livrables 2 et 3 : service de garde-fous et tests

## 1. Architecture

```
extract_hybrid_document ──► extract_invoice_fields ──► verify_extraction_fields ──► route / persistance
   (inchangé : PyMuPDF,        (inchangé : règles V1)     (nouveau, pur : P1.5)
    EasyOCR)
```

- **Nouveau module** `backend/app/services/field_verification_service.py`. C'est une fonction pure : pas de base, pas de réseau, pas de fichier, et l'entrée n'est jamais modifiée (copie profonde).
  - `verify_invoice_fields(fields, text, *, ocr_used)` reçoit les champs V1 et le texte source.
  - `verify_extraction_fields(fields, extraction)` est l'adaptateur des routes. Il déduit `ocr_used` de `extraction["ocr_pages"]`. Une provenance inconnue est traitée comme de l'OCR.
- **Indépendance.** L'extracteur, l'OCR, A1, B1, B2/C1 (`matching_service`, `matching_source_service`) et le frontend ne sont pas modifiés. Le service n'importe de l'extracteur que l'expression régulière `DATE_LABEL`, en lecture, pour retrouver le jeton brut de la date.
- **Intégration** dans `backend/app/api/routes/documents.py` : 6 lignes, fins de ligne CRLF d'origine préservées.
  - `GET /documents/{id}/fields` : réponse enrichie.
  - `POST /documents/{id}/analyze-and-save` : une valeur retenue est enregistrée à NULL dans `invoices`, et sa valeur brute reste tracée dans `extraction_results.extracted_fields["verification"]`.

## 2. Contrat de sortie

Les clés existantes ne changent ni de nom ni de type. Seules leurs valeurs peuvent passer à `None` quand un champ est retenu. Une clé **additive** apparaît :

```json
"verification": {
  "version": "P1.5-1",
  "text_source": "ocr | native | unknown",
  "withheld": ["total_ttc"],
  "fields": {
    "total_ttc": {"status": "withheld", "extracted": "515104.64",
                  "reasons": ["ocr_amount_not_corroborated"]},
    "invoice_date": {"status": "accepted", "extracted": "2026-11-15", "reasons": [], "evidence": {}},
    "currency": {"status": "accepted", "extracted": "EUR", "reasons": [], "evidence": {"found": ["EUR"]}}
  }
}
```

La clé `extracted` conserve toujours la valeur brute. Signification de `status` :

| Statut | Champs concernés | Sens |
|---|---|---|
| `verified` | Montants | Corroboré par HT + TVA = TTC, en `Decimal`, au centime. |
| `unverified` | Montants | Valeur conservée, non corroborée (texte natif). Elle n'est **pas** financièrement vérifiée. |
| `accepted` | Date, devise | Aucune contre-indication trouvée. Valeur conservée. |
| `withheld` | Tous | Valeur non affirmée : le champ public vaut `None`, la valeur brute est dans `extracted`. |
| `absent` | Tous | V1 n'avait rien extrait. |

**Ce qui est garanti.**

- Une valeur n'est **jamais corrigée** : elle est conservée ou retenue.
- `requires_review` ne peut que rester True ou passer à True.
- Aucune clé `validation_status`, `financial_approval` ou d'approbation n'est produite ni modifiée.
- Chaque champ retenu ajoute l'avertissement « Champ ambigu ou invalide : `<champ>`. ». C'est le format que `unresolved_extraction_warnings` sait déjà lever après une correction humaine de ce champ. Un nouveau format d'avertissement aurait bloqué l'approbation à vie.

## 3. Règles implémentées

| Code | Condition | Effet |
|---|---|---|
| `ambiguous_day_month` | Jour et mois ≤ 12 et différents. Aucun marqueur français (facture, TVA, TTC, fournisseur, net à payer, date d'émission). Aucune autre date du document ne prouve JJ/MM. | Date retenue |
| `date_order_contradicted` | Une date du document n'est lisible qu'en MM/JJ (second nombre > 12). | Date retenue |
| `ocr_multiple_dates` | Texte OCR (ou de provenance inconnue) contenant plus d'une date distincte. | Date retenue |
| `other_currency_present` | Une devise différente de celle extraite figure dans le texte : codes ISO en majuscules (EUR, MAD/DH/DHS, USD, GBP, ZAR, NAD, ZMW, BWP, CHF, CAD, AUD, NZD, JPY, CNY, XOF, XAF, TND, DZD) ou symboles € £ $ ¥. | Devise retenue, `amounts_consistent` → None |
| `unsupported_currency_present` | Pas de devise V1, mais une devise non prise en charge est présente. | Signalement seul |
| `ocr_amount_not_corroborated` / `ocr_amount_amounts_inconsistent` | Texte OCR, montant non corroboré par HT + TVA = TTC. | Montant retenu, `amounts_consistent` → None |
| `not_corroborated` / `amounts_inconsistent` | Texte natif, montant non corroboré. | Conservé, statut `unverified` |

## 4. Tests (`tests/test_field_verification.py`, 29 cas)

| Thème | Cas couverts |
|---|---|
| Cas nominaux historiques | Facture FR native et OCR : valeurs, `requires_review` = False et avertissements inchangés ; entrée non modifiée ; aucune clé d'approbation. |
| Dates | US du benchmark retenue avec valeur brute ; libellé FR, marqueur FR, preuve JJ/MM, jour > 12, jour = mois et ISO acceptés ; ordre MM/JJ contradictoire ; OCR à plusieurs dates (cas 8) retenu en OCR et conservé en natif. |
| Devises | 3 extraits réels du benchmark (ZAR, NAD, photo `$`) ; alias € / EUR et DH / MAD acceptés ; mots en minuscules ignorés ; devise non prise en charge signalée sans être affirmée. |
| Montants | TTC OCR isolé « 515,104.64 » retenu ; triplet OCR faussé par le symbole lu comme chiffre retenu en entier ; TTC natif isolé conservé en `unverified` ; incohérence native conservée avec l'avertissement existant ; provenance inconnue traitée comme de l'OCR ; revue jamais abaissée ; format d'avertissement corrigeable. |
| Parcours API (SQLite) | `/fields` sur image ; `analyze-and-save` sur PDF : NULL en base, valeur brute tracée dans `extraction_results`, `validation_status` = `pending`. |

## 5. Non-régression

```
python -B -m pytest -q -p no:cacheprovider
647 passed in 140.58s (0:02:20)   exit=0     (618 existants + 29 nouveaux)
```

Sortie brute : `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\p15\resultats\pytest-complet-p15.txt`.
