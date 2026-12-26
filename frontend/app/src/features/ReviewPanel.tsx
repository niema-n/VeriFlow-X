import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";
import { BatchCorrection } from "@/features/BatchCorrection";
import { DecisionPanel } from "@/features/DecisionPanel";
import { CORRECTION_FIELDS, CURRENCIES, currentValue, normalise, validateCorrection, type CorrectionErrors, type CorrectionField } from "@/lib/corrections";
import { fieldLabel } from "@/lib/labels";
import { useCorrectInvoice, useExport } from "@/lib/queries";
import type { ExportedInvoiceRecord } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";

export function ReviewPanel({ invoice }: { invoice: ExportedInvoiceRecord }) {
  const [field, setField] = useState<CorrectionField>("invoice_number");
  const [value, setValue] = useState("");
  const [clear, setClear] = useState(false);
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<CorrectionErrors>({});
  const [conflict, setConflict] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const correct = useCorrectInvoice();
  const exp = useExport(false);
  const { notify } = useToast();
  const meta = CORRECTION_FIELDS.find((f) => f.name === field)!;
  const current = currentValue(invoice, field);
  const editable = invoice.validation.status === "pending";
  const history = [...invoice.validation.human_corrections].sort((a, b) => b.at.localeCompare(a.at));

  const submit = () => {
    setServerError(null);
    setConflict(null);
    const found = validateCorrection({ field, value, clear, reason }, current);
    setErrors(found);
    if (Object.keys(found).length) return;
    correct.mutate(
      { invoiceId: invoice.invoice_id, field_name: field, new_value: clear ? null : normalise(field, value), reason: reason.trim(), expected_value: current },
      {
        onSuccess: (r) => {
          notify({ tone: "success", title: r.changed ? "Correction enregistrée" : "Aucun changement", description: "La facture reste en attente de décision humaine." });
          setValue(""); setReason(""); setClear(false);
        },
        onError: (e) => {
          if (e instanceof ApiError && e.isConflict) {
            setConflict(e.message);
            void exp.refetch();
          } else setServerError(e.message);
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-5">
      <Alert tone="info" title="Aucune approbation automatique">
        Chaque correction est historisée avec son motif et son auteur authentifié. L'approbation ou le rejet est une décision humaine distincte, réservée au rôle validateur, motivée et tracée.
      </Alert>
      <DecisionPanel invoice={invoice} />
      {!editable && <Alert tone="warning" title="Correction impossible">La facture est « {invoice.validation.status === "approved" ? "approuvée" : "rejetée"} » : seule une facture en attente peut être corrigée.</Alert>}
      <form onSubmit={(e) => { e.preventDefault(); submit(); }} noValidate className="flex flex-col gap-4 rounded-xl border border-border p-4" aria-label="Corriger un champ">
        <h3 className="text-sm font-semibold">Corriger un champ</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Champ">{(p) => <Select {...p} value={field} disabled={!editable} onChange={(e) => { setField(e.target.value as CorrectionField); setValue(""); setErrors({}); setConflict(null); }}>{CORRECTION_FIELDS.map((f) => <option key={f.name} value={f.name}>{f.label}</option>)}</Select>}</Field>
          <div className="flex flex-col gap-1.5"><span className="text-sm font-medium">Valeur actuelle</span><p className="tabular flex h-10 items-center rounded-md bg-muted px-3 text-sm" data-testid="current-value">{current ?? "— (vide)"}</p></div>
        </div>
        <Field label={`Nouvelle valeur (${meta.label})`} error={errors.value} hint={meta.kind === "amount" ? "Nombre positif, point décimal, 2 décimales maximum (ex. 45.60)." : meta.kind === "date" ? "Format AAAA-MM-JJ." : undefined}>
          {(p) => meta.kind === "currency"
            ? <Select {...p} value={value} disabled={!editable || clear} onChange={(e) => setValue(e.target.value)}><option value="">Choisir…</option>{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</Select>
            : <Input {...p} value={value} disabled={!editable || clear} maxLength={meta.max ?? 40} inputMode={meta.kind === "amount" ? "decimal" : undefined} placeholder={meta.kind === "date" ? "2026-11-15" : undefined} onChange={(e) => setValue(e.target.value)} />}
        </Field>
        <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={clear} disabled={!editable} onChange={(e) => setClear(e.target.checked)} /> Vider la valeur (enregistrer « non renseigné »)</label>
        <Field label="Motif de la correction (obligatoire)" error={errors.reason} hint="Expliquez la source de la correction (ex. « lu sur le document original, page 1 »).">{(p) => <Textarea {...p} value={reason} disabled={!editable} maxLength={2000} onChange={(e) => setReason(e.target.value)} />}</Field>
        {conflict && (
          <Alert tone="warning" title="Conflit de modification">
            <p>{conflict}</p>
            <p className="mt-1">Cette valeur a changé depuis que vous l'avez consultée. La valeur actuelle vient d'être rechargée ci-dessus : vérifiez-la puis renvoyez votre correction.</p>
          </Alert>
        )}
        {serverError && <Alert tone="danger" title="Correction refusée par l'API">{serverError}</Alert>}
        <div><Button type="submit" disabled={!editable || correct.isPending}>{correct.isPending ? "Enregistrement…" : "Enregistrer la correction"}</Button></div>
      </form>
      <BatchCorrection invoice={invoice} />
      <section aria-label="Historique des corrections">
        <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><ShieldAlert className="h-4 w-4" aria-hidden /> Historique des corrections ({history.length})</h3>
        {history.length === 0 ? <p className="text-sm text-muted-foreground">Aucune correction humaine sur cette facture.</p> : (
          <Table aria-label="Historique des corrections">
            <THead><TR><TH>Date</TH><TH>Champ</TH><TH>Ancienne valeur</TH><TH>Nouvelle valeur</TH><TH>Motif</TH><TH>Auteur</TH></TR></THead>
            <TBody>{history.map((h, i) => (
              <TR key={`${h.at}-${i}`}><TD className="whitespace-nowrap text-xs">{formatDateTime(h.at)}</TD><TD>{fieldLabel(h.field)}</TD><TD className="tabular">{h.old ?? "—"}</TD><TD className="tabular">{h.new ?? "—"}</TD><TD className="max-w-xs text-xs">{h.reason}</TD><TD className="text-xs">{h.by ?? "non renseigné"}</TD></TR>
            ))}</TBody>
          </Table>
        )}
      </section>
    </div>
  );
}
