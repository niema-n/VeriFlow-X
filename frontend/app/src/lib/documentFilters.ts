import type { ExportedInvoiceRecord } from "@/lib/schemas";

/** Filtres de la liste, portés par l'adresse (le tableau de bord les transmet) et exécutés par l'API. */
export interface DocumentFilters {
  q: string; type: string; status: string; review: string; from: string; to: string; supplier: string;
  currency: string; source: string; engine: string; anomalies: string;
}
export const FILTER_NAMES = ["q", "type", "status", "review", "from", "to", "supplier", "currency", "source", "engine", "anomalies"] as const;

export const openAnomalies = (inv: ExportedInvoiceRecord | undefined) => (inv ? (inv.open_anomalies ?? inv.anomalies) : []);
