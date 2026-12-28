import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Trash2 } from "lucide-react";
import { Link } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, Progress, Skeleton } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { JobBadge } from "@/components/status";
import { forgetBatch, listTrackedBatches, type TrackedBatch } from "@/lib/batches";
import { useBatch, useBatchItems, useBatchList, useRecentBatches, useRetry, useRetryAll } from "@/lib/queries";
import { useAuth } from "@/lib/auth";
import { toCsv } from "@/lib/csv";
import { downloadBlob } from "@/lib/utils";
import { formatDateTime } from "@/lib/utils";

export function useTrackedBatches(): TrackedBatch[] {
  const [batches, setBatches] = useState(listTrackedBatches);
  useEffect(() => {
    const refresh = () => setBatches(listTrackedBatches());
    window.addEventListener("veriflow:batches", refresh);
    window.addEventListener("storage", refresh);
    return () => { window.removeEventListener("veriflow:batches", refresh); window.removeEventListener("storage", refresh); };
  }, []);
  return batches;
}

/** Lots connus du serveur (autres navigateurs, sessions précédentes) et relance groupée de leurs échecs. */
export function ServerBatches({ known }: { known: string[] }) {
  const [serverPage, setServerPage] = useState(0);
  const recent = useRecentBatches(5, serverPage * 5);
  const others = (recent.data?.batches ?? []).filter((b) => !known.includes(b.id));
  const all = useBatchList((recent.data?.batches ?? []).map((b) => b.id));
  const retry = useRetryAll();
  const { can } = useAuth();
  const failed = all.flatMap((q) => (q.data && q.data.counts.failed > 0 && q.data.job_count > 0 ? [q.data.id] : []));
  return (
    <section aria-label="Lots reçus par le serveur" className="mt-6 flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-base font-semibold">Autres lots sur cette page ({others.length})</h2>
        {can("documents:write") && <Button size="sm" variant="outline" disabled={failed.length === 0 || retry.isPending} onClick={() => retry.mutate(failed)}>Relancer tous les échecs ({failed.length} lot(s))</Button>}
      </div>
      <ul className="flex flex-col gap-2">{others.map((b) => <BatchRow key={b.id} detailed forgettable={false} tracked={{ id: b.id, total: b.total, submittedAt: b.created_at, label: b.label || "Lot" }} />)}</ul>
      {recent.isError && <ErrorState error={recent.error} />}
      {retry.isError && <ErrorState error={retry.error} />}
      <div className="flex gap-2"><Button disabled={!serverPage} onClick={()=>setServerPage(p=>p-1)}>Lots précédents</Button><Button disabled={(recent.data?.batches.length??0)<5} onClick={()=>setServerPage(p=>p+1)}>Lots suivants</Button></div>
    </section>
  );
}

/** Compteur d'ensemble d'un import réparti en plusieurs lots. */
export function BatchesProgress({ ids }: { ids: string[] }) {
  const batches = useBatchList(ids);
  if (ids.length === 0) return null;
  const sum = (pick: (b: NonNullable<(typeof batches)[number]["data"]>) => number) => batches.reduce((n, q) => n + (q.data ? pick(q.data) : 0), 0);
  const done = sum((b) => b.counts.succeeded + b.counts.failed);
  const total = sum((b) => b.total);
  const rejected = sum((b) => b.rejected_count ?? 0);
  const failed = sum((b) => b.counts.failed);
  return (
    <div className="flex flex-col gap-1" data-testid="import-progress" aria-live="polite">
      <Progress value={done} max={Math.max(total, 1)} label="Progression de l'import" />
      <span className="tabular text-xs text-muted-foreground">{done}/{total} fichier(s) traité(s) sur {ids.length} lot(s){failed ? ` · ${failed} en échec` : ""}{rejected ? ` · ${rejected} refusé(s)` : ""}</span>
    </div>
  );
}

