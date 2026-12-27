import { localDay } from "@/lib/dashboard";
import type { ExportedInvoiceRecord } from "@/lib/schemas";

/** Filtres de la liste des documents. Mêmes notions que le tableau de bord : période = jour d'import local,
    fournisseur = saisi à l'import, devise/statut/source/moteur = ceux de la facture. */
export interface DocumentFilters {
  q: string; type: string; status: string; review: string; from: string; to: string; supplier: string;
  currency: string; source: string; engine: string; anomalies: string;
}
export const FILTER_NAMES = ["q", "type", "status", "review", "from", "to", "supplier", "currency", "source", "engine", "anomalies"] as const;
export interface DocumentRow {
  doc: { id: number; supplier: string; filename: string; document_type: string; created_at: string };
  inv?: ExportedInvoiceRecord;
}

export const openAnomalies = (inv: ExportedInvoiceRecord | undefined) => (inv ? (inv.open_anomalies ?? inv.anomalies) : []);

export function matchesFilters({ doc, inv }: DocumentRow, f: DocumentFilters): boolean {
  if (f.type && doc.document_type !== f.type) return false;
  if (f.status && inv?.validation.status !== f.status) return false;
  if (f.review === "1" && !inv?.validation.requires_review) return false;
  if (f.review === "0" && (!inv || inv.validation.requires_review)) return false;
  if (f.supplier && doc.supplier !== f.supplier) return false;
  if (f.currency && inv?.fields.currency !== f.currency) return false;
  if (f.source && inv?.provenance.text_source !== f.source) return false;
  if (f.engine && !(inv?.provenance.ocr_engines ?? []).includes(f.engine)) return false;
  if (f.anomalies === "1" && openAnomalies(inv).length === 0) return false;
  if (f.anomalies === "0" && (!inv || openAnomalies(inv).length > 0)) return false;
  const day = localDay(new Date(doc.created_at));
  if ((f.from && day < f.from) || (f.to && day > f.to)) return false;
  const needle = f.q.trim().toLowerCase();
  return !needle || [String(doc.id), doc.supplier, doc.filename, inv?.fields.invoice_number, inv?.fields.supplier, inv?.fields.customer]
    .some((v) => v?.toLowerCase().includes(needle));
}
