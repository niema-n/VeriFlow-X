/** Vocabulaire métier : seul endroit où un code de l'API devient un libellé français. Un code inconnu est affiché tel quel, jamais masqué. */
const pick = (table: Record<string, string>, key: string | null | undefined, fallback = "—") => (key ? (table[key] ?? key) : fallback);

export const documentTypeLabel = (v: string) => pick({ invoice: "Facture", purchase_order: "Bon de commande", delivery_note: "Bon de livraison" }, v);
export const validationLabel = (v: string) => pick({ pending: "En attente de revue", approved: "Approuvée", rejected: "Rejetée" }, v);
export const jobStatusLabel = (v: string) => pick({ queued: "En file", running: "En cours", retry_scheduled: "Nouvelle tentative planifiée", failed: "En échec", succeeded: "Terminé" }, v);
export const providerLabel = (v: string) => pick({ google_drive: "Google Drive", graph_drive: "OneDrive", graph_mail: "Outlook", huggingface: "Hugging Face", folder_watch: "Dossier surveillé" }, v);
export const triggerLabel = (v: string) => pick({ manual: "Manuelle", scheduled: "Planifiée" }, v);
export const textSourceLabel = (v: string | null | undefined) => pick({ native: "Texte natif du PDF", native_text: "Texte natif du PDF", ocr: "OCR", mixed: "Natif + OCR", unknown: "Inconnue" }, v);
export const extractionMethodLabel = (v: string | null | undefined) => pick({ hybrid: "Extraction hybride", pymupdf: "PyMuPDF (texte natif)", native_text: "Texte natif", ocr: "OCR", tesseract: "Tesseract", easyocr: "EasyOCR" }, v);
export const verificationStatusLabel = (v: string) => pick({ accepted: "Accepté", absent: "Absent", unverified: "Non corroboré", verified: "Vérifié (cohérent)", withheld: "Retenu (non fiable)", ambiguous: "Ambigu", missing: "Non détecté", not_found: "Non détecté", conflict: "Conflit", rejected: "Refusé par les gardes" }, v);

export const FIELD_LABELS: Record<string, string> = {
  invoice_number: "N° de facture", invoice_date: "Date de facture", supplier: "Fournisseur", supplier_name: "Fournisseur", customer: "Client", customer_name: "Client",
  subtotal_ht: "Total HT", vat_amount: "TVA", total_ttc: "Total TTC", currency: "Devise",
};
export const fieldLabel = (v: string) => pick(FIELD_LABELS, v);

export const CONNECTION_LABELS: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral"; help: string }> = {
  connected: { label: "Connecté", tone: "success", help: "Jeton présent et non révoqué." },
  disconnected: { label: "Non connecté", tone: "neutral", help: "Autorisez l'accès pour synchroniser." },
  reauthorization_required: { label: "Réautorisation requise", tone: "danger", help: "Le fournisseur a refusé le renouvellement : reconnectez le compte." },
  oauth_client_not_configured: { label: "Non configuré", tone: "warning", help: "Aucun identifiant OAuth n'est installé pour ce fournisseur." },
  oauth_client_invalid: { label: "Configuration invalide", tone: "danger", help: "Le fichier d'identifiants OAuth est illisible ou invalide." },
  secrets_dir_not_configured: { label: "Dossier de secrets absent", tone: "warning", help: "CONNECTOR_SECRETS_DIR n'est pas défini sur l'API." },
  token_unreadable: { label: "Jeton illisible", tone: "danger", help: "Le fichier de jeton est corrompu : déconnectez puis reconnectez." },
};

export const ERROR_CODE_LABELS: Record<string, string> = {
  provider_permission: "Permission refusée par le fournisseur",
  oauth_reauthorization_required: "Réautorisation requise",
  oauth_expired: "Jeton expiré ou refusé",
  oauth_token_unavailable: "Jeton indisponible",
  provider_rate_limit: "Limite de débit du fournisseur (429)",
  provider_unavailable: "Fournisseur indisponible (5xx)",
  provider_network_error: "Erreur réseau vers le fournisseur",
  provider_timeout: "Délai dépassé",
  provider_cursor_expired: "Curseur expiré (410) : nouvelle ligne de base nécessaire",
  provider_http_error: "Erreur HTTP du fournisseur",
  provider_size_limit: "Fichier trop volumineux",
  provider_source_removed: "Source supprimée chez le fournisseur",
  run_abandoned: "Exécution interrompue (reprise automatique)",
  local_storage_unavailable: "Stockage local indisponible",
};
export const errorCodeLabel = (v: string | null | undefined) => (v ? (ERROR_CODE_LABELS[v] ?? v) : "—");

