import { localDay } from "./dashboard";
import type { DocumentRecord, ExportedInvoiceRecord } from "./schemas";

/** Filtres du tableau de bord transmis par l'adresse (mêmes noms que la liste des documents). */
export const SCOPE_KEYS = ["from", "to", "supplier", "type", "currency", "status", "source"] as const;
export type Scope = Partial<Record<(typeof SCOPE_KEYS)[number], string>>;

export const readScope = (params: URLSearchParams): Scope =>
  Object.fromEntries(SCOPE_KEYS.map((k) => [k, params.get(k) ?? ""]).filter(([, v]) => v)) as Scope;

/* Restreint les données AVANT le calcul des anomalies, comme le serveur : un doublon est jugé à l'intérieur du périmètre. */
export function inScope(invoices: ExportedInvoiceRecord[], documents: DocumentRecord[], scope: Scope) {
  const byDocument = new Map(invoices.map((i) => [i.document_id, i]));
  const kept = documents.filter((d) => {
    const inv = byDocument.get(d.id);
    const day = localDay(d.created_at);
    return !((scope.from && day < scope.from) || (scope.to && day > scope.to)
      || (scope.supplier && d.supplier !== scope.supplier) || (scope.type && d.document_type !== scope.type)
      || (scope.currency && inv?.fields.currency !== scope.currency) || (scope.status && inv?.validation.status !== scope.status)
      || (scope.source && inv?.provenance.text_source !== scope.source));
  });
  const ids = new Set(kept.map((d) => d.id));
  return { documents: kept, invoices: invoices.filter((i) => ids.has(i.document_id)) };
}
