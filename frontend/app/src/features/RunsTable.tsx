import { Badge } from "@/components/ui/badge";
import { ErrorState, Skeleton } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { errorCodeLabel, triggerLabel } from "@/lib/labels";
import { useConnectorRuns, useConnectorStats } from "@/lib/queries";
import { formatBytes, formatDateTime } from "@/lib/utils";

export function RunsTable({ connectorId }: { connectorId: string }) {
  const runs = useConnectorRuns(connectorId);
  if (runs.isLoading) return <Skeleton className="h-16" />;
  if (runs.isError) return <ErrorState error={runs.error} onRetry={() => void runs.refetch()} />;
  if (!runs.data?.length) return <p className="text-sm text-muted-foreground">Aucune synchronisation pour l'instant. La première pose seulement une ligne de base : les documents déjà présents ne sont pas importés.</p>;
  return (
    <Table aria-label="Historique des synchronisations">
      <THead><TR><TH>Début</TH><TH>Déclencheur</TH><TH>État</TH><TH className="text-right">Pages</TH><TH className="text-right">Créés</TH><TH className="text-right">Rejoués</TH><TH className="text-right">Rejetés</TH><TH className="text-right">Ignorés</TH><TH>Volume</TH><TH>Erreur</TH></TR></THead>
      <TBody>
        {runs.data.map((r) => (
          <TR key={r.id}>
            <TD className="whitespace-nowrap text-xs">{formatDateTime(r.started_at)}</TD><TD>{triggerLabel(r.trigger)}</TD>
            <TD><Badge tone={r.status === "succeeded" ? "success" : r.status === "failed" ? "danger" : "info"}>{r.status === "succeeded" ? "Réussie" : r.status === "failed" ? "Échec" : "En cours"}</Badge>{r.more && <Badge tone="warning" className="ml-1">Suite à synchroniser</Badge>}</TD>
            <TD className="tabular text-right">{r.pages}</TD><TD className="tabular text-right">{r.created}</TD><TD className="tabular text-right">{r.replayed}</TD><TD className="tabular text-right">{r.rejected}</TD><TD className="tabular text-right">{r.ignored}</TD>
            <TD className="whitespace-nowrap text-xs">{formatBytes(r.bytes)}</TD><TD className="text-xs">{r.error_code ? errorCodeLabel(r.error_code) : "—"}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

export function StatsLine({ connectorId }: { connectorId: string }) {
  const stats = useConnectorStats(connectorId);
  if (!stats.data) return null;
  const s = stats.data;
  return (
    <p className="text-xs text-muted-foreground" data-testid="connector-stats">
      {s.runs} exécution(s) · {s.failed_runs} en échec · {s.documents_created} document(s) créé(s) · {s.documents_replayed} rejoué(s) · {s.documents_rejected} rejeté(s) · {formatBytes(s.bytes_received)} reçus
      {Object.keys(s.error_codes).length > 0 && ` · erreurs : ${Object.entries(s.error_codes).map(([k, v]) => `${errorCodeLabel(k)} ×${v}`).join(", ")}`}
    </p>
  );
}
