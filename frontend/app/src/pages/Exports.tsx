import { useState } from "react";
import { Download, FileJson, FileSpreadsheet } from "lucide-react";
import { Link } from "react-router";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { JobBadge, PageHeader } from "@/components/status";
import { BatchRow, ServerBatches, useTrackedBatches } from "@/features/batches";
import { RunsTable } from "@/features/RunsTable";
import { useAuth } from "@/lib/auth";
import { exportFile, useConnectors, useExport, useStream } from "@/lib/queries";
import { providerLabel } from "@/lib/labels";
import { downloadBlob, formatDateTime } from "@/lib/utils";

export function Exports() {
  const exp = useExport();
  const { can } = useAuth();
  const stream = useStream();
  const connectors = useConnectors();
  const tracked = useTrackedBatches();
  const { notify } = useToast();
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState<"json" | "csv" | "xlsx" | null>(null);
  const count = (s: string) => exp.data?.invoices.filter((i) => !s || i.validation.status === s).length ?? 0;

  const download = async (format: "json" | "csv" | "xlsx") => {
    setBusy(format);
    try {
      const { blob } = await exportFile(format, status || undefined);
      downloadBlob(blob, `veriflow-factures${status ? `-${status}` : ""}.${format}`);
      notify({ tone: "success", title: `Export ${format.toUpperCase()} téléchargé`, description: format === "csv" ? "Les cellules pouvant être interprétées comme des formules sont neutralisées." : undefined });
    } catch (e) {
      notify({ tone: "danger", title: "Export impossible", description: e instanceof Error ? e.message : "Erreur" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Exports et suivi" description="Exportez les données structurées avec leur statut de validation, leur provenance et leurs anomalies, et suivez les traitements en cours. Les listes se rafraîchissent automatiquement." />
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Exporter les factures</CardTitle><CardDescription>JSON ou CSV, lecture seule. Le CSV neutralise les formules (=, +, -, @).</CardDescription></CardHeader>
          <CardContent className="flex flex-col gap-3">
            {exp.isError ? <ErrorState error={exp.error} onRetry={() => void exp.refetch()} /> : exp.isLoading ? <Skeleton className="h-12" /> : (
              <p className="text-sm" data-testid="export-counts">{count("")} facture(s) : {count("pending")} en attente · {count("approved")} approuvée(s) · {count("rejected")} rejetée(s).</p>
            )}
            <div className="flex flex-wrap items-end gap-3">
              <div><label htmlFor="export-status" className="mb-1 block text-sm font-medium">Statut</label><Select id="export-status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Tous</option><option value="pending">En attente</option><option value="approved">Approuvées</option><option value="rejected">Rejetées</option></Select></div>
              <Button onClick={() => void download("json")} disabled={busy !== null || !exp.data || !can("exports:read")} data-testid="export-json"><FileJson className="h-4 w-4" /> {busy === "json" ? "Export…" : "Télécharger JSON"}</Button>
              <Button variant="outline" onClick={() => void download("csv")} disabled={busy !== null || !exp.data || !can("exports:read")} data-testid="export-csv"><FileSpreadsheet className="h-4 w-4" /> {busy === "csv" ? "Export…" : "Télécharger CSV"}</Button>
              <Button variant="outline" onClick={() => void download("xlsx")} disabled={busy !== null || !exp.data || !can("exports:read")} data-testid="export-xlsx"><FileSpreadsheet className="h-4 w-4" /> {busy === "xlsx" ? "Export…" : "Télécharger Excel"}</Button>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Progression des lots</CardTitle><CardDescription>Lots soumis depuis ce navigateur ; actualisation toutes les 2 s tant qu'un traitement est en cours.</CardDescription></CardHeader>
          <CardContent>
            {tracked.length === 0 ? <EmptyState icon={<Download className="h-8 w-8" />} title="Aucun lot suivi" action={<Button asChild variant="outline"><Link to="/documents">Importer des documents</Link></Button>}>Les lots importés depuis la page Documents ou la capture apparaissent ici.</EmptyState> : <ul className="flex flex-col gap-2">{tracked.map((b) => <BatchRow key={b.id} tracked={b} detailed />)}</ul>}
          </CardContent>
        </Card>
      </div>
      <Card className="mt-4">
        <CardHeader><CardTitle>Réceptions locales récentes</CardTitle><CardDescription>Dossier surveillé et flux d'ingestion : état de chaque réception.</CardDescription></CardHeader>
        <CardContent>
          {stream.isError ? <ErrorState error={stream.error} onRetry={() => void stream.refetch()} /> : stream.isLoading ? <Skeleton className="h-16" /> : stream.data!.items.length === 0 ? <p className="text-sm text-muted-foreground">Aucune réception récente.</p> : (
            <Table aria-label="Réceptions récentes">
              <THead><TR><TH>Reçu</TH><TH>Fichier</TH><TH>État</TH><TH>Tentatives</TH><TH>Document</TH><TH>Erreur</TH></TR></THead>
              <TBody>{stream.data!.items.map((r) => <TR key={r.batch_id}><TD className="whitespace-nowrap text-xs">{formatDateTime(r.received_at)}</TD><TD>{r.name}</TD><TD><JobBadge status={r.status} /></TD><TD className="tabular">{r.attempts}</TD><TD>{r.document_id ? <Link className="text-primary underline" to={`/documents/${r.document_id}`}>#{r.document_id}</Link> : "—"}</TD><TD className="text-xs text-danger">{r.error ?? ""}</TD></TR>)}</TBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <Card className="mt-4">
        <CardHeader><CardTitle>Historique des synchronisations</CardTitle><CardDescription>Par connecteur ; les exécutions échouées affichent un code d'erreur lisible.</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-4">
          {connectors.isError ? <ErrorState error={connectors.error} /> : connectors.isLoading ? <Skeleton className="h-16" /> : (connectors.data ?? []).length === 0 ? <p className="text-sm text-muted-foreground">Aucun connecteur configuré.</p> : connectors.data!.map((c) => (
            <section key={c.id} aria-label={`Synchronisations de ${c.name}`}><h3 className="mb-2 text-sm font-semibold">{c.name} · {providerLabel(c.provider)}</h3><RunsTable connectorId={c.id} /></section>
          ))}
          <Alert tone="info">Les erreurs réseau vers l'API sont signalées par le bandeau rouge en haut de page ; les données se rafraîchissent d'elles-mêmes dès le retour du serveur.</Alert>
        </CardContent>
      </Card>
      <ServerBatches known={tracked.map((b) => b.id)} />
    </>
  );
}
