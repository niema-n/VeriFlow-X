import { ExportPanel } from "@/features/ExportPanel";
import { Download } from "lucide-react";
import { Link } from "react-router";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { JobBadge, PageHeader } from "@/components/status";
import { BatchRow, ServerBatches, useTrackedBatches } from "@/features/batches";
import { RunsTable } from "@/features/RunsTable";
import { useConnectors, useStream } from "@/lib/queries";
import { providerLabel } from "@/lib/labels";
import { formatDateTime } from "@/lib/utils";

export function Exports() {
  const stream = useStream();
  const connectors = useConnectors();
  const tracked = useTrackedBatches();

  return (
    <>
      <PageHeader title="Exports et suivi" description="Exportez les données structurées avec leur statut de validation, leur provenance et leurs anomalies, et suivez les traitements en cours. Les listes se rafraîchissent automatiquement." />
      <div className="grid gap-4">
        <ExportPanel />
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
