import { describe, expect, it } from "vitest";
import { ApiError, errorMessage } from "./api";
import { deriveAnomalies, computeKpis, documentsPerDay, recentActivity } from "./analytics";
import { listTrackedBatches, trackBatch, forgetBatch } from "./batches";
import { base64ToBlob, dhashFromGray, hamming, isDuplicate, negotiationReport } from "./capture";
import { CORRECTION_FIELDS, normalise, validateCorrection } from "./corrections";
import { clampPoint, defaultQuad, isConvexQuad, polygonArea, validateQuad, type Point } from "./geometry";
import { formatAmount, formatCents, parseCents, sumByCurrency } from "./money";
import { BatchItemsSchema, BatchSchema, CaptureAnalysisSchema, ConnectorsSchema, DocumentsSchema, ExportSchema, FieldsSchema, LineItemsSchema, MatchingSchema, SavedFieldsSchema, StatsSchema } from "./schemas";
import documents from "@/test/fixtures/documents.json";
import exported from "@/test/fixtures/export.json";
import fields1 from "@/test/fixtures/fields-1.json";
import saved1 from "@/test/fixtures/saved-1.json";
import matching from "@/test/fixtures/matching-2-5-6.json";
import connectors from "@/test/fixtures/connectors.json";
import connectorStats from "@/test/fixtures/connector-stats.json";

describe("montants décimaux (BigInt, jamais de flottant)", () => {
  it("parse et somme exactement", () => {
    expect(parseCents("45.60")).toBe(4560n);
    expect(parseCents("0.1")).toBe(10n);
    expect(parseCents("12")).toBe(1200n);
    expect(parseCents("1,5")).toBeNull();
    expect(parseCents("-3")).toBeNull();
    expect(parseCents(null)).toBeNull();
    expect(sumByCurrency([{ amount: "0.10", currency: "EUR" }, { amount: "0.20", currency: "EUR" }, { amount: "5", currency: "MAD" }, { amount: null, currency: "EUR" }])).toEqual({ EUR: 30n, MAD: 500n });
  });
  it("formate en français", () => {
    expect(formatCents(123456789n, "EUR")).toBe("1\u202f234\u202f567,89\u00a0€");
    expect(formatAmount("38.00", "EUR")).toBe("38,00\u00a0€");
    expect(formatAmount(null)).toBe("—");
    expect(formatAmount("119.125", "TND")).toBe("119,125\u00a0TND");
    expect(formatAmount("119.5000", "TND")).toBe("119,500\u00a0TND");
    expect(formatAmount("1234500", "JPY")).toBe("1\u202f234\u202f500\u00a0JPY");
    expect(formatAmount("0.125", "EUR")).toBe("0,125\u00a0€");
    expect(formatCents(12500n, "TND")).toBe("12,500\u00a0TND");
    expect(sumByCurrency([{ amount: "1.125", currency: "TND" }, { amount: "2", currency: "TND" }, { amount: "7", currency: "JPY" }])).toEqual({ TND: 3125n, JPY: 7n });
  });
});

