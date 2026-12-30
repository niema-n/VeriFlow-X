import { z } from "zod";
import { CURRENCIES, MINOR_UNITS } from "./currencies";
import type { ExportedInvoiceRecord } from "./schemas";

export { CURRENCIES };

/* Mêmes règles que le serveur (backend/app/schemas/invoice_correction.py) : le formulaire refuse avant l'envoi, le serveur reste l'autorité. */
export type CorrectionField = "invoice_number" | "invoice_date" | "supplier_name" | "customer_name" | "subtotal_ht" | "vat_amount" | "total_ttc" | "currency";
export const CORRECTION_FIELDS: { name: CorrectionField; label: string; kind: "text" | "date" | "amount" | "currency"; max?: number; exportKey: keyof ExportedInvoiceRecord["fields"] }[] = [
  { name: "invoice_number", label: "N° de facture", kind: "text", max: 100, exportKey: "invoice_number" },
  { name: "invoice_date", label: "Date de facture", kind: "date", exportKey: "invoice_date" },
  { name: "supplier_name", label: "Fournisseur", kind: "text", max: 200, exportKey: "supplier" },
  { name: "customer_name", label: "Client", kind: "text", max: 200, exportKey: "customer" },
  { name: "subtotal_ht", label: "Total HT", kind: "amount", exportKey: "subtotal_ht" },
  { name: "vat_amount", label: "TVA", kind: "amount", exportKey: "vat_amount" },
  { name: "total_ttc", label: "Total TTC", kind: "amount", exportKey: "total_ttc" },
  { name: "currency", label: "Devise", kind: "currency", exportKey: "currency" },
];
export const MIN_REASON = 3;

const hasControlCharacters = (v: string) => [...v].some((c) => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127);

export function valueSchema(field: CorrectionField, currency?: string | null) {
  const meta = CORRECTION_FIELDS.find((f) => f.name === field)!;
  const base = z.string().trim().min(1, "Valeur obligatoire (ou cochez « Vider la valeur »).").refine((v) => !hasControlCharacters(v), "Caractères de contrôle interdits.");
  switch (meta.kind) {
    case "amount":
      return base.regex(/^[0-9]+(?:\.[0-9]{1,4})?$/, "Montant attendu : nombre positif, point décimal, quatre décimales maximum (ex. 45.60).").max(32)
        .refine((v) => v.replace(".", "").length <= 20, "Montant hors limites.")
        .refine((v) => (v.split(".")[1] ?? "").replace(/0+$/, "").length <= (MINOR_UNITS[currency ?? ""] ?? 4), `${currency} n'admet pas autant de décimales : la saisie n'est pas arrondie.`);
    case "date":
      return base.regex(/^\d{4}-\d{2}-\d{2}$/, "Date attendue au format AAAA-MM-JJ.").refine((v) => {
        const d = new Date(`${v}T00:00:00Z`);
        return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v;
      }, "Date invalide.");
    case "currency":
      return base.refine((v) => CURRENCIES.includes(v.toUpperCase()), "Devise attendue : un code ISO 4217 (par exemple EUR, MAD, USD, TND).");
    default:
      return base.max(meta.max ?? 200, `${meta.max ?? 200} caractères maximum.`);
  }
}

export interface CorrectionDraft { field: CorrectionField; value: string; clear: boolean; reason: string }
export type CorrectionErrors = Partial<Record<"value" | "reason", string>>;

export function validateCorrection(draft: CorrectionDraft, current: string | null, currency?: string | null): CorrectionErrors {
  const errors: CorrectionErrors = {};
  if (!draft.clear) {
    const parsed = valueSchema(draft.field, currency).safeParse(draft.value);
    if (!parsed.success) errors.value = parsed.error.issues[0]?.message;
    else if (current !== null && normalise(draft.field, current) === normalise(draft.field, parsed.data)) errors.value = "La valeur saisie est identique à la valeur actuelle.";
  } else if (current === null) {
    errors.value = "La valeur est déjà vide.";
  }
  const reason = z.string().trim().min(MIN_REASON, `Motif obligatoire (${MIN_REASON} caractères minimum).`).max(2000, "2000 caractères maximum.").safeParse(draft.reason);
  if (!reason.success) errors.reason = reason.error.issues[0]?.message;
  return errors;
}

export function normalise(field: CorrectionField, value: string): string {
  const meta = CORRECTION_FIELDS.find((f) => f.name === field)!;
  if (meta.kind === "currency") return value.trim().toUpperCase();
  if (meta.kind === "amount") {
    const [i, f = ""] = value.trim().split(".");
    return `${BigInt(i!)}.${f.replace(/0+$/, "").padEnd(2, "0")}`;
  }
  return value.trim();
}

export const currentValue = (inv: ExportedInvoiceRecord, field: CorrectionField): string | null => {
  const value = inv.fields[CORRECTION_FIELDS.find((f) => f.name === field)!.exportKey];
  return typeof value === "string" ? value : null;
};
