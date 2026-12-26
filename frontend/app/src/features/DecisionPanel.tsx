import { useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { useAuth } from "@/lib/auth";
import { useDecideInvoice } from "@/lib/queries";
import type { ExportedInvoiceRecord } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";

/** Décision humaine : jamais automatique. Visible seulement pour une identité authentifiée qui détient `invoices:decide` ; l'API revérifie
 *  la session, le jeton CSRF, le rôle, les contrôles financiers et la séparation des tâches (l'auteur d'une correction n'approuve pas). */
export function DecisionPanel({ invoice }: { invoice: ExportedInvoiceRecord }) {
  const { can, session } = useAuth();
  const decide = useDecideInvoice();
  const { notify } = useToast();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const status = invoice.validation.status;

  if (status !== "pending") {
    return <Alert tone={status === "approved" ? "success" : "warning"} title={status === "approved" ? "Facture approuvée" : "Facture rejetée"}>La décision est définitive et figure dans l'historique et le journal d'audit.</Alert>;
  }
  if (!can("invoices:decide")) {
    return <Alert tone="info" title="Décision réservée aux validateurs">Votre rôle ({session.role}) peut corriger des champs mais ne peut ni approuver ni rejeter. Aucune approbation n'est automatique.</Alert>;
  }
  const submit = (decision: "approve" | "reject") => {
    setError(null);
    if (reason.trim().length < 3) { setError("Un motif de décision est obligatoire (3 caractères minimum)."); return; }
    decide.mutate({ invoiceId: invoice.invoice_id, decision, reason: reason.trim() }, {
      onSuccess: (r) => { notify({ tone: "success", title: r.validation_status === "approved" ? "Facture approuvée" : "Facture rejetée", description: `Par ${r.decided_by ?? "—"} le ${formatDateTime(r.decided_at)}.` }); setReason(""); },
      onError: (e) => setError(e.message),
    });
  };
  return (
    <form onSubmit={(e) => e.preventDefault()} noValidate className="flex flex-col gap-4 rounded-xl border border-border p-4" aria-label="Décision humaine">
      <h3 className="text-sm font-semibold">Décision humaine ({session.username})</h3>
      <p className="text-sm text-muted-foreground">L'approbation est refusée par l'API si la revue est requise, si un champ est invalide ou manquant, si les montants sont incohérents, ou si vous avez vous-même corrigé cette facture.</p>
      <Field label="Motif de la décision (obligatoire)">{(p) => <Textarea {...p} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />}</Field>
      {error && <Alert tone="danger" title="Décision refusée">{error}</Alert>}
      <div className="flex flex-wrap gap-3">
        <Button type="button" disabled={decide.isPending} onClick={() => submit("approve")}><CheckCircle2 className="h-4 w-4" aria-hidden /> Approuver</Button>
        <Button type="button" variant="outline" disabled={decide.isPending} onClick={() => submit("reject")}><XCircle className="h-4 w-4" aria-hidden /> Rejeter</Button>
      </div>
    </form>
  );
}