export function BatchRow({ tracked, detailed = false, forgettable = true }: { tracked: TrackedBatch; detailed?: boolean; forgettable?: boolean }) {
  const batch = useBatch(tracked.id);
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const items = useBatchItems(tracked.id, detailed && open, offset);
  const retry = useRetry(tracked.id);
  const { can } = useAuth();
  if (batch.isLoading) return <Skeleton className="h-16" />;
  if (batch.isError || !batch.data) return <ErrorState error={batch.error} onRetry={() => void batch.refetch()} title={`Lot ${tracked.label}`} />;
  const data = batch.data;
  const done = data.counts.succeeded + data.counts.failed;
  return (
    <li className="rounded-lg border border-border p-3" data-testid="batch-row">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{tracked.label}</p>
          <p className="text-xs text-muted-foreground">Soumis {formatDateTime(tracked.submittedAt)} · {data.total} fichier(s)</p>
        </div>
        <div className="flex items-center gap-2">
          <JobBadge status={data.status} />
          {detailed && <Button size="icon" variant="ghost" aria-expanded={open} aria-label={open ? "Masquer le détail du lot" : "Afficher le détail du lot"} onClick={() => setOpen((v) => !v)}>{open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}</Button>}
          {detailed && forgettable && <Button size="icon" variant="ghost" aria-label="Ne plus suivre ce lot" title="Ne plus suivre (n'efface aucun document)" onClick={() => forgetBatch(tracked.id)}><Trash2 className="h-4 w-4" /></Button>}
        </div>
      </div>
      <div className="mt-2 flex items-center gap-3">
        <div className="flex-1"><Progress value={done} max={Math.max(data.total, 1)} label={`Progression du lot ${tracked.label}`} /></div>
        <span className="tabular text-xs text-muted-foreground">{done}/{data.total} traités{data.counts.failed ? ` · ${data.counts.failed} en échec` : ""}</span>
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        {data.counts.failed > 0 && data.job_count > 0 && can("documents:write") && <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate(null)}>Relancer les échecs du lot</Button>}
        {detailed && open && items.data && <Button size="sm" variant="ghost" onClick={() => downloadBlob(toCsv([["position", "fichier", "etat", "tentatives", "document", "erreur"], ...items.data!.items.map((i) => [i.position, i.name, i.status, i.attempts, i.document_id, i.error])]), "bilan-page-lot.csv")}>Exporter cette page (CSV)</Button>}
      </div>
      {retry.isError && <ErrorState error={retry.error} />}
      {detailed && open && (
        <div className="mt-3">
          {items.isLoading && <Skeleton className="h-10" />}
          {items.isError && <ErrorState error={items.error} />}
          {items.data && (
            <>
            <div className="flex gap-2"><Button disabled={!offset} onClick={()=>setOffset(n=>n-100)}>Éléments précédents</Button><span>{offset+1}–{Math.min(offset+100,items.data.total)} / {items.data.total}</span><Button disabled={offset+100>=items.data.total} onClick={()=>setOffset(n=>n+100)}>Éléments suivants</Button></div>
            <Table>
              <THead><TR><TH>#</TH><TH>Fichier</TH><TH>État</TH><TH>Tentatives</TH><TH>Document</TH></TR></THead>
              <TBody>
                {items.data.items.map((it) => (
                  <TR key={it.position}>
                    <TD className="tabular">{it.position}</TD><TD>{it.name}{it.error && <span className="block text-xs text-danger"><strong>{it.job_id === null ? "Refusé à la réception (sécurité ou format)" : "Échec technique du traitement"} :</strong> {it.error}</span>}</TD>
                    <TD><JobBadge status={it.status} />{it.status === "failed" && it.job_id !== null && can("documents:write") && <Button size="sm" variant="ghost" aria-label={`Relancer ${it.name}`} onClick={() => retry.mutate([it.position])}>Relancer</Button>}{it.status === "succeeded" && typeof (it.result as { requires_review?: unknown } | null | undefined)?.requires_review === "boolean" && <Badge tone={(it.result as { requires_review?: boolean }).requires_review ? "warning" : "success"}>{(it.result as { requires_review?: boolean }).requires_review ? "Extraction à revoir" : "Extraction sans alerte"}</Badge>}</TD><TD className="tabular">{it.attempts}</TD>
                    <TD>{it.document_id ? <Link className="text-primary underline" to={`/documents/${it.document_id}`}>#{it.document_id}{it.duplicate_of ? " (doublon)" : ""}</Link> : "—"}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            </>
          )}
        </div>
      )}
    </li>
  );
}
