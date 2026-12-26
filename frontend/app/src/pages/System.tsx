import { Activity, Database, Gauge, ServerCog } from "lucide-react";
import { Alert, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge, type Tone } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader, Stat } from "@/components/status";
import { useSystemMetrics, useSystemStatus } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";

const TONE: Record<string, Tone> = { ok: "success", ready: "success", stale: "danger", down: "danger", behind: "warning", never_seen: "warning", disabled: "neutral", unknown: "neutral" };
const LABEL: Record<string, string> = { ok: "opérationnel", stale: "silencieux", down: "hors service", behind: "en retard", never_seen: "jamais vu", disabled: "désactivé", unknown: "inconnu" };
const Status = ({ value }: { value: string }) => <Badge tone={TONE[value] ?? "neutral"}>{LABEL[value] ?? value}</Badge>;
const uptime = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min` : `${Math.floor(s / 60)} min ${s % 60} s`);

export function System() {
  const status = useSystemStatus();
  const metrics = useSystemMetrics();
  const s = status.data && status.data.kind === "full" ? status.data : null;
  const routes = metrics.data ? Object.entries(metrics.data.routes).sort((a, b) => Object.values(b[1].requests).reduce((x, y) => x + y, 0) - Object.values(a[1].requests).reduce((x, y) => x + y, 0)).slice(0, 12) : [];

  return (
    <>
      <PageHeader title="État du système" description="Valeurs mesurées en direct : base de données, migrations, worker, planificateur, file d'attente et latence des requêtes. Rien n'est estimé." />
      {status.isPending ? <Skeleton className="h-40" /> : status.isError ? <ErrorState error={status.error} onRetry={() => void status.refetch()} /> : !s ? (
        <Alert tone="danger" title="Base de données hors service">L'API répond, mais la base de données ne répond pas.</Alert>
      ) : (
        <>
          {!s.auth.enabled && <Alert tone="danger" title="Authentification désactivée">Mode de développement local : à ne jamais utiliser en production.</Alert>}
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="API" value={<Status value={s.api.status} />} hint={`v${s.api.version} · ${s.api.env} · actif depuis ${uptime(s.api.uptime_seconds)}`} />
            <Stat label="Base de données" value={<Status value={s.database.status} />} hint={s.database.latency_ms !== undefined ? `latence ${s.database.latency_ms} ms` : undefined} />
            <Stat label="Migrations" value={<Status value={s.migrations.status} />} hint={s.migrations.current ? `version ${s.migrations.current}${s.migrations.head && s.migrations.head !== s.migrations.current ? ` (tête ${s.migrations.head})` : ""}` : "table de version absente"} />
            <Stat label="Worker d'ingestion" value={<Status value={s.worker.status} />} hint={s.worker.last_seen_age_seconds != null ? `dernier signal il y a ${Math.round(s.worker.last_seen_age_seconds)} s` : "aucun signal enregistré"} />
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Stat label="Planificateur de synchronisation" value={<Status value={s.scheduler.status} />} hint={s.scheduler.enabled ? "verrou global activé (chaque connecteur doit aussi avoir un intervalle)" : "verrou global désactivé : aucune synchronisation périodique"} />
            <Stat label="File d'ingestion" value={Object.values(s.queue.jobs_by_status).reduce((a, b) => a + b, 0)} hint={Object.entries(s.queue.jobs_by_status).map(([k, v]) => `${k} : ${v}`).join(" · ") || "aucune tâche enregistrée"} />
          </div>
          <p className="mt-2 text-xs text-muted-foreground"><Activity className="mr-1 inline h-3 w-3" aria-hidden />Relevé du {formatDateTime(s.checked_at)} ; actualisation toutes les 10 s.</p>
        </>
      )}
      <Card className="mt-6">
        <CardHeader><CardTitle className="flex items-center gap-2"><Gauge className="h-4 w-4" aria-hidden /> Requêtes et latence</CardTitle></CardHeader>
        <CardContent>
          {metrics.isPending ? <Skeleton className="h-24" /> : metrics.isError ? <ErrorState error={metrics.error} onRetry={() => void metrics.refetch()} /> : (
            <>
              <p className="mb-3 text-sm text-muted-foreground"><ServerCog className="mr-1 inline h-4 w-4" aria-hidden />{metrics.data.scope}. Total : {Object.entries(metrics.data.totals).map(([k, v]) => `${k} ${v}`).join(" · ") || "aucune requête"}.</p>
              <Table aria-label="Latence par route">
                <THead><TR><TH>Route</TH><TH>Requêtes</TH><TH>Erreurs 4xx/5xx</TH><TH>p50</TH><TH>p95</TH></TR></THead>
                <TBody>{routes.map(([name, r]) => (
                  <TR key={name}><TD className="font-mono text-xs">{name}</TD><TD className="tabular">{Object.values(r.requests).reduce((a, b) => a + b, 0)}</TD>
                    <TD className="tabular">{r.requests["4xx"] ?? 0} / {r.requests["5xx"] ?? 0}</TD><TD className="tabular">{r.p50_ms ?? "—"} ms</TD><TD className="tabular">{r.p95_ms ?? "—"} ms</TD></TR>
                ))}</TBody>
              </Table>
              <p className="mt-2 flex items-center gap-1 text-xs text-muted-foreground"><Database className="h-3 w-3" aria-hidden />Mesures du processus API courant (remises à zéro au redémarrage) ; fenêtre des 1000 dernières requêtes par route.</p>
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}
