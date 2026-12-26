/** Calculs du tableau de bord : fonctions pures sur les réponses réelles de l'API. Aucune valeur estimée.
    Période : date d'IMPORT du document, dans le fuseau du navigateur. Les devises ne sont jamais additionnées. */
import { deriveAnomalies, tally, type Anomaly } from "./analytics";
import { parseCents, sumByCurrency } from "./money";
import type { DocumentRecord, ExportedInvoiceRecord } from "./schemas";

export const PERIODS = { all: "Tout", today: "Aujourd'hui", "7": "7 jours", "30": "30 jours", "90": "90 jours", custom: "Personnalisée" } as const;
export type Period = keyof typeof PERIODS;
export interface Filters { period: Period; from: string; to: string; supplier: string; type: string; currency: string; status: string }
export interface Range { from: string | null; to: string | null }

export const localDay = (value: string | Date) => {
  const d = typeof value === "string" ? new Date(value) : value;
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const addDays = (day: string, n: number) => {
  const [y, m, d] = day.split("-").map(Number);
  return localDay(new Date(y!, m! - 1, d! + n));
};
const daysBetween = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000) + 1;

export function periodRange(f: Pick<Filters, "period" | "from" | "to">, now = new Date()): Range {
  const today = localDay(now);
  if (f.period === "all") return { from: null, to: null };
  if (f.period === "custom") return { from: f.from || null, to: f.to || null };
  const length = f.period === "today" ? 1 : Number(f.period);
  return { from: addDays(today, 1 - length), to: today };
}
/** Période précédente de même durée ; nulle si la période courante n'est pas bornée. */
export function previousRange(range: Range): Range | null {
  if (!range.from || !range.to || range.from > range.to) return null;
  const length = daysBetween(range.from, range.to);
  return { from: addDays(range.from, -length), to: addDays(range.from, -1) };
}
const inRange = (iso: string, range: Range) => {
  const day = localDay(iso);
  return (!range.from || day >= range.from) && (!range.to || day <= range.to);
};

export function applyFilters(documents: DocumentRecord[], invoices: ExportedInvoiceRecord[], f: Filters, range: Range) {
  const byDocument = new Map(invoices.map((i) => [i.document_id, i]));
  const docs = documents.filter((d) => {
    const invoice = byDocument.get(d.id);
    return inRange(d.created_at, range) && (!f.supplier || d.supplier === f.supplier) && (!f.type || d.document_type === f.type)
      && (!f.currency || invoice?.fields.currency === f.currency) && (!f.status || invoice?.validation.status === f.status);
  });
  const ids = new Set(docs.map((d) => d.id));
  return { documents: docs, invoices: invoices.filter((i) => ids.has(i.document_id)) };
}

export const ANOMALY_KINDS: Record<Anomaly["kind"], string> = { field: "Champ manquant ou ambigu", financial: "Financière", duplicate: "Doublon probable", unanalysed: "Non analysé", review: "Revue" };
export const SEVERITIES: Record<Anomaly["severity"], string> = { high: "Élevée", medium: "Moyenne", low: "Faible" };

export function summarise(documents: DocumentRecord[], invoices: ExportedInvoiceRecord[]) {
  const status = (s: string) => invoices.filter((i) => i.validation.status === s);
  const pending = status("pending");
  const anomalies = deriveAnomalies(invoices, documents);
  const supplierOf = new Map(documents.map((d) => [d.id, d.supplier]));
  const money = (list: ExportedInvoiceRecord[]) => sumByCurrency(list.map((i) => ({ amount: i.fields.total_ttc, currency: i.fields.currency })));
  return {
    documents: documents.length,
    byType: tally(documents, (d) => d.document_type),
    invoices: invoices.length,
    approved: status("approved").length,
    rejected: status("rejected").length,
    pending: pending.length,
    needsCorrection: pending.filter((i) => i.validation.requires_review).length,
    awaitingApproval: pending.filter((i) => !i.validation.requires_review).length,
    anomalies,
    highAnomalies: anomalies.filter((a) => a.severity === "high").length,
    byKind: tally(anomalies, (a) => a.kind),
    bySeverity: tally(anomalies, (a) => a.severity),
    duplicates: anomalies.filter((a) => a.kind === "duplicate").length,
    financial: anomalies.filter((a) => a.kind === "financial").length,
    topSuppliers: tally(anomalies, (a) => supplierOf.get(a.documentId) ?? "Inconnu").slice(0, 5),
    billed: money(invoices),
    approvedAmount: money(status("approved")),
    pendingAmount: money(pending),
    withoutAmount: invoices.filter((i) => parseCents(i.fields.total_ttc) === null || !i.fields.currency).length,
    textSources: tally(invoices, (i) => i.provenance.text_source),
    ocrEngines: tally(invoices.filter((i) => i.provenance.text_source !== "native"), (i) => (i.provenance.ocr_engines?.length ? i.provenance.ocr_engines.join(" + ") : "non enregistré")),
  };
}

/** Série continue : par jour jusqu'à 62 jours, par mois au-delà. */
export function timeline(documents: DocumentRecord[], range: Range, now = new Date()) {
  const days = documents.map((d) => localDay(d.created_at)).sort();
  const to = range.to ?? localDay(now);
  const from = range.from ?? days[0] ?? addDays(to, -13);
  const monthly = daysBetween(from, to) > 62;
  const key = (day: string) => (monthly ? day.slice(0, 7) : day);
  const counts = new Map<string, number>();
  for (let day = from; day <= to; day = addDays(day, 1)) counts.set(key(day), 0);
  for (const day of days) if (counts.has(key(day))) counts.set(key(day), counts.get(key(day))! + 1);
  return { monthly, points: [...counts].map(([bucket, n]) => ({ bucket, documents: n })) };
}

export function amountSeries(documents: DocumentRecord[], invoices: ExportedInvoiceRecord[], currency: string, monthly: boolean) {
  const imported = new Map(documents.map((d) => [d.id, localDay(d.created_at)]));
  const totals = new Map<string, bigint>();
  for (const invoice of invoices) {
    const cents = parseCents(invoice.fields.total_ttc);
    const day = imported.get(invoice.document_id);
    if (cents === null || !day || invoice.fields.currency !== currency) continue;
    const bucket = monthly ? day.slice(0, 7) : day;
    totals.set(bucket, (totals.get(bucket) ?? 0n) + cents);
  }
  return [...totals].sort(([a], [b]) => a.localeCompare(b)).map(([bucket, cents]) => ({ bucket, cents: cents.toString(), amount: Number(cents) / 100 }));
}
