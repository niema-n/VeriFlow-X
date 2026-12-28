import { useState } from "react";
import { History as HistoryIcon } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useAuth } from "@/lib/auth";
import { useMatchingDecision, useMatchingRun, useMatchingRuns } from "@/lib/queries";
import type { MatchingRunSummary } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";
import { ResultView } from "./ResultView";
import { DECISIONS, DOSSIER, DecisionBadge, StatusBadge } from "./status";

const SIZE = 20;
const MIN_REASON = 10;

function Decision({ run }: { run: MatchingRunSummary }) {
  const { can } = useAuth();
  const decision = useMatchingDecision();
  const [reason, setReason] = useState("");
  if (!run.latest) return <Alert tone="info">Version antérieure : seul le rapprochement le plus récent d'une facture peut être décidé.</Alert>;
  if (run.decision === "cancelled") return <Alert tone="info">Rapprochement annulé. Relancez-le pour le traiter à nouveau.</Alert>;
  if (!can("matching:decide")) return <Alert tone="info">La validation et le rejet sont réservés au rôle « validateur ».</Alert>;
  const derogation = run.status !== "consistent";
  const explained = reason.trim().length >= MIN_REASON;
  const approvable = run.status !== "blocked" && run.status !== "not_matchable";
  const send = (action: "approve" | "reject" | "cancel") => decision.mutate({ runId: run.run_id, action, reason: reason.trim(), expected_version: run.version }, { onSuccess: () => setReason("") });
  return (
    <Card>
      <CardHeader><CardTitle>Décision</CardTitle></CardHeader>
      <CardContent className="flex flex-col gap-3">
        <Field label="Justification" hint={derogation ? `Obligatoire (${MIN_REASON} caractères au moins) : le dossier n'est pas entièrement cohérent.` : "Obligatoire pour un rejet ou une annulation."}>
          {(p) => <Textarea {...p} value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <div className="flex flex-wrap gap-2">
          {run.decision === null && <Button disabled={decision.isPending || !approvable || (derogation && !explained)} onClick={() => send("approve")} data-testid="approve-matching">{derogation ? "Valider par dérogation" : "Valider"}</Button>}
          {run.decision === null && <Button variant="outline" disabled={decision.isPending || !explained} onClick={() => send("reject")} data-testid="reject-matching">Rejeter</Button>}
          <Button variant="ghost" disabled={decision.isPending || !explained} onClick={() => send("cancel")} data-testid="cancel-matching">Annuler</Button>
        </div>
        {!approvable && <p className="text-xs text-muted-foreground">Un rapprochement bloqué ou impossible ne peut pas être validé.</p>}
        {decision.isError && <Alert tone="danger" title="Décision refusée">{decision.error.message}</Alert>}
        <p className="text-xs text-muted-foreground">Cette décision porte sur le rapprochement : elle n'approuve ni la facture ni un paiement.</p>
      </CardContent>
    </Card>
  );
}

function Detail({ runId, onSelect }: { runId: number; onSelect: (id: number) => void }) {
  const detail = useMatchingRun(runId);
  if (detail.isError) return <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />;
  if (!detail.data) return <Skeleton className="h-40" />;
  const run = detail.data;
  return (
    <section aria-label={`Rapprochement ${run.run_id}`} className="flex min-w-0 flex-col gap-4" data-testid="matching-detail">
      <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">Rapprochement de la facture #{run.invoice_document_id}<DecisionBadge decision={run.decision} /></h2>
      {run.decision && <Alert tone="info">{DECISIONS[run.decision]?.label} par {run.decided_by ?? "mode local"} le {formatDateTime(run.decided_at)}{run.decision_reason ? ` : ${run.decision_reason}` : ""}</Alert>}
      <Decision run={run} />
      {run.result ? <ResultView result={run.result} /> : <Alert tone="warning">Enregistrement antérieur à la conservation du détail : relancez le rapprochement pour l'obtenir.</Alert>}
      <Card>
        <CardHeader><CardTitle>Traçabilité</CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-2 text-sm">
          <ul className="flex flex-col gap-1" aria-label="Historique des décisions">
            <li>{formatDateTime(run.created_at)} · calculé et enregistré par {run.actor ?? "mode local"}{run.origin === "batch" ? " (traitement par lots)" : ""}</li>
            {run.events.map((e, i) => <li key={i}>{formatDateTime(e.at)} · {DECISIONS[e.action]?.label ?? e.action} par {e.actor ?? "mode local"}{e.derogation ? " (dérogation)" : ""}{e.reason ? ` : ${e.reason}` : ""}</li>)}
          </ul>
          {run.history.length > 1 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-muted-foreground">Versions de cette facture :</span>
              {run.history.map((h) => <Button key={h.run_id} size="sm" variant={h.run_id === run.run_id ? "default" : "outline"} onClick={() => onSelect(h.run_id)}>{formatDateTime(h.created_at)}</Button>)}
            </div>
          )}
        </CardContent>
      </Card>
    </section>
  );
}

export function History({ selected, onSelect }: { selected: number | null; onSelect: (id: number | null) => void }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [decision, setDecision] = useState("");
  const [sort, setSort] = useState("recent");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ q, status, decision, sort, page: String(page), size: String(SIZE) }).toString();
  const runs = useMatchingRuns(query);
  const filter = (set: (v: string) => void) => (value: string) => { set(value); setPage(1); };
  const pages = runs.data ? Math.max(1, Math.ceil(runs.data.total / SIZE)) : 1;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Recherche" className="min-w-56 flex-1">{(p) => <Input {...p} type="search" value={q} maxLength={100} placeholder="Fournisseur, n° de facture ou #document" onChange={(e) => filter(setQ)(e.target.value)} />}</Field>
        <Field label="Résultat">{(p) => <Select {...p} value={status} onChange={(e) => filter(setStatus)(e.target.value)}><option value="">Tous</option>{Object.entries(DOSSIER).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select>}</Field>
        <Field label="Décision">{(p) => <Select {...p} value={decision} onChange={(e) => filter(setDecision)(e.target.value)}><option value="">Toutes</option><option value="pending">En attente</option>{Object.entries(DECISIONS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select>}</Field>
        <Field label="Tri">{(p) => <Select {...p} value={sort} onChange={(e) => filter(setSort)(e.target.value)}><option value="recent">Plus récents</option><option value="oldest">Plus anciens</option><option value="score">Rattachement le moins fiable</option><option value="supplier">Fournisseur</option><option value="status">Résultat</option></Select>}</Field>
      </div>
      {runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} /> : !runs.data ? <Skeleton className="h-40" /> : runs.data.total === 0 ? (
        <EmptyState icon={<HistoryIcon className="h-8 w-8" />} title="Aucun rapprochement">Aucun rapprochement enregistré ne correspond.</EmptyState>
      ) : (
        <Card>
          <Table aria-label="Historique des rapprochements">
            <THead><TR><TH>Facture</TH><TH>Fournisseur</TH><TH>Résultat</TH><TH className="text-right">Rattachement</TH><TH className="text-right">Lignes conformes</TH><TH>Décision</TH><TH>Date</TH><TH /></TR></THead>
            <TBody>{runs.data.items.map((r) => (
              <TR key={r.run_id} data-testid="matching-run-row" className={r.run_id === selected ? "bg-muted" : ""}>
                <TD className="font-medium">#{r.invoice_document_id}{r.invoice_number ? ` · ${r.invoice_number}` : ""}</TD>
                <TD>{r.supplier ?? "—"}</TD><TD><StatusBadge status={r.status} /></TD>
                <TD className="tabular text-right">{r.score ?? "—"}</TD><TD className="tabular text-right">{r.lines_matched}/{r.lines_total}</TD>
                <TD><DecisionBadge decision={r.decision} /></TD><TD className="whitespace-nowrap">{formatDateTime(r.created_at)}</TD>
                <TD><Button size="sm" variant="outline" onClick={() => onSelect(r.run_id)} aria-label={`Consulter le rapprochement de la facture ${r.invoice_document_id}`}>Consulter</Button></TD>
              </TR>
            ))}</TBody>
          </Table>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border p-3 text-sm">
            <span className="text-muted-foreground">{runs.data.total} rapprochement(s) · page {page} sur {pages}</span>
            <span className="flex gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Précédent</Button>
              <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Suivant</Button>
            </span>
          </div>
        </Card>
      )}
      {selected !== null && <Detail key={selected} runId={selected} onSelect={onSelect} />}
    </div>
  );
}
