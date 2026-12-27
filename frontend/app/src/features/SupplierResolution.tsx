import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { request } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ExportedInvoiceRecord } from "@/lib/schemas";
import { isUnconfirmed, supplierDiverges } from "@/lib/supplier";

/** Fournisseur saisi, lu et retenu : la divergence est tranchée par une personne, avec un motif, et historisée. */
export function SupplierResolution({ invoice, entered, read }: { invoice: ExportedInvoiceRecord; entered: string; read: string | null }) {
  const { can } = useAuth();
  const { notify } = useToast();
  const client = useQueryClient();
  const [choice, setChoice] = useState("");
  const [other, setOther] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const retained = invoice.fields.supplier;
  const confirmed = !!invoice.validation.supplier_confirmed;
  const diverges = supplierDiverges(entered, read ?? retained) || supplierDiverges(entered, retained);
  if (!diverges && !confirmed && retained) return null;
  const editable = invoice.validation.status === "pending" && can("invoices:correct") && !confirmed;
  const options: [string, string][] = [
    ...(read ? [["read", `Retenir la valeur lue « ${read} »`] as [string, string]] : []),
    ...(isUnconfirmed(entered) ? [] : [["entered", `Retenir la valeur saisie « ${entered} »`] as [string, string]]), ["other", "Saisir une autre valeur"],
  ];

  const send = async () => {
    setError(null);
    setBusy(true);
    try {
      await request("POST", `/invoices/${invoice.invoice_id}/supplier-resolution`, z.looseObject({ changed: z.boolean() }),
        { json: { choice, reason: reason.trim(), ...(choice === "other" ? { value: other.trim() } : {}) } });
      notify({ tone: "success", title: "Fournisseur tranché", description: "La facture reste en attente de décision humaine." });
      await client.invalidateQueries();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur");
    }
    setBusy(false);
  };

  return (
    <section aria-label="Fournisseur de la facture" className="mb-3">
      <Alert tone={confirmed ? "info" : "warning"} title={confirmed ? "Fournisseur confirmé par une personne" : retained ? "Fournisseur saisi différent du fournisseur lu" : "Fournisseur non retenu par la lecture"}>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4">
          <dt>Saisi à l'import</dt><dd className="font-medium">{isUnconfirmed(entered) ? "Non saisi : à confirmer" : entered}</dd>
          <dt>Lu sur le document</dt><dd className="font-medium">{read ?? "non détecté"}</dd>
          <dt>Retenu sur la facture</dt><dd className="font-medium">{retained ?? "aucun"}</dd>
        </dl>
        {editable && (
          <form className="mt-3 flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); void send(); }}>
            <fieldset className="flex flex-col gap-1"><legend className="sr-only">Choix du fournisseur</legend>
              {options.map(([key, label]) => <label key={key} className="flex cursor-pointer items-center gap-2"><input type="radio" name="supplier-choice" value={key} checked={choice === key} onChange={() => setChoice(key)} /> {label}</label>)}
            </fieldset>
            {choice === "other" && <Input aria-label="Autre fournisseur" value={other} maxLength={200} onChange={(e) => setOther(e.target.value)} />}
            <Textarea aria-label="Motif du choix du fournisseur" placeholder="Motif (obligatoire)" value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
            {error && <p className="text-sm text-danger" role="alert">{error}</p>}
            <div><Button type="submit" size="sm" disabled={busy || !choice || !reason.trim() || (choice === "other" && !other.trim())}>Enregistrer la décision</Button></div>
          </form>
        )}
      </Alert>
    </section>
  );
}
