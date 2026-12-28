import { useState } from "react";
import { Link } from "react-router";
import { ExternalLink } from "lucide-react";
import { Alert, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Select, Textarea } from "@/components/ui/form";
import { useAuth } from "@/lib/auth";
import { useAnomaly, useAnomalyAction, useAssignees } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { CATEGORY, EVENT, MetaBadge, ORIGIN, QUALIFICATION, SEVERITY, STATE } from "./meta";

export const MIN_REASON = 10;
/** Nombres affichés à la française ; les autres textes sont inchangés. */
const french = (v: unknown) => String(v).replace(/(?<![\d.])(-?\d+)\.(\d+)(?![\d.])/g, "$1,$2");

export function AnomalyDetail({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { can } = useAuth();
  const detail = useAnomaly(id);
  const manage = can("anomalies:manage");
  const assignees = useAssignees(manage && id !== null);
  const action = useAnomalyAction();
  const [reason, setReason] = useState("");
  const a = detail.data;
  const close = () => { setReason(""); action.reset(); onClose(); };
  const send = (kind: string, assignee?: string | null) => a && action.mutate(
    { id: a.id, action: kind, reason: reason.trim(), expected_version: a.version, ...(assignee !== undefined ? { assignee } : {}) },
    { onSuccess: () => setReason("") },
  );
  const sensitive = !!a && (a.severity === "critical" || a.severity === "high" || a.qualification === "confirmed");
  const mayDecide = !sensitive || can("anomalies:accept");
  const active = a?.status === "open" || a?.status === "in_progress";
  const explained = reason.trim().length >= MIN_REASON;
  const values = a ? ([["Champ", a.details.field], ["Attendu", a.details.expected], ["Observé", a.details.observed], ["Écart", a.details.difference], ["Preuve", a.details.evidence]] as const).filter(([, v]) => v !== undefined && v !== null && v !== "") : [];
  return (
    <Dialog open={id !== null} onClose={close} wide title={a?.title ?? "Anomalie"}>
      {detail.isError ? <ErrorState error={detail.error} onRetry={() => void detail.refetch()} /> : !a ? <Skeleton className="h-40" /> : (
        <div className="flex max-h-[70vh] flex-col gap-4 overflow-y-auto pr-1" data-testid="anomaly-detail">
          <div className="flex flex-wrap items-center gap-2">
            <MetaBadge map={SEVERITY} value={a.severity} /><MetaBadge map={QUALIFICATION} value={a.qualification} /><MetaBadge map={STATE} value={a.status} />
            <span className="text-xs text-muted-foreground">{CATEGORY[a.category] ?? a.category} · {ORIGIN[a.origin] ?? a.origin}{a.assignee ? ` · affectée à ${a.assignee}` : ""}</span>
          </div>
          <p className="text-sm">{a.message}</p>
          {values.length > 0 && (
            <dl className="grid gap-x-4 gap-y-1 rounded-lg border border-border bg-muted/40 p-3 text-sm sm:grid-cols-[8rem_1fr]">
              {values.map(([label, value]) => <div key={label} className="contents"><dt className="font-medium text-muted-foreground">{label}</dt><dd className="tabular break-words">{french(value)}</dd></div>)}
            </dl>
          )}
          <div className="flex flex-wrap gap-2">
            {(a.related_document_ids.length ? a.related_document_ids : a.document_id ? [a.document_id] : []).map((documentId) => (
              <Button key={documentId} asChild size="sm" variant="outline"><Link to={`/documents/${documentId}`}><ExternalLink className="h-4 w-4" aria-hidden />Document #{documentId}</Link></Button>
            ))}
            {a.run_id !== null && <Button asChild size="sm" variant="outline"><Link to={`/matching?run=${a.run_id}`}>Voir le rapprochement</Link></Button>}
          </div>
          {manage && (
            <section aria-label="Actions" className="flex flex-col gap-3 rounded-lg border border-border p-3">
              {active && (
                <Field label="Responsable">{(p) => <Select {...p} value={a.assignee ?? ""} disabled={action.isPending} onChange={(e) => send("assign", e.target.value || null)}><option value="">Non affectée</option>{(assignees.data?.items ?? []).map((u) => <option key={u} value={u}>{u}</option>)}</Select>}</Field>
              )}
              <Field label="Justification" hint={`Obligatoire (${MIN_REASON} caractères au moins) pour résoudre, rejeter, rouvrir ou commenter.`}>
                {(p) => <Textarea {...p} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />}
              </Field>
              <div className="flex flex-wrap gap-2">
                {a.status === "open" && <Button size="sm" disabled={action.isPending} onClick={() => send("start")} data-testid="start-anomaly">Prendre en charge</Button>}
                {active && <Button size="sm" disabled={!explained || !mayDecide || action.isPending} onClick={() => send("resolve")} data-testid="resolve-anomaly">Résoudre</Button>}
                {active && <Button size="sm" variant="outline" disabled={!explained || !mayDecide || action.isPending} onClick={() => send("reject")} data-testid="reject-anomaly">Rejeter (fausse alerte)</Button>}
                {!active && <Button size="sm" variant="outline" disabled={!explained || action.isPending} onClick={() => send("reopen")}>Rouvrir</Button>}
                <Button size="sm" variant="ghost" disabled={!explained || action.isPending} onClick={() => send("comment")}>Commenter</Button>
              </div>
              {active && !mayDecide && <p className="text-xs text-muted-foreground">Anomalie sensible : la résolution et le rejet sont réservés au rôle « validateur ».</p>}
              {action.isError && <Alert tone="danger" title="Action refusée">{action.error.message}</Alert>}
              <p className="text-xs text-muted-foreground">Fermer une anomalie ne modifie aucune valeur et ne lève aucun contrôle d'approbation.</p>
            </section>
          )}
          <section aria-label="Historique">
            <h3 className="mb-1 text-sm font-semibold">Historique</h3>
            <ul className="flex flex-col gap-1 text-sm" aria-label="Historique de l'anomalie">
              {a.events.map((e, i) => <li key={i}>{formatDateTime(e.at)} · {EVENT[e.action] ?? e.action}{e.actor ? ` par ${e.actor}` : ""}{e.action === "assigned" ? ` : ${(e.detail?.assignee as string | null) ?? "personne"}` : ""}{e.reason ? ` — ${e.reason}` : ""}</li>)}
            </ul>
          </section>
        </div>
      )}
    </Dialog>
  );
}
