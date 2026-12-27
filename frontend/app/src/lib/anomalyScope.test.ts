import { describe, expect, it } from "vitest";
import { inScope, readScope } from "@/lib/anomalyScope";
import type { DocumentRecord, ExportedInvoiceRecord } from "@/lib/schemas";

const doc = (id: number, supplier: string, type = "invoice") => ({ id, supplier, document_type: type, created_at: `2026-12-2${id}T12:00:00Z`, filename: "f", status: "x" }) as DocumentRecord;
const invoice = (document_id: number, currency: string, status: string) =>
  ({ document_id, fields: { currency }, validation: { status }, provenance: { text_source: "native" } }) as unknown as ExportedInvoiceRecord;

const documents = [doc(1, "Atlas"), doc(2, "Boreal"), doc(3, "Atlas", "delivery_note")];
const invoices = [invoice(1, "MAD", "pending"), invoice(2, "EUR", "approved")];
const ids = (scope: Parameters<typeof inScope>[2]) => inScope(invoices, documents, scope).documents.map((d) => d.id);

describe("périmètre du centre des anomalies", () => {
  it("applique les filtres du tableau de bord", () => {
    expect(ids({})).toEqual([1, 2, 3]);
    expect(ids({ supplier: "Atlas" })).toEqual([1, 3]);
    expect(ids({ supplier: "Atlas", type: "invoice" })).toEqual([1]);
    expect(ids({ currency: "EUR" })).toEqual([2]);
    expect(ids({ status: "pending", source: "native" })).toEqual([1]);
    expect(ids({ from: "2026-12-22", to: "2026-12-22" })).toEqual([2]);
    expect(inScope(invoices, documents, { currency: "EUR" }).invoices).toHaveLength(1);
  });
  it("ne lit que les filtres connus de l'adresse", () => {
    expect(readScope(new URLSearchParams("supplier=Atlas&kind=duplicate&from="))).toEqual({ supplier: "Atlas" });
  });
});
