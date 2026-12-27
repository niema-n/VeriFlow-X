import { describe, expect, it } from "vitest";
import { dashboardRows } from "@/lib/dashboard-export";
import type { Processing, Summary } from "@/lib/schemas";

const summary = {
  generated_at: "2026-12-26T10:00:00Z", options: { suppliers: [], currencies: [] }, documents: 3, by_type: [{ name: "invoice", value: 3 }],
  invoices: 3, approved: 1, rejected: 0, pending: 2, needs_correction: 1, awaiting_approval: 1,
  anomalies: { total: 2, high: 1, duplicates: 0, financial: 1, by_kind: [{ name: "financial", value: 1 }, { name: "field", value: 1 }],
    by_severity: [{ name: "high", value: 1 }], top_suppliers: [{ name: "=Atlas", value: 2 }] },
  amounts: { billed: { EUR: 123456789, MAD: 5 }, approved: {}, pending: { EUR: -1234 } }, without_amount: 0,
  text_sources: [{ name: "native", value: 3 }], ocr_engines: [],
  timeline: { monthly: false, points: [{ bucket: "2026-12-25", documents: 3, amounts: { EUR: 123456789 } }, { bucket: "2026-12-26", documents: 0, amounts: {} }] },
  previous: null,
  matching: { invoices: 1, by_status: [{ name: "discrepancies", value: 1 }], lines: { total: 3, matched: 2, discrepancy: 1, to_review: 0 } },
} as unknown as Summary;

describe("export CSV du tableau de bord", () => {
  it("écrit les montants et les ratios comme des nombres Excel en français", () => {
    const rows = dashboardRows(summary, undefined, [["Devise", "Toutes"]]);
    expect(rows[0]).toEqual(["Filtres", "Devise", "Toutes", ""]);
    expect(rows).toContainEqual(["Montants TTC", "Facturé EUR", "1234567,89", "EUR"]);
    expect(rows).toContainEqual(["Montants TTC", "Facturé MAD", "0,05", "MAD"]);
    expect(rows).toContainEqual(["Montants TTC", "En attente EUR", "-12,34", "EUR"]);
    expect(rows).toContainEqual(["Par jour", "2026-12-25 montant EUR", "1234567,89", "EUR"]);
    expect(rows.some((r) => r[1].startsWith("2026-12-26"))).toBe(false);
    expect(rows).toContainEqual(["Smart Matching par résultat", "Avec écart", "1", "factures"]);
  });
  it("couvre les traitements, sans inventer ce qui n'est pas disponible", () => {
    const processing = { success_rate: 0.5667, jobs: null, rejected_at_intake: null, durations: { count: 0, mean_ms: null, median_ms: null, p95_ms: null },
      engines: [], completeness: { invoices: 0, complete: 0, partial: 0, empty: 0, mean_ratio: null }, confidence: { pages: 0, mean_score: null },
      lines_validated: 0, batches: [], events: [] } as unknown as Processing;
    const rows = dashboardRows(summary, processing, []);
    expect(rows).toContainEqual(["Traitements", "Taux de réussite", "56,67", "%"]);
    expect(rows).toContainEqual(["Durées d'analyse", "Médiane", "", "ms"]);
    expect(rows.some((r) => r[1] === "Travaux réussis")).toBe(false);
  });
});
