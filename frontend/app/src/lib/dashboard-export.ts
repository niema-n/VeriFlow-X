import { minorUnits } from "@/lib/currencies";
import { ANOMALY_KINDS, EVENTS, MATCHING_STATUS, SEVERITIES } from "@/lib/dashboard";
import { documentTypeLabel, fieldLabel, textSourceLabel, validationLabel } from "@/lib/labels";
import type { Processing, Summary } from "@/lib/schemas";

type Value = string | number | null | undefined;
export type Row = [section: string, indicator: string, value: Value, unit: string];

/** Nombres lisibles par Excel en français : virgule décimale, aucun séparateur de milliers. */
const number = (value: number | null | undefined) => (value === null || value === undefined ? "" : String(value).replace(".", ","));
/** « units » : plus petites unités de la devise (contrat du tableau de bord). */
const amount = (units: number, currency: string) => (units / 10 ** minorUnits(currency)).toFixed(minorUnits(currency)).replace(".", ",");
const ratio = (value: number | null) => (value === null ? "" : (value * 100).toFixed(2).replace(".", ","));

/** Tout ce que le tableau de bord affiche, une ligne par valeur, avec les filtres appliqués en tête. */
export function dashboardRows(data: Summary, p: Processing | undefined, filters: [string, string][]): Row[] {
  const rows: Row[] = [];
  const add = (section: string, indicator: string, value: Value, unit = "") =>
    rows.push([section, indicator, typeof value === "number" ? number(value) : value ?? "", unit]);
  for (const [name, value] of filters) add("Filtres", name, value);

  add("Indicateurs", "Documents", data.documents);
  add("Indicateurs", "Factures structurées", data.invoices);
  add("Indicateurs", "Factures à corriger", data.needs_correction);
  add("Indicateurs", "Factures à approuver", data.awaiting_approval);
  for (const [status, value] of [["approved", data.approved], ["pending", data.pending], ["rejected", data.rejected]] as const)
    add("Statuts de validation", validationLabel(status), value, "factures");
  for (const item of data.by_type) add("Types de documents", documentTypeLabel(item.name), item.value, "documents");

  add("Anomalies", "Total actives", data.anomalies.total);
  add("Anomalies", "Doublons probables", data.anomalies.duplicates);
  add("Anomalies", "Financières", data.anomalies.financial);
  for (const item of data.anomalies.by_kind) add("Anomalies par type", ANOMALY_KINDS[item.name] ?? item.name, item.value);
  for (const item of data.anomalies.by_severity) add("Anomalies par gravité", SEVERITIES[item.name] ?? item.name, item.value);
  for (const item of data.anomalies.top_suppliers) add("Fournisseurs les plus signalés", item.name, item.value, "anomalies");

  for (const [label, totals] of [["Facturé", data.amounts.billed], ["Approuvé", data.amounts.approved], ["En attente", data.amounts.pending]] as const)
    for (const [currency, cents] of Object.entries(totals)) add("Montants TTC", `${label} ${currency}`, amount(cents, currency), currency);
  add("Montants TTC", "Factures sans total ou sans devise", data.without_amount, "factures");

  for (const item of data.text_sources) add("Source du texte", textSourceLabel(item.name), item.value, "factures");
  for (const item of data.ocr_engines) add("Moteurs OCR", item.name, item.value, "factures");

  add("Smart Matching", "Factures avec un rapprochement enregistré", data.matching.invoices);
  for (const item of data.matching.by_status) add("Smart Matching par résultat", MATCHING_STATUS[item.name] ?? item.name, item.value, "factures");
  add("Smart Matching", "Lignes comparées", data.matching.lines.total);
  add("Smart Matching", "Lignes conformes", data.matching.lines.matched);
  add("Smart Matching", "Lignes avec écart", data.matching.lines.discrepancy);
  add("Smart Matching", "Lignes à revoir", data.matching.lines.to_review);

  for (const point of data.timeline.points) {
    if (!point.documents && !Object.keys(point.amounts).length) continue;  // périodes vides : non listées
    add(data.timeline.monthly ? "Par mois" : "Par jour", `${point.bucket} documents`, point.documents, "documents");
    for (const [currency, cents] of Object.entries(point.amounts))
      add(data.timeline.monthly ? "Par mois" : "Par jour", `${point.bucket} montant ${currency}`, amount(cents, currency), currency);
  }

  const before = data.previous;
  if (before) {
    add("Période précédente", "Du", before.date_from);
    add("Période précédente", "Au", before.date_to);
    add("Période précédente", "Documents", before.documents);
    add("Période précédente", "Factures", before.invoices);
    add("Période précédente", "Anomalies", before.anomalies);
    for (const [label, totals] of [["Facturé", before.billed], ["Approuvé", before.approved_amount], ["En attente", before.pending_amount]] as const)
      for (const [currency, cents] of Object.entries(totals)) add("Période précédente", `${label} ${currency}`, amount(cents, currency), currency);
  }

  if (!p) return rows;
  add("Traitements", "Taux de réussite", ratio(p.success_rate), "%");
  if (p.jobs) {
    add("Traitements", "Travaux réussis", p.jobs.succeeded);
    add("Traitements", "Travaux en échec", p.jobs.failed);
    add("Traitements", "Travaux en attente", p.jobs.pending);
    add("Traitements", "Travaux en cours", p.jobs.running);
    add("Traitements", "Fichiers refusés à la réception", p.rejected_at_intake);
  }
  add("Durées d'analyse", "Analyses mesurées", p.durations.count);
  add("Durées d'analyse", "Moyenne", p.durations.mean_ms, "ms");
  add("Durées d'analyse", "Médiane", p.durations.median_ms, "ms");
  add("Durées d'analyse", "P95", p.durations.p95_ms, "ms");
  for (const item of p.engines) {
    add("Moteur OCR mesuré", `${item.engine} documents`, item.documents);
    add("Moteur OCR mesuré", `${item.engine} durée médiane`, item.median_ms, "ms");
    add("Moteur OCR mesuré", `${item.engine} score moyen`, item.mean_score);
    add("Moteur OCR, documents communs", `${item.engine} documents`, item.comparable.documents);
    add("Moteur OCR, documents communs", `${item.engine} durée médiane`, item.comparable.median_ms, "ms");
    add("Moteur OCR, documents communs", `${item.engine} score moyen`, item.comparable.mean_score);
  }
  add("Complétude", "Factures analysées", p.completeness.invoices);
  add("Complétude", "Complètes", p.completeness.complete);
  add("Complétude", "Partielles", p.completeness.partial);
  add("Complétude", "Vides", p.completeness.empty);
  add("Complétude", "Champs remplis en moyenne", ratio(p.completeness.mean_ratio), "%");
  add("Confiance OCR", "Pages notées", p.confidence.pages);
  add("Confiance OCR", "Score natif moyen (non calibré)", p.confidence.mean_score);
  add("Smart Matching", "Factures avec lignes validées", p.lines_validated);
  for (const batch of p.batches)
    add("Derniers lots", `${batch.created_at} ${batch.label || "Lot"}`, `${batch.succeeded}/${batch.total}`, "réussis/total");
  for (const event of p.events)
    add("Activité récente", event.at, `${EVENTS[event.kind] ?? "Événement"}${event.kind === "correction" && event.detail ? ` : ${fieldLabel(event.detail)}` : ""} (document ${event.document_id})`);
  return rows;
}
