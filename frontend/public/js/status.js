// Vocabulaire métier : unique endroit où les statuts de l'API deviennent des libellés.
// Règles : « matched » n'est jamais « approuvé » ; seule validation_status reflète une décision humaine ;
// toute valeur inconnue est affichée telle quelle (jamais réinterprétée).
import { badge } from "./ui.js";

export const DOCUMENT_TYPES = {
  invoice: "Facture",
  purchase_order: "Bon de commande",
  delivery_note: "Bon de livraison",
};
export const typeLabel = (type) => DOCUMENT_TYPES[type] || type || "Type inconnu";

function known(map, value, fallbackKind = "mute") {
  const entry = map[value];
  return entry ? badge(entry[0], entry[1], entry[2]) : badge(fallbackKind, value === null || value === undefined
    ? "Non renseigné" : `Valeur API : ${value}`);
}

// Extraction (A1 lignes de facture, B1 commandes / livraisons)
export const extractionBadge = (status) => known({
  complete: ["ok", "Extraction complète"],
  partial: ["warn", "Extraction partielle", "Certaines lignes ou contrôles manquent : revue nécessaire."],
  abstained: ["bad", "Extraction impossible", "Le moteur s'est abstenu plutôt que de deviner."],
}, status);

// Lignes enregistrées (A2)
export function savedLinesBadge(saved) {
  if (saved === undefined) return badge("mute", "Non vérifié");
  if (saved === null) return badge("outline", "Aucune ligne enregistrée");
  return badge("info", `${saved.line_count} ligne(s) enregistrée(s)`, "Enregistrées après contrôle automatique : pas une approbation.");
}

// Analyse financière enregistrée (analyze-and-save)
export function savedFieldsBadge(saved) {
  if (saved === undefined) return badge("mute", "Non vérifié");
  if (saved === null) return badge("outline", "Non analysée");
  return badge("info", "Analyse enregistrée");
}

// Décision humaine : la seule « approbation financière » possible, jamais déduite d'un rapprochement.
export const validationBadge = (status) => known({
  pending: ["mute", "Décision financière : en attente", "Aucune approbation n'a été donnée."],
  approved: ["ok", "Approuvée par une décision humaine"],
  rejected: ["bad", "Rejetée par une décision humaine"],
}, status);

export const reviewBadge = (requiresReview) => (requiresReview === true
  ? badge("warn", "Révision humaine requise")
  : requiresReview === false ? badge("outline", "Pas de révision signalée") : badge("mute", "Révision : non renseignée"));

// Rapprochement : statut du dossier
export const DOSSIER = {
  consistent: ["ok", "Cohérent — aucun écart détecté",
               "Toutes les lignes correspondent et les liens sont vérifiés. Ce n'est pas une approbation financière."],
  discrepancies: ["bad", "Écarts démontrés", "Au moins un écart est prouvé par les documents."],
  review_required: ["warn", "Révision humaine requise",
                    "Certaines preuves manquent ou certains contrôles sont impossibles : aucune conclusion automatique."],
  blocked: ["bad", "Bloqué — confirmation impossible",
            "Une condition bloquante empêche toute confirmation (source instable, divergence, référence contradictoire…)."],
  not_matchable: ["warn", "Rapprochement impossible", "Les documents ne permettent pas de rapprocher les lignes."],
};
export const dossierBadge = (status) => known(DOSSIER, status);

// Rapprochement : statut d'une ligne de facture
export const lineBadge = (status) => known({
  matched: ["ok", "Correspondance confirmée", "Correspondance prouvée par les documents. Pas une approbation."],
  discrepancy: ["bad", "Écart démontré"],
  review: ["warn", "Révision requise", "Contrôle impossible ou preuve incomplète."],
  suggested: ["info", "Suggestion non confirmée", "Rapprochement possible mais non prouvé."],
  ambiguous: ["warn", "Ambiguë", "Plusieurs correspondances possibles."],
  unmatched: ["bad", "Sans correspondance"],
}, status);

// Contrôles élémentaires
export const checkBadge = (status) => known({
  ok: ["ok", "Conforme"],
  discrepancy: ["bad", "Écart"],
  mismatch: ["bad", "Incohérent"],
  partial: ["info", "Partiel", "Situation possible, pas une anomalie en soi."],
  review: ["warn", "À réviser"],
  not_checkable: ["mute", "Contrôle impossible"],
  not_applicable: ["mute", "Non applicable"],
}, status);

export const CHECK_NAMES = {
  unit: "Unité",
  currency: "Devise",
  invoiced_vs_delivered: "Facturé / livré",
  delivered_vs_ordered: "Livré / commandé",
  invoiced_vs_ordered: "Facturé / commandé",
  unit_price: "Prix unitaire net",
  amount: "Montant de ligne",
  backorder: "Reliquat déclaré",
  extraction: "Qualité d'extraction",
  document_link: "Lien entre documents",
  arithmetic: "Arithmétique",
  vat: "TVA",
  subtotal_ht_vs_lines: "Total HT / somme des lignes",
  total_ttc_vs_subtotal_plus_vat: "TTC / HT + TVA",
  vat_total_vs_lines: "TVA / lignes",
};
export function checkName(name) {
  if (CHECK_NAMES[name]) return CHECK_NAMES[name];
  const rate = /^vat_(\d+(?:[.,]\d+)?)%$/.exec(String(name));
  return rate ? `TVA à ${rate[1].replace(".", ",")} %` : name;
}

export const anomalyKind = (kind) => known({
  discrepancy: ["bad", "Écart démontré"],
  review: ["warn", "Révision requise"],
}, kind);

export const PROVENANCE = {
  persisted_a2: ["info", "Lignes enregistrées (A2)", "Lecture d'un instantané vérifié des lignes enregistrées."],
  a1_extraction_temporary: ["warn", "Extraction A1 temporaire",
                            "Lignes non enregistrées, extraites à la volée : provenance provisoire."],
};
export const provenanceBadge = (value) => known(PROVENANCE, value);

export const linkBadge = (link) => known({
  verified: ["ok", "Lien vérifié"],
  unverified: ["warn", "Lien non vérifié"],
  contradictory: ["bad", "Référence contradictoire"],
  ambiguous: ["warn", "Référence ambiguë"],
  excluded: ["bad", "Exclu (autre commande)"],
}, link);

export const consistencyBadge = (value) => known({
  identical: ["ok", "Identique à l'extraction actuelle"],
  divergent: ["bad", "Divergente de l'extraction actuelle"],
  unavailable: ["warn", "Extraction actuelle indisponible"],
  not_compared: ["mute", "Non comparée (pas de lignes enregistrées)"],
}, value);

export const confidenceBadge = (value) => known({
  high: ["outline", "Confiance haute"],
  medium: ["warn", "Confiance moyenne"],
  low: ["bad", "Confiance faible"],
}, value);

// Approbation financière : on affiche la valeur réelle renvoyée par l'API, sans jamais la déduire.
export function approvalText(value) {
  if (value === false) return "Non accordée (financial_approval = false)";
  if (value === true) return "Valeur inattendue : financial_approval = true";
  return "Non renseignée par l'API";
}
