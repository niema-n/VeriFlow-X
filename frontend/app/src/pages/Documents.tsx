import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Download, FileSearch } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { ValidationBadge } from "@/components/status";
import { BulkBar } from "@/features/BulkBar";
import { UploadPanel } from "@/features/UploadPanel";
import { isUnconfirmed, supplierDiverges } from "@/lib/supplier";
import { FILTER_NAMES, openAnomalies, type DocumentFilters } from "@/lib/documentFilters";
import type { DocumentSearch } from "@/lib/schemas";
import { useAuth } from "@/lib/auth";
import { TreatmentsPanel } from "@/features/TreatmentsPanel";
import { documentTypeLabel } from "@/lib/labels";
import { downloadDocument, useDocumentFacets, useDocumentSearch } from "@/lib/queries";
import { formatAmount } from "@/lib/money";
import { downloadBlob, formatDateTime } from "@/lib/utils";

const PAGE_SIZES = [10, 25, 50];
type Row = { doc: DocumentSearch["items"][number]["document"]; inv?: NonNullable<DocumentSearch["items"][number]["invoice"]>; anomalies?: number };

function filenameFrom(headers: Headers, fallback: string) {
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(headers.get("Content-Disposition") ?? "");
  return match ? decodeURIComponent(match[1]) : fallback;
}

/** Total retenu ; à défaut, le total imprimé qui a été lu mais non retenu, signalé comme tel. Rien n'est corrigé. */
function TotalCell({ inv }: { inv: Row["inv"] }) {
  if (!inv) return <>—</>;
  const printed = inv.provenance.unvalidated_total;
  if (inv.fields.total_ttc !== null || !printed) return <>{formatAmount(inv.fields.total_ttc, inv.fields.currency)}</>;
  const inconsistent = inv.provenance.amounts_consistent === false || [...openAnomalies(inv), ...(inv.accepted_anomalies ?? []).map((a) => a.message)].some((m) => m.includes("HT + TVA"));
  return (
    <span className="inline-flex flex-col items-end gap-1" data-testid="unvalidated-total" title="Montant imprimé sur le document, non retenu : à vérifier">
      <span className="italic text-muted-foreground">{formatAmount(printed, inv.fields.currency)}</span>
      <Badge className="whitespace-nowrap" tone={inconsistent ? "danger" : "warning"}>{inconsistent ? "Imprimé, incohérent" : "Imprimé, non validé"}</Badge>
    </span>
  );
}

