# Recette métier — résultats mesurés

Généré par `scripts/p6_gen_recette_md.py` depuis `data/p6/recette-report.json` (exécution `5a6579`, pile Docker vierge, politique OCR : hybrid (PyMuPDF natif ; Tesseract PDF scannés ; EasyOCR images)).
**Bilan : 15 étapes réussies, 0 en échec.** Documents fictifs ; webcam simulée ; fournisseurs de synchronisation simulés (aucune connexion réelle).

| Étape | Parcours | Verdict | Durée (s) | Preuve mesurée |
|---|---|---|--:|---|
| R01 | Authentification, comptes par rôle et RBAC | ✅ PASS | 44.7 | `{"matrice_http": {"operateur/users": 403, "operateur/export": 403, "operateur/audit": 403, "validateur/import": 403, "auditeur/correction": 403, "admin/approbation": 403, "auditeur/export": 200, "admin/users": 200}}` |
| R02 | Import d'un PDF natif (PyMuPDF) → extraction structurée | ✅ PASS | 2.7 | `{"champs": {"invoice_number": "F2026P0001", "invoice_date": "2026-11-15", "supplier": "Synthetix Fournitures P2", "total_ttc": "45.60", "currency": "EUR"}, "source_texte": "native"}` |
| R03 | Import d'un PDF scanné (image seule) → OCR → extraction | ✅ PASS | 26.2 | `{"source_texte": "ocr", "moteurs_ocr": ["tesseract"], "champs": {"invoice_number": "F2026P0001", "total_ttc": "45.60", "currency": "EUR"}}` |
| R04 | Import d'images PNG et JPEG → OCR → extraction | ✅ PASS | 553.9 | `{"facture.png": {"moteurs_ocr": ["easyocr"], "total_ttc": "45.60"}, "facture.jpg": {"moteurs_ocr": ["easyocr"], "total_ttc": "45.60"}}` |
| R05 | Import multiple en un lot, rejeu idempotent sans doublon | ✅ PASS | 10.1 | `{"fichiers": 2, "lot": "21467501-c61d-49ff-b612-6f61612559ca", "factures_avant_rejeu": 36}` |
| R06 | Acquisition vidéo : sélection de captures, quatre coins, correction de perspective, OCR | ✅ PASS | 181.1 | `{"candidats": 2, "dpi_estime": 128.8, "faible_resolution": false, "facteur_agrandissement": 1.0, "ocr_champs_lus": ["currency", "invoice_date", "subtotal_ht", "total_ttc", "vat_amount"], "statut": "pending"}` |
| R07 | Webcam simulée : trame image → analyse (coins, qualité, avertissements) | ✅ PASS | 2.0 | `{"avertissements_nette": [], "avertissements_floue": ["low_sharpness"], "capture_automatique_nette": true, "capture_automatique_floue": false}` |
| R08 | Contrôles financiers : incohérences détectées, approbation impossible, abstention sans invention | ✅ PASS | 31.8 | `{"anomalies": ["Incohérence : HT + TVA différent du TTC."], "approbation": "Approbation impossible : revue requise, champs invalides/manquants ou montants incohérents", "page_vide_champs": {}}` |
| R09 | Smart Matching : facture / bon de commande / bon de livraison (cohérent et surfacturé) | ✅ PASS | 1.5 | `{"nominale": {"status": "consistent", "quantite": "partial", "prix": "ok", "anomalies": []}, "surfacturee": {"status": "discrepancies", "quantite": "discrepancy", "prix": "ok", "anomalies": ["invoiced_vs_delivered_discrepancy"]}}` |
| R10 | Correction humaine : motif obligatoire, conflit 409, historique avec auteur | ✅ PASS | 1.3 | `{"historique": {"field": "customer_name", "reason": "relu sur la pièce d'origine", "by": "recette.operateur5a6579"}, "motif_vide": 422, "conflit": 409}` |
| R11 | Approbation humaine authentifiée : séparation des responsabilités (4 yeux) | ✅ PASS | 1.4 | `{"approuvee_par": "recette.validateur5a6579", "auto_approbation": 422, "approuvee_par_second_validateur": "recette.validateurb5a6579", "redecision": 409}` |
| R12 | Exports JSON et CSV : statuts, provenance, anomalies ; neutralisation des formules | ✅ PASS | 2.2 | `{"factures": 39, "statuts": ["approved", "pending"], "colonnes_csv": 22, "fournisseurs_corriges_mentionnes": true}` |
| R13 | Connecteurs simulés : état réel, intervalle périodique, verrou global désactivé | ✅ PASS | 2.6 | `{"etat": "oauth_client_not_configured", "intervalle_5_min": 422, "intervalle_30_min": 200, "sync_sans_acces": 409, "planificateur": "disabled", "note": "synchronisation périodique, pagination, reprise, 401/429/5xx : tests simulés (tests/test_p3_*, test_connect…` |
| R14 | Audit, monitoring et gestion des erreurs | ✅ PASS | 2.2 | `{"actions_auditees": ["access.denied", "audit.read", "audit.verify", "auth.login", "auth.password_change", "batch.submit", "capture.rectify", "connector.create", "connector.schedule", "connector.sync", "document.upload", "export.csv", "export.json", "invoice.a…` |
| R15 | Réserve Pillow : un TIFF déguisé n'atteint jamais le décodeur (ImageMath inatteignable) | ✅ PASS | 0.7 | `{"piege.png": 400, "piege.jpg": 400, "piege.tiff": 400, "captures/analyze": 422}` |

Ce que la recette **ne** prouve **pas** : exactitude sur factures réelles, connexions OAuth réelles, webcam physique (voir `P6-checklist-validations-utilisateur.md`).