/** Consigne immédiate pour chaque défaut relevé sur le flux en direct. */
export const CAPTURE_ADVICE: Record<string, string> = {
  no_document_detected: "Placez la feuille entière dans le champ, sur un fond contrasté.",
  low_sharpness: "Image floue : immobilisez la caméra ou rapprochez-vous doucement.",
  too_dark: "Trop sombre : ajoutez de la lumière.", too_bright: "Surexposé : réduisez l'éclairage ou évitez le reflet.",
  shadows: "Ombre sur le document : changez l'angle ou la source de lumière.",
  document_cut: "Document coupé : reculez pour voir les quatre coins.", too_far: "Document trop petit : rapprochez-vous.",
  tilted: "Redressez la feuille ou la caméra.", below_automatic_minimum: "Résolution trop faible : rapprochez-vous ou augmentez la résolution.",
  low_resolution: "Résolution juste : rapprochez-vous si possible.",
};
export const CAPTURE_WARNINGS: Record<string, string> = {
  no_document_detected: "Aucun document détecté automatiquement : placez les quatre coins à la main.",
  low_sharpness: "Image floue (netteté sous le seuil) : l'OCR risque d'être erroné.",
  too_dark: "Image trop sombre : éclairez davantage.",
  too_bright: "Image surexposée : réduisez l'éclairage direct.",
  below_automatic_minimum: "Résolution sous 90 DPI : la capture automatique est refusée, la capture manuelle reste possible mais l'OCR sera très limité.",
  low_resolution: "Résolution entre 90 et 120 DPI : un agrandissement ×1,5 est appliqué avant l'OCR.",
};
export const CAPTURE_REJECTIONS: Record<string, string> = {
  quality: "Qualité insuffisante (flou, lumière, ombre ou document coupé)", duplicate: "Doublon d'une capture déjà retenue", no_document: "Aucun document détecté", resolution: "Résolution insuffisante (< 90 DPI)",
};

/** Les messages de l'API gardent les codes de champ (journaux, audit, approbation) ; seul l'affichage les traduit. */
export const anomalyLabel = (message: string) =>
  message.replace(/\b(invoice_number|invoice_date|supplier|customer|subtotal_ht|vat_amount|total_ttc|currency)\b/g, (code) => FIELD_LABELS[code] ?? code);

export const MATCHING_CODES: Record<string, string> = {
  currency_mismatch: "Devises différentes", delivered_not_ordered: "Livré sans commande", invoiced_not_ordered: "Facturé sans commande",
  invoice_other_order: "Facture d'une autre commande", delivery_note_other_order: "Livraison d'une autre commande", delivery_note_not_readable: "Bon de livraison illisible",
  invoice_source_blocking: "Facture bloquante", invoice_source_review: "Facture à revoir", unit_discrepancy: "Unités incompatibles",
  invoiced_vs_delivered_discrepancy: "Facturé différent du livré", delivered_vs_ordered_discrepancy: "Livré différent du commandé",
  invoiced_vs_ordered_discrepancy: "Facturé différent du commandé",
  price_discrepancy: "Écart de prix", unit_price_discrepancy: "Écart de prix unitaire", delivery_discrepancy: "Écart de livraison",
  amount_discrepancy: "Écart de montant", additional_charge: "Frais ou remise hors commande", supplier_mismatch: "Fournisseur incohérent",
  duplicate_invoice: "Facture en double", duplicate_delivery_note: "Bon de livraison en double", duplicate_delivery_number: "Numéro de livraison réutilisé",
  delivery_note_not_selected: "Bon de livraison non sélectionné", document_cancelled: "Document annulé", missing_delivery_note: "Bon de livraison manquant", invoice_subtotal_gap: "Total HT différent des lignes",
  invoice_totals_inconsistent: "Totaux de la facture incohérents",
};
export const matchingCodeLabel = (v: string) => pick(MATCHING_CODES, v);
export const durationLabel = (ms: number | null | undefined) =>
  ms === null || ms === undefined ? "non mesurée" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
export const scoreLabel = (v: number | null | undefined) => (v === null || v === undefined ? "indisponible" : v.toFixed(2).replace(".", ","));