export function Documents() {
  const { can } = useAuth();
  const { notify } = useToast();
  const [params, setParams] = useSearchParams();
  const filters = Object.fromEntries(FILTER_NAMES.map((name) => [name, params.get(name) ?? ""])) as unknown as DocumentFilters;
  const { q, type, status, review, from, to, supplier, currency, source, engine, anomalies } = filters;
  const active = FILTER_NAMES.some((name) => filters[name]);
  const sort = params.get("sort") ?? "recent";
  const size = PAGE_SIZES.includes(Number(params.get("size"))) ? Number(params.get("size")) : 10;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  };

  // Filtres, tri et pagination sont exécutés par la base : seule la page demandée arrive dans le navigateur.
  const query = new URLSearchParams({ sort, page: String(page), size: String(size), offset_minutes: String(new Date().getTimezoneOffset()) });
  for (const name of FILTER_NAMES) if (filters[name]) query.set(name, filters[name]);
  query.set("facets", "false");
  const list = useDocumentSearch(query.toString());
  const facets = useDocumentFacets().data;
  const data = list.data;
  const visible = (data?.items ?? []).map((item) => ({ doc: item.document, inv: item.invoice ?? undefined, anomalies: item.open_anomaly_count ?? 0 }));
  const total = data?.total ?? 0;
  const current = data?.page ?? page;
  const pages = Math.max(1, Math.ceil(total / size));
  const suppliers = facets?.options?.suppliers ?? [];
  const currencies = facets?.options?.currencies ?? [];
  const engines = facets?.options?.engines ?? [];
  const summary: [string, number, Record<string, string>][] = [
    ["documents", facets?.summary?.documents ?? 0, {}],
    ["à corriger", facets?.summary?.to_correct ?? 0, { status: "pending", review: "1" }],
    ["à approuver", facets?.summary?.to_approve ?? 0, { status: "pending", review: "0" }],
    ["avec anomalie", facets?.summary?.with_anomaly ?? 0, { anomalies: "1" }],
  ];
  // la sélection survit au changement de page : les lignes choisies sont mémorisées
  const [picked, setPicked] = useState<Map<number, Row>>(new Map());
  const selected = [...picked.values()].map((row) => visible.find((v) => v.doc.id === row.doc.id) ?? row);
  const allVisible = visible.length > 0 && visible.every((r) => picked.has(r.doc.id));
  const toggle = (rows: Row[], on: boolean) => setPicked((previous) => {
    const next = new Map(previous);
    for (const row of rows) { if (on) next.set(row.doc.id, row); else next.delete(row.doc.id); }
    return next;
  });

  const download = async (id: number) => {
    try {
      const { blob, headers } = await downloadDocument(id);
      downloadBlob(blob, filenameFrom(headers, `document-${id}`));
    } catch (e) {
      notify({ tone: "danger", title: "Téléchargement impossible", description: e instanceof Error ? e.message : "Erreur inconnue" });
    }
  };

  return (
    <>
      <div className="mb-4 rounded-2xl border border-border bg-gradient-to-r from-primary/10 via-card to-accent/10 p-5">
        <h1 className="text-2xl font-bold tracking-tight">Documents</h1>
        <p className="mt-1 text-sm text-muted-foreground">Importez, retrouvez et ouvrez vos documents. « En attente de revue » signifie qu'aucun humain n'a encore décidé.</p>
        <ul className="mt-3 flex flex-wrap gap-2" aria-label="Résumé">{summary.map(([label, count, patch]) => (
          <li key={label}><button type="button" className="cursor-pointer rounded-full border border-border bg-card px-3 py-1 text-sm hover:border-primary/60" onClick={() => setParams(patch, { replace: true })}><strong className="tabular">{facets ? count : "…"}</strong> {label}</button></li>
        ))}</ul>
      </div>
      {/* hauteurs indépendantes : l'historique, replié et borné, ne crée pas de vide sous l'import */}
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        {can("documents:write") ? <UploadPanel /> : <Alert tone="info" title="Import réservé aux opérateurs">Votre rôle consulte les documents ; l'import et la capture relèvent du rôle opérateur.</Alert>}
        <TreatmentsPanel />
      </div>
      <section aria-label="Liste des documents" className="mt-4">
        <Card className="mb-3 rounded-2xl">
          <CardContent className="flex flex-col gap-3 pt-5">
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-56 flex-1"><label htmlFor="q" className="mb-1 block text-xs font-semibold">Recherche</label><Input id="q" type="search" value={q} onChange={(e) => set({ q: e.target.value })} placeholder="N° de document, facture, fournisseur…" /></div>
              <div className="w-full sm:w-56"><label htmlFor="sort" className="mb-1 block text-xs font-semibold">Tri</label><Select id="sort" className="w-full" value={sort} onChange={(e) => set({ sort: e.target.value === "recent" ? null : e.target.value })}><option value="recent">Plus récents</option><option value="oldest">Plus anciens</option><option value="supplier">Fournisseur (A-Z)</option><option value="total">Total TTC décroissant</option><option value="anomalies">Plus d'anomalies</option></Select></div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5" data-testid="filters">
            <div className="min-w-0"><label htmlFor="type" className="mb-1 block text-xs font-semibold">Type</label><Select id="type" className="w-full" value={type} onChange={(e) => set({ type: e.target.value })}><option value="">Tous</option><option value="invoice">Factures</option><option value="purchase_order">Bons de commande</option><option value="delivery_note">Bons de livraison</option></Select></div>
            <div className="min-w-0"><label htmlFor="status" className="mb-1 block text-xs font-semibold">Validation</label><Select id="status" className="w-full" value={status} onChange={(e) => set({ status: e.target.value })}><option value="">Toutes</option><option value="pending">En attente</option><option value="approved">Approuvées</option><option value="rejected">Rejetées</option></Select></div>
            <div className="min-w-0"><label htmlFor="supplier" className="mb-1 block text-xs font-semibold">Fournisseur saisi</label><Select id="supplier" className="w-full" value={supplier} onChange={(e) => set({ supplier: e.target.value })}><option value="">Tous</option>{suppliers.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
            <div className="min-w-0"><label htmlFor="currency" className="mb-1 block text-xs font-semibold">Devise</label><Select id="currency" className="w-full" value={currency} onChange={(e) => set({ currency: e.target.value })}><option value="">Toutes</option>{currencies.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
            <div className="min-w-0"><label htmlFor="anomalies" className="mb-1 block text-xs font-semibold">Anomalies</label><Select id="anomalies" className="w-full" value={anomalies} onChange={(e) => set({ anomalies: e.target.value })}><option value="">Toutes</option><option value="1">Avec anomalie</option><option value="0">Sans anomalie</option></Select></div>
            <div className="min-w-0"><label htmlFor="from" className="mb-1 block text-xs font-semibold">Importé du</label><Input id="from" type="date" value={from} onChange={(e) => set({ from: e.target.value })} /></div>
            <div className="min-w-0"><label htmlFor="to" className="mb-1 block text-xs font-semibold">au</label><Input id="to" type="date" value={to} onChange={(e) => set({ to: e.target.value })} /></div>
            <div className="min-w-0"><label htmlFor="source" className="mb-1 block text-xs font-semibold">Source du texte</label><Select id="source" className="w-full" value={source} onChange={(e) => set({ source: e.target.value })}><option value="">Toutes</option><option value="native">Texte natif</option><option value="ocr">OCR</option><option value="mixed">Mixte</option></Select></div>
            <div className="min-w-0"><label htmlFor="engine" className="mb-1 block text-xs font-semibold">Moteur OCR</label><Select id="engine" className="w-full" value={engine} onChange={(e) => set({ engine: e.target.value })}><option value="">Tous</option>{engines.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
            <label className="flex h-10 cursor-pointer items-center gap-2 self-end text-sm font-medium"><input type="checkbox" checked={review === "1"} onChange={(e) => set({ review: e.target.checked ? "1" : null })} /> À revoir uniquement</label>
            </div>
            {active && <div><Button variant="outline" size="sm" onClick={() => setParams({}, { replace: true })}>Réinitialiser</Button></div>}
          </CardContent>
        </Card>
        <BulkBar selected={selected} onClear={() => setPicked(new Map())} />
        {list.isError ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> : !data ? <Skeleton className="h-48" /> : total === 0 ? (
          <EmptyState icon={<FileSearch className="h-8 w-8" />} title={!active ? "Aucun document" : "Aucun résultat"}>{!active ? "Importez un premier document avec le panneau ci-dessus." : "Aucun document ne correspond aux filtres."}</EmptyState>
        ) : (
          <Card>
            <Table aria-label="Documents">
              <THead><TR><TH><input type="checkbox" aria-label="Sélectionner la page" checked={allVisible} onChange={(e) => toggle(visible, e.target.checked)} /></TH><TH>N°</TH><TH>Type</TH><TH>Fournisseur</TH><TH>N° de facture</TH><TH className="text-right">Total TTC</TH><TH>Validation</TH><TH>Importé</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
              <TBody>
                {visible.map(({ doc, inv, anomalies }) => (
                  <TR key={doc.id} data-testid="document-row">
                    <TD><input type="checkbox" aria-label={`Sélectionner le document ${doc.id}`} checked={picked.has(doc.id)} onChange={(e) => toggle([{ doc, inv }], e.target.checked)} /></TD>
                    <TD className="tabular font-medium"><Link className="text-primary hover:underline" to={`/documents/${doc.id}`}>#{doc.id}</Link></TD>
                    <TD>{documentTypeLabel(doc.document_type)}</TD>
                    <TD>{isUnconfirmed(doc.supplier)
                      ? (inv?.validation.supplier_confirmed && inv.fields.supplier ? inv.fields.supplier : <><Badge tone="warning">À confirmer</Badge>{inv?.fields.supplier && <span className="block text-xs text-muted-foreground">Lu : {inv.fields.supplier}</span>}</>)
                      : <>{doc.supplier}{!inv?.validation.supplier_confirmed && supplierDiverges(doc.supplier, inv?.fields.supplier) && <Badge tone="warning">Lu : {inv?.fields.supplier}</Badge>}</>}</TD>
                    <TD>{inv?.fields.invoice_number ?? <span className="text-muted-foreground">—</span>}</TD>
                    <TD className="tabular text-right"><TotalCell inv={inv} /></TD>
                    <TD>{inv ? <div className="flex flex-wrap items-center gap-1"><ValidationBadge status={inv.validation.status} />{inv.validation.requires_review && <Badge tone="warning">À revoir</Badge>}{!!anomalies && <Badge tone="danger">{anomalies} anomalie(s)</Badge>}</div> : <span className="flex flex-wrap items-center gap-1 text-muted-foreground">{doc.document_type === "invoice" ? "Non analysée" : "Sans objet"}{!!anomalies && <Badge tone="danger">{anomalies} anomalie(s)</Badge>}</span>}</TD>
                    <TD className="text-xs text-muted-foreground">{formatDateTime(doc.created_at)}</TD>
                    <TD><div className="flex justify-end gap-1"><Button asChild size="sm" variant="outline"><Link to={`/documents/${doc.id}`}>Ouvrir</Link></Button><Button size="icon" variant="ghost" aria-label={`Télécharger l'original du document ${doc.id}`} title="Télécharger l'original" onClick={() => void download(doc.id)}><Download className="h-4 w-4" /></Button></div></TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border p-3 text-sm">
              <span className="text-muted-foreground" aria-live="polite">{total} document(s) · page {current}/{pages}</span>
              <div className="flex items-center gap-2">
                <label htmlFor="size" className="text-muted-foreground">Par page</label>
                <Select id="size" className="h-8 w-20" value={size} onChange={(e) => set({ size: e.target.value })}>{PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}</Select>
                <Button size="sm" variant="outline" disabled={current <= 1} onClick={() => set({ page: String(current - 1) })}>Précédent</Button>
                <Button size="sm" variant="outline" disabled={current >= pages} onClick={() => set({ page: String(current + 1) })}>Suivant</Button>
              </div>
            </div>
          </Card>
        )}
      </section>
    </>
  );
}
