import { useMemo, useState } from "react";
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
import { supplierDiverges } from "@/lib/supplier";
import { FILTER_NAMES, matchesFilters, openAnomalies, type DocumentFilters } from "@/lib/documentFilters";
import { useAuth } from "@/lib/auth";
import { BatchRow, ServerBatches, useTrackedBatches } from "@/features/batches";
import { documentTypeLabel } from "@/lib/labels";
import { downloadDocument, useDocuments, useExport } from "@/lib/queries";
import { formatAmount } from "@/lib/money";
import { downloadBlob, formatDateTime } from "@/lib/utils";

const PAGE_SIZES = [10, 25, 50];

function filenameFrom(headers: Headers, fallback: string) {
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(headers.get("Content-Disposition") ?? "");
  return match ? decodeURIComponent(match[1]) : fallback;
}

export function Documents() {
  const { can } = useAuth();
  const docs = useDocuments();
  const exp = useExport();
  const tracked = useTrackedBatches();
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

  const rows = useMemo(() => {
    const invoices = new Map((exp.data?.invoices ?? []).map((i) => [i.document_id, i]));
    return (docs.data ?? []).map((d) => ({ doc: d, inv: invoices.get(d.id) }));
  }, [docs.data, exp.data]);
  const key = JSON.stringify(filters);
  const filtered = useMemo(() => {
    const chosen = JSON.parse(key) as DocumentFilters;
    return rows
      .filter((row) => matchesFilters(row, chosen))
      .sort((a, b) => {
        const recent = b.doc.created_at.localeCompare(a.doc.created_at) || b.doc.id - a.doc.id;
        if (sort === "oldest") return -recent;
        if (sort === "supplier") return a.doc.supplier.localeCompare(b.doc.supplier, "fr") || recent;
        if (sort === "total") return Number(b.inv?.fields.total_ttc ?? -1) - Number(a.inv?.fields.total_ttc ?? -1) || recent;
        if (sort === "anomalies") return openAnomalies(b.inv).length - openAnomalies(a.inv).length || recent;
        return recent;
      });
  }, [rows, key, sort]);
  const distinct = (values: (string | null | undefined)[]) => [...new Set(values.filter((v): v is string => !!v))].sort((a, b) => a.localeCompare(b, "fr"));
  const suppliers = distinct(rows.map((r) => r.doc.supplier));
  const currencies = distinct(rows.map((r) => r.inv?.fields.currency));
  const engines = distinct(rows.flatMap((r) => r.inv?.provenance.ocr_engines ?? []));
  const invoiceRows = rows.filter((r) => r.inv);
  const summary: [string, number, Record<string, string>][] = [
    ["documents", rows.length, {}],
    ["à corriger", invoiceRows.filter((r) => r.inv!.validation.status === "pending" && r.inv!.validation.requires_review).length, { status: "pending", review: "1" }],
    ["à approuver", invoiceRows.filter((r) => r.inv!.validation.status === "pending" && !r.inv!.validation.requires_review).length, { status: "pending", review: "0" }],
    ["avec anomalie", invoiceRows.filter((r) => openAnomalies(r.inv).length > 0).length, { anomalies: "1" }],
  ];
  const pages = Math.max(1, Math.ceil(filtered.length / size));
  const current = Math.min(page, pages);
  const visible = filtered.slice((current - 1) * size, current * size);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const selected = rows.filter((r) => picked.has(r.doc.id));
  const allVisible = visible.length > 0 && visible.every((r) => picked.has(r.doc.id));
  const toggle = (ids: number[], on: boolean) => setPicked((previous) => {
    const next = new Set(previous);
    for (const id of ids) { if (on) next.add(id); else next.delete(id); }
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
          <li key={label}><button type="button" className="cursor-pointer rounded-full border border-border bg-card px-3 py-1 text-sm hover:border-primary/60" onClick={() => setParams(patch, { replace: true })}><strong className="tabular">{count}</strong> {label}</button></li>
        ))}</ul>
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        {can("documents:write") ? <UploadPanel /> : <Alert tone="info" title="Import réservé aux opérateurs">Votre rôle consulte les documents ; l'import et la capture relèvent du rôle opérateur.</Alert>}
        <Card>
          <CardContent className="pt-5">
            <h2 className="mb-3 text-base font-semibold">Traitements en cours</h2>
            {tracked.length === 0 ? <p className="text-sm text-muted-foreground">Aucun lot suivi depuis ce navigateur.</p> : <ul className="flex flex-col gap-2">{tracked.slice(0, 3).map((b) => <BatchRow key={b.id} tracked={b} />)}</ul>}
            <ServerBatches known={tracked.slice(0, 3).map((b) => b.id)} />
          </CardContent>
        </Card>
      </div>
      <section aria-label="Liste des documents" className="mt-6">
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1"><label htmlFor="q" className="mb-1 block text-sm font-medium">Recherche</label><Input id="q" type="search" value={q} onChange={(e) => set({ q: e.target.value })} placeholder="N° de document, facture, fournisseur…" /></div>
          <div><label htmlFor="type" className="mb-1 block text-sm font-medium">Type</label><Select id="type" value={type} onChange={(e) => set({ type: e.target.value })}><option value="">Tous</option><option value="invoice">Factures</option><option value="purchase_order">Bons de commande</option><option value="delivery_note">Bons de livraison</option></Select></div>
          <div><label htmlFor="status" className="mb-1 block text-sm font-medium">Validation</label><Select id="status" value={status} onChange={(e) => set({ status: e.target.value })}><option value="">Toutes</option><option value="pending">En attente</option><option value="approved">Approuvées</option><option value="rejected">Rejetées</option></Select></div>
          <div><label htmlFor="supplier" className="mb-1 block text-sm font-medium">Fournisseur saisi</label><Select id="supplier" value={supplier} onChange={(e) => set({ supplier: e.target.value })}><option value="">Tous</option>{suppliers.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
          <div><label htmlFor="currency" className="mb-1 block text-sm font-medium">Devise</label><Select id="currency" value={currency} onChange={(e) => set({ currency: e.target.value })}><option value="">Toutes</option>{currencies.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
          <div><label htmlFor="from" className="mb-1 block text-sm font-medium">Importé du</label><Input id="from" type="date" value={from} onChange={(e) => set({ from: e.target.value })} /></div>
          <div><label htmlFor="to" className="mb-1 block text-sm font-medium">au</label><Input id="to" type="date" value={to} onChange={(e) => set({ to: e.target.value })} /></div>
          <div><label htmlFor="source" className="mb-1 block text-sm font-medium">Source du texte</label><Select id="source" value={source} onChange={(e) => set({ source: e.target.value })}><option value="">Toutes</option><option value="native">Texte natif</option><option value="ocr">OCR</option><option value="mixed">Mixte</option></Select></div>
          <div><label htmlFor="engine" className="mb-1 block text-sm font-medium">Moteur OCR</label><Select id="engine" value={engine} onChange={(e) => set({ engine: e.target.value })}><option value="">Tous</option>{engines.map((v) => <option key={v} value={v}>{v}</option>)}</Select></div>
          <div><label htmlFor="anomalies" className="mb-1 block text-sm font-medium">Anomalies</label><Select id="anomalies" value={anomalies} onChange={(e) => set({ anomalies: e.target.value })}><option value="">Toutes</option><option value="1">Avec anomalie</option><option value="0">Sans anomalie</option></Select></div>
          <div><label htmlFor="sort" className="mb-1 block text-sm font-medium">Tri</label><Select id="sort" value={sort} onChange={(e) => set({ sort: e.target.value === "recent" ? null : e.target.value })}><option value="recent">Plus récents</option><option value="oldest">Plus anciens</option><option value="supplier">Fournisseur (A-Z)</option><option value="total">Total TTC décroissant</option><option value="anomalies">Plus d'anomalies</option></Select></div>
          <label className="flex h-10 cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={review === "1"} onChange={(e) => set({ review: e.target.checked ? "1" : null })} /> À revoir uniquement</label>
          {active && <Button variant="ghost" onClick={() => setParams({}, { replace: true })}>Réinitialiser</Button>}
        </div>
        <BulkBar selected={selected} onClear={() => setPicked(new Set())} />
        {docs.isError ? <ErrorState error={docs.error} onRetry={() => void docs.refetch()} /> : docs.isLoading ? <Skeleton className="h-48" /> : filtered.length === 0 ? (
          <EmptyState icon={<FileSearch className="h-8 w-8" />} title={rows.length === 0 ? "Aucun document" : "Aucun résultat"}>{rows.length === 0 ? "Importez un premier document avec le panneau ci-dessus." : "Aucun document ne correspond aux filtres."}</EmptyState>
        ) : (
          <Card>
            <Table aria-label="Documents">
              <THead><TR><TH><input type="checkbox" aria-label="Sélectionner la page" checked={allVisible} onChange={(e) => toggle(visible.map((r) => r.doc.id), e.target.checked)} /></TH><TH>N°</TH><TH>Type</TH><TH>Fournisseur</TH><TH>N° de facture</TH><TH className="text-right">Total TTC</TH><TH>Validation</TH><TH>Importé</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
              <TBody>
                {visible.map(({ doc, inv }) => (
                  <TR key={doc.id} data-testid="document-row">
                    <TD><input type="checkbox" aria-label={`Sélectionner le document ${doc.id}`} checked={picked.has(doc.id)} onChange={(e) => toggle([doc.id], e.target.checked)} /></TD>
                    <TD className="tabular font-medium"><Link className="text-primary hover:underline" to={`/documents/${doc.id}`}>#{doc.id}</Link></TD>
                    <TD>{documentTypeLabel(doc.document_type)}</TD>
                    <TD>{doc.supplier}{!inv?.validation.supplier_confirmed && supplierDiverges(doc.supplier, inv?.fields.supplier) && <Badge tone="warning">Lu : {inv?.fields.supplier}</Badge>}</TD>
                    <TD>{inv?.fields.invoice_number ?? <span className="text-muted-foreground">—</span>}</TD>
                    <TD className="tabular text-right">{inv ? formatAmount(inv.fields.total_ttc, inv.fields.currency) : "—"}</TD>
                    <TD>{inv ? <div className="flex flex-wrap items-center gap-1"><ValidationBadge status={inv.validation.status} />{inv.validation.requires_review && <Badge tone="warning">À revoir</Badge>}{openAnomalies(inv).length > 0 && <Badge tone="danger">{openAnomalies(inv).length} anomalie(s)</Badge>}</div> : <span className="text-muted-foreground">{doc.document_type === "invoice" ? "Non analysée" : "Sans objet"}</span>}</TD>
                    <TD className="text-xs text-muted-foreground">{formatDateTime(doc.created_at)}</TD>
                    <TD><div className="flex justify-end gap-1"><Button asChild size="sm" variant="outline"><Link to={`/documents/${doc.id}`}>Ouvrir</Link></Button><Button size="icon" variant="ghost" aria-label={`Télécharger l'original du document ${doc.id}`} title="Télécharger l'original" onClick={() => void download(doc.id)}><Download className="h-4 w-4" /></Button></div></TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border p-3 text-sm">
              <span className="text-muted-foreground" aria-live="polite">{filtered.length} document(s) · page {current}/{pages}</span>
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
