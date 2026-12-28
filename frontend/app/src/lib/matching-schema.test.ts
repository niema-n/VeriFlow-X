import { describe, expect, it } from "vitest";
import { MatchingSchema } from "./schemas";

describe("réponse de rapprochement", () => {
  it("accepte un dossier non rapprochable et des valeurs non lues", () => {
    const parsed = MatchingSchema.safeParse({
      version: "B3.0", status: "not_matchable", requires_review: true, financial_approval: false, notice: "n", score: 0,
      documents: [{ role: "invoice", document_id: 1, extraction_status: "abstained", order_reference: null, document_number: null, supplier: null }],
      reasons: ["Lignes de facture non extraites."], summary: null, lines: [], anomalies: [], impossible_checks: [],
    });
    expect(parsed.success, JSON.stringify(parsed.error?.issues)).toBe(true);
  });
});
