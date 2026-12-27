import { describe, expect, it } from "vitest";
import { matchesFilters, type DocumentFilters, type DocumentRow } from "@/lib/documentFilters";

const none: DocumentFilters = { q: "", type: "", status: "", review: "", from: "", to: "", supplier: "", currency: "", source: "", engine: "", anomalies: "" };
const row = {
  doc: { id: 7, supplier: "Atlas", filename: "a.pdf", document_type: "invoice", created_at: "2026-12-20T12:00:00Z" },
  inv: { fields: { invoice_number: "F-1", supplier: "Atlas SARL", customer: null, currency: "MAD" }, validation: { status: "pending", requires_review: false },
    provenance: { text_source: "ocr", ocr_engines: ["tesseract"] }, anomalies: ["x"], open_anomalies: [] },
} as unknown as DocumentRow;
const match = (patch: Partial<DocumentFilters>, value: DocumentRow = row) => matchesFilters(value, { ...none, ...patch });

describe("filtres de la liste des documents", () => {
  it("combine période, fournisseur, devise, statut, source, moteur et anomalies", () => {
    expect(match({ from: "2026-12-20", to: "2026-12-20", supplier: "Atlas", currency: "MAD", status: "pending", source: "ocr", engine: "tesseract", anomalies: "0", review: "0" })).toBe(true);
    for (const patch of [{ from: "2026-12-21" }, { to: "2026-12-19" }, { supplier: "Autre" }, { currency: "EUR" }, { engine: "easyocr" }, { source: "native" }, { anomalies: "1" }, { review: "1" }])
      expect(match(patch)).toBe(false);
  });
  it("écarte un document sans facture dès qu'un critère de facture est demandé", () => {
    const bare = { doc: row.doc } as DocumentRow;
    expect(match({}, bare)).toBe(true);
    for (const patch of [{ currency: "MAD" }, { status: "pending" }, { anomalies: "0" }, { review: "0" }, { source: "ocr" }])
      expect(match(patch, bare)).toBe(false);
  });
});