describe("géométrie des quatre coins", () => {
  const quad: Point[] = [[100, 100], [900, 100], [900, 700], [100, 700]];
  it("valide un quadrilatère convexe", () => {
    expect(polygonArea(quad)).toBe(480000);
    expect(isConvexQuad(quad)).toBe(true);
    expect(validateQuad(quad, 1000, 800)).toBeNull();
  });
  it("refuse croisement, petite surface, hors image et points alignés", () => {
    expect(validateQuad([[100, 100], [900, 700], [900, 100], [100, 700]], 1000, 800)).toMatch(/convexe/);
    expect(validateQuad([[0, 0], [10, 0], [10, 10], [0, 10]], 1000, 800)).toMatch(/trop petit/);
    expect(validateQuad([[-200, 0], [900, 100], [900, 700], [100, 700]], 1000, 800)).toMatch(/hors de l'image/);
    expect(isConvexQuad([[0, 0], [10, 0], [20, 0], [5, 0]])).toBe(false);
    expect(validateQuad([[0, 0], [1, 1]] as Point[], 10, 10)).toMatch(/quatre coins/);
  });
  it("borne les points et propose un rectangle par défaut valide", () => {
    expect(clampPoint([-5, 2000], 1000, 800)).toEqual([0, 800]);
    expect(validateQuad(defaultQuad(1920, 1080), 1920, 1080)).toBeNull();
  });
});

describe("corrections : mêmes règles que le serveur", () => {
  const base = { reason: "lu sur le document original" };
  it("montants", () => {
    expect(validateCorrection({ field: "total_ttc", value: "45.60", clear: false, ...base }, "45.00")).toEqual({});
    expect(validateCorrection({ field: "total_ttc", value: "45,60", clear: false, ...base }, "45.00").value).toMatch(/Montant attendu/);
    expect(validateCorrection({ field: "total_ttc", value: "-1", clear: false, ...base }, "45.00").value).toMatch(/Montant attendu/);
    expect(validateCorrection({ field: "total_ttc", value: "45.601", clear: false, ...base }, "45.00", "EUR").value).toMatch(/pas autant de décimales/);
    expect(validateCorrection({ field: "total_ttc", value: "45.601", clear: false, ...base }, "45.00", "TND")).toEqual({});
    expect(validateCorrection({ field: "total_ttc", value: "45.60", clear: false, ...base }, "45.600", "TND").value).toMatch(/identique/);
    expect(validateCorrection({ field: "total_ttc", value: "45.6", clear: false, ...base }, "45.60").value).toMatch(/identique/);
  });
  it("dates, devises, longueurs et motif obligatoire", () => {
    expect(validateCorrection({ field: "invoice_date", value: "2026-02-30", clear: false, ...base }, null).value).toMatch(/invalide/);
    expect(validateCorrection({ field: "invoice_date", value: "15/11/2026", clear: false, ...base }, null).value).toMatch(/AAAA-MM-JJ/);
    expect(validateCorrection({ field: "invoice_date", value: "2026-11-15", clear: false, ...base }, null)).toEqual({});
    expect(validateCorrection({ field: "currency", value: "usd", clear: false, ...base }, "EUR")).toEqual({});
    expect(validateCorrection({ field: "currency", value: "xxq", clear: false, ...base }, "EUR").value).toMatch(/ISO 4217/);
    expect(validateCorrection({ field: "currency", value: "mad", clear: false, ...base }, "EUR")).toEqual({});
    expect(validateCorrection({ field: "invoice_number", value: "x".repeat(101), clear: false, ...base }, null).value).toMatch(/100/);
    expect(validateCorrection({ field: "invoice_number", value: "F1", clear: false, reason: "  " }, null).reason).toMatch(/Motif obligatoire/);
    expect(validateCorrection({ field: "invoice_number", value: "F1", clear: false, reason: "ab" }, null).reason).toBeDefined();
    expect(validateCorrection({ field: "customer_name", value: "", clear: true, ...base }, null).value).toMatch(/déjà vide/);
    expect(validateCorrection({ field: "customer_name", value: "", clear: true, ...base }, "ACME")).toEqual({});
    expect(CORRECTION_FIELDS).toHaveLength(8);
    expect(normalise("total_ttc", "45.6")).toBe("45.60");
    expect(normalise("currency", " eur ")).toBe("EUR");
  });
});

describe("capture côté navigateur", () => {
  it("dHash et doublons", () => {
    const flat = Array.from({ length: 72 }, () => 100);
    const ramp = Array.from({ length: 72 }, (_, i) => (i % 9) * 20);
    expect(dhashFromGray(flat)).toBe(0n);
    expect(hamming(dhashFromGray(ramp), 0n)).toBe(64);
    expect(isDuplicate(dhashFromGray(ramp), [dhashFromGray(ramp)])).toBe(true);
    expect(isDuplicate(dhashFromGray(ramp), [dhashFromGray(flat)])).toBe(false);
    expect(() => dhashFromGray([1, 2])).toThrow();
  });
  it("signale une résolution non accordée", () => {
    expect(negotiationReport([1920, 1080], [1920, 1080]).warning).toBeNull();
    expect(negotiationReport([1920, 1080], [640, 480]).warning).toBe("Résolution demandée 1920×1080 non accordée : 640×480 reçue.");
    expect(negotiationReport(null, [640, 480]).matched).toBe(true);
  });
  it("décode un base64", async () => {
    const blob = base64ToBlob(btoa("abc"), "image/jpeg");
    expect(blob.size).toBe(3);
    expect(blob.type).toBe("image/jpeg");
  });
});

describe("schémas validés sur les RÉPONSES RÉELLES de l'API (fixtures capturées)", () => {
  it("documents, export, champs, enregistrés, rapprochement, connecteurs, statistiques", () => {
    expect(DocumentsSchema.safeParse(documents).success).toBe(true);
    expect(ExportSchema.safeParse(exported).success).toBe(true);
    expect(FieldsSchema.safeParse(fields1).success).toBe(true);
    expect(SavedFieldsSchema.safeParse(saved1).success).toBe(true);
    expect(MatchingSchema.safeParse(matching).success).toBe(true);
    expect(ConnectorsSchema.safeParse(connectors).success).toBe(true);
    expect(StatsSchema.safeParse(connectorStats).success).toBe(true);
  });
  it("refuse une réponse mal formée au lieu de l'inventer", () => {
    expect(DocumentsSchema.safeParse([{ id: "x" }]).success).toBe(false);
    expect(ExportSchema.safeParse({ ...exported, invoices: [{ invoice_id: 1 }] }).success).toBe(false);
    expect(BatchSchema.safeParse({ id: "x", status: "weird" }).success).toBe(false);
    expect(BatchItemsSchema.safeParse({}).success).toBe(false);
    expect(LineItemsSchema.safeParse({ document_id: 1 }).success).toBe(false);
    expect(CaptureAnalysisSchema.safeParse({ review_required: false }).success).toBe(false);
  });
});

describe("indicateurs calculés sur des données réelles", () => {
  const docs = DocumentsSchema.parse(documents);
  const invoices = ExportSchema.parse(exported).invoices;
  it("KPI cohérents avec les données", () => {
    const anomalies = deriveAnomalies(invoices, docs);
    const k = computeKpis(docs, invoices, anomalies);
    expect(k.documents).toBe(docs.length);
    expect(k.invoices).toBe(invoices.length);
    expect(k.pending + k.approved + k.rejected).toBe(invoices.length);
    expect(k.anomalies).toBe(anomalies.length);
    expect(k.byType.reduce((n, t) => n + t.value, 0)).toBe(docs.length);
  });
  it("détecte un doublon probable et une facture non analysée", () => {
    const a = invoices[0];
    const dup = { ...a, invoice_id: 999, document_id: 998 };
    const found = deriveAnomalies([a, dup], [...docs, { id: 77, filename: "f", document_type: "invoice", supplier: "S", status: "registered", created_at: "2026-12-23T00:00:00Z" }]);
    expect(found.filter((x) => x.kind === "duplicate")).toHaveLength(2);
    expect(found.some((x) => x.kind === "unanalysed" && x.documentId === 77)).toBe(true);
    expect(deriveAnomalies([a], docs).some((x) => x.kind === "duplicate")).toBe(false);
  });
  it("série par jour et activité", () => {
    const perDay = documentsPerDay(docs, 14, new Date("2026-12-23T12:00:00Z"));
    expect(perDay).toHaveLength(14);
    expect(perDay.reduce((n, d) => n + d.documents, 0)).toBe(docs.length);
    expect(recentActivity(docs, invoices, 3)).toHaveLength(Math.min(3, docs.length));
  });
});

describe("erreurs API et suivi local des lots", () => {
  it("message lisible depuis le détail FastAPI", () => {
    expect(errorMessage(422, { detail: "Le document 6 n'est pas un bon de commande." })).toBe("Le document 6 n'est pas un bon de commande.");
    expect(errorMessage(422, { detail: [{ msg: "Value error, Devise autorisée : EUR ou MAD." }] })).toBe("Devise autorisée : EUR ou MAD.");
    expect(errorMessage(502, "")).toBe("API VeriFlow X injoignable.");
    expect(errorMessage(418, null)).toBe("Erreur HTTP 418.");
    expect(new ApiError(0, "x").isNetwork).toBe(true);
    expect(new ApiError(409, "x").isConflict).toBe(true);
  });
  it("conserve seulement identifiant et date, borne à 30 et refuse les données corrompues", () => {
    const store: Record<string, string> = {};
    const mem = { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } };
    for (let i = 0; i < 35; i++) trackBatch({ id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`, total: 1, label: `lot ${i}` }, mem);
    expect(listTrackedBatches(mem)).toHaveLength(30);
    forgetBatch("00000000-0000-4000-8000-000000000034", mem);
    expect(listTrackedBatches(mem)).toHaveLength(29);
    store["veriflow.batches.v1"] = '[{"id":"../../etc","total":1,"submittedAt":"x","label":"x"}]';
    expect(listTrackedBatches(mem)).toEqual([]);
    store["veriflow.batches.v1"] = "pas du json";
    expect(listTrackedBatches(mem)).toEqual([]);
  });
});
