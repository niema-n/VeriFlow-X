import { useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Input, Select, Textarea } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/status";
import { AnomalyDetail, MIN_REASON } from "@/features/anomalies/Detail";
import { CATEGORY, MetaBadge, ORIGIN, QUALIFICATION, SEVERITY, STATE } from "@/features/anomalies/meta";
import { readScope } from "@/lib/anomalyScope";
import { useAuth } from "@/lib/auth";
import { documentTypeLabel, textSourceLabel, validationLabel } from "@/lib/labels";
import { useAnomalies, useAnomalyBulk, useAssignees } from "@/lib/queries";
import { cn } from "@/lib/utils";

const SIZE = 20;
const FILTERS = ["q", "severity", "kind", "state", "origin", "qualification", "assignee", "sort"] as const;
const CLEARED = Object.fromEntries(FILTERS.map((f) => [f, ""]));

function Indicator({ label, value, tone, active, onClick }: { label: string; value: number | undefined; tone?: string; active?: boolean; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active} className={cn("cursor-pointer rounded-xl border border-border bg-card p-4 text-left shadow-sm transition hover:border-primary", active && "border-primary ring-1 ring-primary")}>
      <span className="block text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</span>
      <span className={cn("tabular mt-1 block text-3xl font-semibold", value ? tone : "")}>{value ?? "—"}</span>
    </button>
  );
}

