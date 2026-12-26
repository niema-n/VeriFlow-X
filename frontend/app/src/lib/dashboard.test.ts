import { describe, expect, it } from "vitest";
import { amountSeries, applyFilters, periodRange, previousRange, summarise, timeline, type Filters } from "./dashboard";
import type { DocumentRecord, ExportedInvoiceRecord } from "./schemas";

const doc = (id: number, supplier: string, day: string, type = "invoice") => ({ id, supplier, document_type: type, filename: `${id}.pdf`, status: "registered", created_at: `${day}T12:00:00` }) as DocumentRecord;
const invoice = (id: number, total: string | null, currency: string, status = "pending", review = false, number: string | null = `N${id}`) => ({
  invoice_id: id, document_id: id, filename: null,
  fields: { invoice_number: number, invoice_date: "2026-01-01", supplier: "A", customer: "C", subtotal_ht: "1.00", vat_amount: "0.00", total_ttc: total, currency },
  validation: { status, requires_review: review, human_corrections: [] },
  provenance: { extraction_method: "hybrid", extracted_at: null, text_source: "native", withheld_fields: [], ocr_engines: [], amounts_consistent: true }, anomalies: [],
}) as unknown as ExportedInvoiceRecord;
const ALL: Filters = { period: "all", from: "", to: "", supplier: "", type: "", currency: "", status: "" };
const documents = [doc(1, "A", "2026-03-10"), doc(2, "A", "2026-03-11"), doc(3, "B", "2026-02-01"), doc(4, "B", "2026-03-11", "delivery_note")];
const invoices = [invoice(1, "0.10", "EUR", "approved"), invoice(2, "0.20", "EUR", "pending", true), invoice(3, "5.00", "MAD")];

describe("tableau de bord", () => {
  it("sépare les devises, la correction et l'approbation", () => {
    const s = summarise(documents, invoices);
    expect(s.billed).toEqual({ EUR: 30n, MAD: 500n });
    expect([s.approved, s.pending, s.needsCorrection, s.awaitingApproval]).toEqual([1, 2, 1, 1]);
    expect(s.byType).toContainEqual({ name: "delivery_note", value: 1 });
  });
  it("applique les filtres et la période", () => {
    const range = periodRange({ period: "7", from: "", to: "" }, new Date(2026, 2, 12));
    expect(range).toEqual({ from: "2026-03-06", to: "2026-03-12" });
    expect(previousRange(range)).toEqual({ from: "2026-02-27", to: "2026-03-05" });
    expect(previousRange({ from: null, to: null })).toBeNull();
    expect(applyFilters(documents, invoices, ALL, range).documents.map((d) => d.id)).toEqual([1, 2, 4]);
    expect(applyFilters(documents, invoices, { ...ALL, currency: "MAD" }, { from: null, to: null }).documents.map((d) => d.id)).toEqual([3]);
    expect(applyFilters(documents, invoices, { ...ALL, supplier: "B", type: "invoice" }, { from: null, to: null }).invoices).toHaveLength(1);
  });
  it("construit des séries continues sans mélanger les devises", () => {
    const series = timeline(documents, { from: "2026-03-09", to: "2026-03-11" });
    expect(series).toEqual({ monthly: false, points: [{ bucket: "2026-03-09", documents: 0 }, { bucket: "2026-03-10", documents: 1 }, { bucket: "2026-03-11", documents: 2 }] });
    expect(timeline(documents, { from: "2026-01-01", to: "2026-03-31" }).monthly).toBe(true);
    expect(amountSeries(documents, invoices, "EUR", true)).toEqual([{ bucket: "2026-03", cents: "30", amount: 0.3 }]);
  });
});
