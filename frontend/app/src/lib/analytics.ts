import { isUnconfirmed, supplierDiverges } from "./supplier";
import { sumByCurrency } from "./money";
import type { DocumentRecord, ExportedInvoiceRecord } from "./schemas";

/* Tous les indicateurs sont calculés à partir des réponses réelles de l'API ; aucune valeur n'est inventée ni estimée.
   Une donnée absente (ex. moteur OCR non enregistré) est comptée comme « non enregistré », jamais déduite. */

export interface Anomaly {
  id: string;
  kind: "field" | "financial" | "duplicate" | "unanalysed" | "review";
  severity: "high" | "medium" | "low";
  message: string;
  documentId: number;
  invoiceId: number | null;
  source: "api" | "calculé";
}

const FIELD_KEYS = ["invoice_number", "invoice_date", "supplier", "total_ttc", "currency"] as const;

export function deriveAnomalies(invoices: ExportedInvoiceRecord[], documents: DocumentRecord[]): Anomaly[] {
  const out: Anomaly[] = [];
  for (const inv of invoices) {
    const open = inv.open_anomalies ?? inv.anomalies;  // après correction humaine, seules les anomalies non levées
    const corrected = inv.validation.human_corrections.length > 0;
    open.forEach((message, i) => {
      const financial = /montant|total|tva|incoh/i.test(message);
      out.push({ id: `api-${inv.invoice_id}-${i}`, kind: financial ? "financial" : "field", severity: financial ? "high" : "medium", message, documentId: inv.document_id, invoiceId: inv.invoice_id, source: "api" });
    });
    if (!corrected && inv.provenance.amounts_consistent === false && ![...open, ...(inv.accepted_anomalies ?? []).map((a) => a.message)].some((m) => /montant|total|tva|incoh/i.test(m))) {
      out.push({ id: `fin-${inv.invoice_id}`, kind: "financial", severity: "high", message: "Montants incohérents : HT + TVA ≠ TTC.", documentId: inv.document_id, invoiceId: inv.invoice_id, source: "api" });
    }
    for (const key of FIELD_KEYS) {
      if (inv.fields[key] === null && !inv.provenance.withheld_fields.includes(key) && !open.some((m) => m.includes(key))) {
        out.push({ id: `miss-${inv.invoice_id}-${key}`, kind: "field", severity: "medium", message: `Champ « ${key} » absent.`, documentId: inv.document_id, invoiceId: inv.invoice_id, source: "calculé" });
      }
    }
  }
  const entered = new Map(documents.map((d) => [d.id, d.supplier]));
  for (const inv of invoices) {
    const typed = entered.get(inv.document_id);
    if (typed && !inv.validation.supplier_confirmed && supplierDiverges(typed, inv.fields.supplier)) {
      out.push({ id: `sup-${inv.invoice_id}`, kind: "field", severity: "medium", message: isUnconfirmed(typed) ? `Fournisseur à confirmer (lu : « ${inv.fields.supplier} »).` : `Fournisseur saisi « ${typed} » différent du fournisseur lu « ${inv.fields.supplier} ».`, documentId: inv.document_id, invoiceId: inv.invoice_id, source: "calculé" });
    }
  }
  const groups = new Map<string, ExportedInvoiceRecord[]>();
  for (const inv of invoices) {
    const { invoice_number: n, supplier, total_ttc: t } = inv.fields;
    if (!n || !supplier) continue;
    const key = `${supplier.trim().toLowerCase()}|${n.trim().toLowerCase()}|${t ?? ""}`;
    groups.set(key, [...(groups.get(key) ?? []), inv]);
  }
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    for (const inv of group) {
      const others = group.filter((g) => g.invoice_id !== inv.invoice_id).map((g) => `#${g.document_id}`).join(", ");
      out.push({ id: `dup-${inv.invoice_id}`, kind: "duplicate", severity: "high", message: `Doublon probable (même fournisseur, même numéro, même total) avec le document ${others}.`, documentId: inv.document_id, invoiceId: inv.invoice_id, source: "calculé" });
    }
  }
  const analysed = new Set(invoices.map((i) => i.document_id));
  for (const doc of documents) {
    if (doc.document_type === "invoice" && !analysed.has(doc.id)) {
      out.push({ id: `unan-${doc.id}`, kind: "unanalysed", severity: "low", message: "Facture importée sans données structurées enregistrées (traitement en attente ou non lancé).", documentId: doc.id, invoiceId: null, source: "calculé" });
    }
  }
  return out;
}

export interface ActivityItem { at: string; kind: "document" | "correction" | "sync" | "receipt"; text: string; href?: string }

export function dayKey(iso: string): string {
  return iso.slice(0, 10);
}

export function documentsPerDay(documents: DocumentRecord[], days = 14, now = new Date()): { day: string; documents: number }[] {
  const counts = new Map<string, number>();
  for (const d of documents) counts.set(dayKey(d.created_at), (counts.get(dayKey(d.created_at)) ?? 0) + 1);
  const out: { day: string; documents: number }[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const date = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - i));
    const key = date.toISOString().slice(0, 10);
    out.push({ day: key, documents: counts.get(key) ?? 0 });
  }
  return out;
}

export function tally<T>(items: T[], keyOf: (item: T) => string): { name: string; value: number }[] {
  const counts = new Map<string, number>();
  for (const item of items) counts.set(keyOf(item), (counts.get(keyOf(item)) ?? 0) + 1);
  return [...counts.entries()].map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value);
}

export function computeKpis(documents: DocumentRecord[], invoices: ExportedInvoiceRecord[], anomalies: Anomaly[]) {
  const pending = invoices.filter((i) => i.validation.status === "pending");
  return {
    documents: documents.length,
    byType: tally(documents, (d) => d.document_type),
    invoices: invoices.length,
    pending: pending.length,
    needsReview: invoices.filter((i) => i.validation.requires_review).length,
    approved: invoices.filter((i) => i.validation.status === "approved").length,
    rejected: invoices.filter((i) => i.validation.status === "rejected").length,
    correctedInvoices: invoices.filter((i) => i.validation.human_corrections.length > 0).length,
    anomalies: anomalies.length,
    highAnomalies: anomalies.filter((a) => a.severity === "high").length,
    pendingAmountByCurrency: sumByCurrency(pending.map((i) => ({ amount: i.fields.total_ttc, currency: i.fields.currency }))),
    textSources: tally(invoices, (i) => i.provenance.text_source),
    // « non enregistré » : la provenance par page n'existe pas pour toutes les extractions ; on ne devine pas le moteur.
    ocrEngines: tally(invoices.filter((i) => i.provenance.text_source !== "native"), (i) => (i.provenance.ocr_engines?.length ? i.provenance.ocr_engines.join(" + ") : "non enregistré")),
    withheldFields: invoices.reduce((n, i) => n + i.provenance.withheld_fields.length, 0),
  };
}

export function recentActivity(documents: DocumentRecord[], invoices: ExportedInvoiceRecord[], limit = 10): ActivityItem[] {
  const items: ActivityItem[] = documents.map((d) => ({ at: d.created_at, kind: "document" as const, text: `Document #${d.id} importé`, href: `/documents/${d.id}` }));
  for (const inv of invoices) {
    for (const c of inv.validation.human_corrections) {
      items.push({ at: c.at, kind: "correction", text: `Correction de « ${c.field} » sur la facture #${inv.document_id}`, href: `/documents/${inv.document_id}` });
    }
  }
  return items.sort((a, b) => b.at.localeCompare(a.at)).slice(0, limit);
}