export function Anomalies() {
  const { can } = useAuth();
  const manage = can("anomalies:manage");
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState<number[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const bulk = useAnomalyBulk();
  const assignees = useAssignees(manage);
  const value = (name: string) => params.get(name) ?? "";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [name, v] of Object.entries({ page: "", ...changes })) { if (v) next.set(name, v); else next.delete(name); }
    setSelected([]); bulk.reset();
    setParams(next, { replace: true });
  };
  const search = params.toString();
  const scope = useMemo(() => readScope(new URLSearchParams(search)), [search]);
  const query = new URLSearchParams({ ...scope, ...Object.fromEntries(FILTERS.map((f) => [f, params.get(f) ?? ""]).filter(([, v]) => v)), page: String(page), size: String(SIZE), offset_minutes: String(new Date().getTimezoneOffset()) }).toString();
  const list = useAnomalies(query);
  const stats = list.data?.stats;
  const scopeText = [scope.from && `depuis le ${scope.from}`, scope.to && `jusqu'au ${scope.to}`, scope.supplier && `fournisseur ${scope.supplier}`,
    scope.type && documentTypeLabel(scope.type), scope.currency, scope.status && validationLabel(scope.status), scope.source && textSourceLabel(scope.source)].filter(Boolean).join(" · ");
  const items = list.data?.items ?? [];
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / SIZE)) : 1;
  const filtered = FILTERS.some((f) => f !== "sort" && params.get(f));
  const send = (action: string, assignee?: string | null) => bulk.mutate(
    { ids: selected, action, reason: reason.trim(), ...(assignee !== undefined ? { assignee } : {}) },
    { onSuccess: () => { setSelected([]); setReason(""); } },
  );
  const options = (entries: [string, string][]) => entries.map(([k, l]) => <option key={k} value={k}>{l}</option>);
  const labels = (map: Record<string, { label: string }>) => Object.entries(map).map(([k, v]) => [k, v.label] as [string, string]);
  const filter = (id: string, label: string, name: string, children: ReactNode) => (
    <div><label htmlFor={id} className="mb-1 block text-sm font-medium">{label}</label><Select id={id} value={value(name)} onChange={(e) => set({ [name]: e.target.value })}>{children}</Select></div>
  );
  return (
    <>
      <PageHeader title="Centre des anomalies" description="Écarts relevés par la lecture des documents, les contrôles financiers, la détection des doublons et le rapprochement. Chaque anomalie est suivie jusqu'à sa résolution." />
      {scopeText && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-sm" data-testid="anomaly-scope">
          <span>Filtres du tableau de bord : {scopeText}</span>
          <Button variant="ghost" size="sm" onClick={() => set(Object.fromEntries(Object.keys(scope).map((k) => [k, ""])))}>Retirer</Button>
        </div>
      )}
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" data-testid="anomaly-indicators">
        <Indicator label="Ouvertes" value={stats && stats.open + stats.in_progress} tone="text-warning" active={!filtered} onClick={() => set(CLEARED)} />
        <Indicator label="Critiques" value={stats?.critical} tone="text-danger" active={value("severity") === "critical"} onClick={() => set({ ...CLEARED, severity: "critical" })} />
        <Indicator label="À examiner" value={stats?.to_review} active={value("qualification") === "to_review"} onClick={() => set({ ...CLEARED, qualification: "to_review" })} />
        <Indicator label="Groupes de doublons" value={stats?.duplicate_groups} active={value("kind") === "duplicate"} onClick={() => set({ ...CLEARED, kind: "duplicate" })} />
        <Indicator label="Résolues" value={stats?.resolved} tone="text-success" active={value("state") === "resolved"} onClick={() => set({ ...CLEARED, state: "resolved" })} />
      </div>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1"><label htmlFor="aq" className="mb-1 block text-sm font-medium">Recherche</label><Input id="aq" type="search" value={value("q")} maxLength={100} onChange={(e) => set({ q: e.target.value })} placeholder="Message, fournisseur ou #document" /></div>
        {filter("as", "Gravité", "severity", <><option value="">Toutes</option><option value="urgent">Critiques et élevées</option>{options(labels(SEVERITY))}</>)}
        {filter("ak", "Catégorie", "kind", <><option value="">Toutes</option>{options(Object.entries(CATEGORY))}</>)}
        {filter("ae", "Statut", "state", <><option value="">Ouvertes et en cours</option><option value="all">Tous</option>{options(labels(STATE))}</>)}
        {filter("ao", "Source", "origin", <><option value="">Toutes</option>{options(Object.entries(ORIGIN))}</>)}
        {filter("an", "Nature", "qualification", <><option value="">Toutes</option><option value="to_review">À examiner</option>{options(labels(QUALIFICATION))}</>)}
        {filter("ar", "Responsable", "assignee", <><option value="">Tous</option><option value="me">Moi</option><option value="none">Non affectée</option>{(assignees.data?.items ?? []).map((u) => <option key={u} value={u}>{u}</option>)}</>)}
        {filter("at", "Tri", "sort", <><option value="">Gravité</option><option value="recent">Plus récentes</option><option value="oldest">Plus anciennes</option><option value="document">Document</option></>)}
        {filtered && <Button variant="ghost" onClick={() => set(CLEARED)}>Réinitialiser</Button>}
      </div>
      {manage && selected.length > 0 && (
        <Card className="mb-3 flex flex-col gap-3 p-3">
          <p className="text-sm font-medium">{selected.length} anomalie(s) sélectionnée(s)</p>
          <label htmlFor="bulk-reason" className="text-sm">Justification commune (obligatoire pour résoudre ou rejeter)</label>
          <Textarea id="bulk-reason" value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" disabled={bulk.isPending} onClick={() => send("start")}>Prendre en charge</Button>
            <Select aria-label="Affecter la sélection" className="w-auto" value="" disabled={bulk.isPending} onChange={(e) => e.target.value && send("assign", e.target.value)}><option value="">Affecter à…</option>{(assignees.data?.items ?? []).map((u) => <option key={u} value={u}>{u}</option>)}</Select>
            <Button size="sm" disabled={bulk.isPending || reason.trim().length < MIN_REASON} onClick={() => send("resolve")} data-testid="bulk-resolve">Résoudre la sélection</Button>
            <Button size="sm" variant="outline" disabled={bulk.isPending || reason.trim().length < MIN_REASON} onClick={() => send("reject")}>Rejeter la sélection</Button>
          </div>
        </Card>
      )}
      {bulk.data && <Alert tone={bulk.data.refused ? "warning" : "success"} title={`${bulk.data.done} traitée(s), ${bulk.data.refused} refusée(s)`} className="mb-3">{bulk.data.results.filter((r) => !r.ok).map((r) => <p key={r.id}>{r.message}</p>)}</Alert>}
      {bulk.isError && <Alert tone="danger" title="Action impossible" className="mb-3">{bulk.error.message}</Alert>}
      {list.isError ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> : !list.data ? <Skeleton className="h-64" /> : items.length === 0 ? (
        <EmptyState icon={<ShieldCheck className="h-8 w-8" />} title={filtered || scopeText ? "Aucun résultat" : "Aucune anomalie"}>{filtered || scopeText ? "Aucune anomalie ne correspond aux filtres." : "Aucune anomalie n'est relevée sur les documents actuellement enregistrés."}</EmptyState>
      ) : (
        <Card>
          <Table aria-label="Anomalies" className="min-w-[52rem]">
            <THead><TR>
              {manage && <TH><input type="checkbox" aria-label="Tout sélectionner sur la page" checked={items.every((i) => selected.includes(i.id))} onChange={(e) => setSelected(e.target.checked ? items.map((i) => i.id) : [])} /></TH>}
              <TH>Gravité</TH><TH>Anomalie</TH><TH>Document</TH><TH>Catégorie</TH><TH>Statut</TH><TH>Responsable</TH><TH><span className="sr-only">Actions</span></TH>
            </TR></THead>
            <TBody>{items.map((a) => (
              <TR key={a.id} data-testid="anomaly-row">
                {manage && <TD><input type="checkbox" aria-label={`Sélectionner : ${a.title}`} checked={selected.includes(a.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, a.id] : selected.filter((x) => x !== a.id))} /></TD>}
                <TD><MetaBadge map={SEVERITY} value={a.severity} /></TD>
                <TD className="max-w-md"><span className="block font-medium">{a.title}</span><span className="block text-xs text-muted-foreground">{a.message}</span></TD>
                <TD className="whitespace-nowrap">{a.document_id !== null ? <Link className="text-primary underline" to={`/documents/${a.document_id}`}>#{a.document_id}</Link> : "—"}{a.related_document_ids.length > 1 && <span className="ml-1 text-xs text-muted-foreground">+{a.related_document_ids.length - 1}</span>}<span className="block text-xs text-muted-foreground">{a.supplier ?? ""}</span></TD>
                <TD className="text-sm">{CATEGORY[a.category] ?? a.category}<span className="block text-xs text-muted-foreground">{ORIGIN[a.origin] ?? a.origin}</span></TD>
                <TD><MetaBadge map={STATE} value={a.status} /></TD>
                <TD className="text-sm">{a.assignee ?? "—"}</TD>
                <TD><Button size="sm" variant="outline" onClick={() => setOpen(a.id)} aria-label={`Détail : ${a.title} (document ${a.document_id ?? "aucun"})`}>Détail</Button></TD>
              </TR>
            ))}</TBody>
          </Table>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border p-3 text-sm">
            <span className="text-muted-foreground">{list.data.total} anomalie(s) · page {page} sur {pages}</span>
            <span className="flex gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>Précédent</Button>
              <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>Suivant</Button>
            </span>
          </div>
        </Card>
      )}
      <AnomalyDetail id={open} onClose={() => setOpen(null)} />
    </>
  );
}
