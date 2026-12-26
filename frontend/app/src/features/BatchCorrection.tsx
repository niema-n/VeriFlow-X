import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/feedback";
import { Input, Textarea } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { request } from "@/lib/api";
import { CORRECTION_FIELDS, currentValue, normalise } from "@/lib/corrections";
import { keys } from "@/lib/queries";
import type { ExportedInvoiceRecord } from "@/lib/schemas";

/** Plusieurs champs, une justification, une seule transaction : tout est enregistré et historisé, ou rien. */
export function BatchCorrection({ invoice }: { invoice: ExportedInvoiceRecord }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const client = useQueryClient();
  const { notify } = useToast();
  const editable = invoice.validation.status === "pending";
  const changed = CORRECTION_FIELDS.filter((f) => (values[f.name] ?? "").trim() !== "");

  const send = async () => {
    setError(null);
    setBusy(true);
    try {
      await request("PATCH", `/invoices/${invoice.invoice_id}/corrections`, z.looseObject({ changed: z.array(z.string()) }), { json: {
        changes: Object.fromEntries(changed.map((f) => [f.name, normalise(f.name, values[f.name]!.trim())])),
        expected: Object.fromEntries(changed.map((f) => [f.name, currentValue(invoice, f.name)])),
        reason: reason.trim(),
      } });
      notify({ tone: "success", title: `${changed.length} champ(s) corrigé(s)`, description: "La facture reste en attente de décision humaine." });
      setValues({}); setReason("");
      await client.invalidateQueries({ queryKey: keys.export });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur");
    }
    setBusy(false);
  };

  return (
    <section aria-label="Correction groupée" className="rounded-xl border border-border p-4">
      <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((v) => !v)}>Corriger plusieurs champs en une fois</Button>
      {open && (
        <div className="mt-3 flex flex-col gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            {CORRECTION_FIELDS.map((f) => (
              <label key={f.name} className="text-sm">{f.label} <span className="text-xs text-muted-foreground">(actuel : {currentValue(invoice, f.name) ?? "vide"})</span>
                <Input aria-label={`Groupé : ${f.label}`} disabled={!editable} value={values[f.name] ?? ""} placeholder="inchangé" onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
              </label>
            ))}
          </div>
          <label className="text-sm">Justification commune (obligatoire)<Textarea aria-label="Justification commune" disabled={!editable} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} /></label>
          {error && <Alert tone="danger" title="Aucune modification enregistrée">{error}</Alert>}
          <div><Button size="sm" disabled={!editable || busy || changed.length === 0 || !reason.trim()} onClick={() => void send()}>Enregistrer {changed.length} champ(s)</Button></div>
        </div>
      )}
    </section>
  );
}
