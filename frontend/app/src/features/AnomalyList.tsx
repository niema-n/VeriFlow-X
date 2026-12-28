import { useState } from "react";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/form";
import { useAuth } from "@/lib/auth";
import { documentAnomaliesQuery } from "@/features/anomalies/DocumentAnomalies";
import { STATE } from "@/features/anomalies/meta";
import { anomalyLabel } from "@/lib/labels";
import { useAcceptAnomaly, useAnomalies } from "@/lib/queries";
import type { ExportedInvoiceRecord } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";

/** Cycle de vie des anomalies d'une facture : actives, acceptées avec justification, résolues. Rien n'est effacé. */
export function AnomalyList({ invoice }: { invoice: ExportedInvoiceRecord }) {
  const { can } = useAuth();
  const accept = useAcceptAnomaly();
  const register = useAnomalies(documentAnomaliesQuery(invoice.document_id)).data?.items ?? [];
  /** Statut dans le centre d'un avertissement qui n'y est plus ouvert : la fiche ne le contredit pas. */
  const closedAs = (message: string) => {
    const linked = register.filter((a) => a.details.sources?.includes(message));
    return linked.length > 0 && linked.every((a) => a.status === "resolved" || a.status === "rejected") ? STATE[linked[0]!.status]?.label : undefined;
  };
  const [target, setTarget] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const open = invoice.open_anomalies ?? invoice.anomalies;
  const accepted = invoice.accepted_anomalies ?? [];
  const resolved = invoice.resolved_anomalies ?? [];
  const mayAccept = can("anomalies:accept") && invoice.validation.status === "pending";
  return (
    <>
      {open.length > 0 && (
        <Alert tone="warning" title="Anomalies ouvertes">
          <ul className="list-disc pl-5">
            {open.map((message) => (
              <li key={message}>
                {anomalyLabel(message)}
                {closedAs(message) && <span className="ml-1 text-xs font-semibold" data-testid="closed-in-center">({closedAs(message)} dans le centre des anomalies ; ce contrôle reste appliqué à l'approbation)</span>}
                {mayAccept && target !== message && <Button size="sm" variant="ghost" onClick={() => { setTarget(message); setReason(""); accept.reset(); }}>Accepter avec justification</Button>}
                {target === message && (
                  <form className="my-2 flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); accept.mutate({ invoiceId: invoice.invoice_id, message, reason: reason.trim() }, { onSuccess: () => setTarget(null) }); }}>
                    <Field label="Justification (obligatoire)">{(p) => <Textarea {...p} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />}</Field>
                    <p className="text-xs">L'anomalie reste visible comme acceptée, à votre nom. Aucune valeur n'est modifiée et les contrôles d'approbation restent appliqués.</p>
                    <div className="flex gap-2">
                      <Button size="sm" type="submit" disabled={reason.trim().length < 3 || accept.isPending}>Confirmer l'acceptation</Button>
                      <Button size="sm" type="button" variant="outline" onClick={() => setTarget(null)}>Annuler</Button>
                    </div>
                    {accept.isError && <p className="text-xs text-danger">{accept.error.message}</p>}
                  </form>
                )}
              </li>
            ))}
          </ul>
        </Alert>
      )}
      {accepted.length > 0 && (
        <Alert tone="info" title="Anomalies acceptées">
          <ul className="list-disc pl-5" data-testid="accepted-anomalies">
            {accepted.map((a) => <li key={a.message}>{anomalyLabel(a.message)}<span className="block text-xs text-muted-foreground">Acceptée par {a.by ?? "—"} le {formatDateTime(a.at)} : {a.reason}</span></li>)}
          </ul>
        </Alert>
      )}
      {resolved.length > 0 && (
        <Alert tone="success" title="Anomalies résolues par correction">
          <ul className="list-disc pl-5" data-testid="resolved-anomalies">{resolved.map((m) => <li key={m}>{anomalyLabel(m)}</li>)}</ul>
          <p className="mt-1 text-xs">Les corrections, leurs auteurs et leurs motifs figurent dans l'historique.</p>
        </Alert>
      )}
    </>
  );
}
