import { Link } from "react-router";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend } from "recharts";
import { FileText, Plug } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { ConnectionBadge, PageHeader, Stat } from "@/components/status";
import { BatchRow, useTrackedBatches } from "@/features/batches";
import { computeKpis, deriveAnomalies, documentsPerDay, recentActivity } from "@/lib/analytics";
import { documentTypeLabel, providerLabel, textSourceLabel } from "@/lib/labels";
import { formatCents } from "@/lib/money";
import { useConnectors, useDocuments, useExport } from "@/lib/queries";
import { formatDate, formatDateTime, relativeTime } from "@/lib/utils";

const COLORS = ["var(--primary)", "var(--accent)", "var(--warning)", "var(--info)", "var(--danger)"];

export function Dashboard() {
  const docs = useDocuments();
  const exp = useExport();
  const connectors = useConnectors();
  const batches = useTrackedBatches();
  const loading = docs.isLoading || exp.isLoading;
  const error = docs.error ?? exp.error;
  const documents = docs.data ?? [];
  const invoices = exp.data?.invoices ?? [];
  const anomalies = deriveAnomalies(invoices, documents);
  const k = computeKpis(documents, invoices, anomalies);
  const perDay = documentsPerDay(documents);
  const activity = recentActivity(documents, invoices);
  const updated = Math.max(docs.dataUpdatedAt, exp.dataUpdatedAt);

  return (
    <>
      <PageHeader title="Tableau de bord" description="Indicateurs calculés en direct à partir des documents, extractions et connecteurs réellement enregistrés. Aucun chiffre n'est estimé." />
      {error && !loading && <div className="mb-4"><ErrorState error={error} onRetry={() => { void docs.refetch(); void exp.refetch(); }} /></div>}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : (
        <>
          <section aria-label="Indicateurs clés" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Documents" value={k.documents} hint={k.byType.map((t) => `${t.value} ${documentTypeLabel(t.name).toLowerCase()}`).join(" · ") || "Aucun document"} />
            <Stat label="Factures structurées" value={k.invoices} hint={`${k.approved} approuvée(s) · ${k.rejected} rejetée(s) · ${k.pending} en attente`} />
            <Stat label="À revoir par un humain" value={k.needsReview} tone={k.needsReview ? "warning" : undefined} hint="Factures dont l'extraction demande une revue (champs retenus ou ambigus)" />
            <Stat label="Anomalies" value={k.anomalies} tone={k.highAnomalies ? "danger" : undefined} hint={`${k.highAnomalies} de gravité élevée · ${k.withheldFields} champ(s) retenu(s)`} />
          </section>
          <section aria-label="Montants" className="mt-4">
            <Card>
              <CardHeader><CardTitle>Montant TTC des factures en attente</CardTitle><CardDescription>Somme exacte des totaux enregistrés (calcul décimal), par devise. Ce n'est pas un montant validé.</CardDescription></CardHeader>
              <CardContent>
                {Object.keys(k.pendingAmountByCurrency).length === 0 ? <p className="text-sm text-muted-foreground">Aucun total TTC enregistré sur des factures en attente.</p> : (
                  <ul className="flex flex-wrap gap-6">{Object.entries(k.pendingAmountByCurrency).map(([cur, cents]) => <li key={cur} className="tabular text-2xl font-semibold">{formatCents(cents, cur)}</li>)}</ul>
                )}
              </CardContent>
            </Card>
          </section>
          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle>Documents importés par jour</CardTitle><CardDescription>14 derniers jours, selon la date d'enregistrement.</CardDescription></CardHeader>
              <CardContent>
                {documents.length === 0 ? <EmptyState icon={<FileText className="h-8 w-8" />} title="Aucun document pour l'instant">Importez des PDF ou des images depuis la page Documents.</EmptyState> : (
                  <div className="h-64" role="img" aria-label={`Documents importés par jour : ${perDay.filter((d) => d.documents).map((d) => `${formatDate(d.day)} ${d.documents}`).join(", ")}`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={perDay}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                        <XAxis dataKey="day" tickFormatter={(v: string) => v.slice(5)} stroke="var(--muted-foreground)" fontSize={12} />
                        <YAxis allowDecimals={false} stroke="var(--muted-foreground)" fontSize={12} />
                        <Tooltip formatter={(v) => [String(v), "Documents"]} labelFormatter={(l) => formatDate(String(l))} contentStyle={{ background: "var(--card)", border: "1px solid var(--border)", color: "var(--foreground)" }} />
                        <Bar isAnimationActive={false} dataKey="documents" fill="var(--primary)" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Source du texte</CardTitle><CardDescription>Texte natif du PDF ou OCR, par facture.</CardDescription></CardHeader>
              <CardContent>
                {k.textSources.length === 0 ? <p className="text-sm text-muted-foreground">Aucune extraction enregistrée.</p> : (
                  <>
                    <div className="h-48" role="img" aria-label={`Sources du texte : ${k.textSources.map((s) => `${textSourceLabel(s.name)} ${s.value}`).join(", ")}`}>
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie isAnimationActive={false} data={k.textSources.map((s) => ({ ...s, name: textSourceLabel(s.name) }))} dataKey="value" nameKey="name" innerRadius={40} outerRadius={70}>
                            {k.textSources.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                          </Pie>
                          <Tooltip contentStyle={{ background: "var(--card)", border: "1px solid var(--border)", color: "var(--foreground)" }} />
                          <Legend />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                    <p className="mt-2 text-xs text-muted-foreground">Moteurs OCR : {k.ocrEngines.length ? k.ocrEngines.map((o) => `${o.name} (${o.value})`).join(", ") : "aucune facture traitée par OCR"}.</p>
                  </>
                )}
              </CardContent>
            </Card>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><CardTitle>Traitements suivis</CardTitle><CardDescription>Lots soumis depuis ce navigateur (l'API ne tient pas de liste globale de lots).</CardDescription></CardHeader>
              <CardContent>
                {batches.length === 0 ? <p className="text-sm text-muted-foreground">Aucun lot suivi. <Link className="text-primary underline" to="/documents">Importer des documents</Link>.</p> : <ul className="flex flex-col gap-2">{batches.slice(0, 4).map((b) => <BatchRow key={b.id} tracked={b} />)}</ul>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Activité récente</CardTitle><CardDescription>Imports et corrections humaines enregistrés.</CardDescription></CardHeader>
              <CardContent>
                {activity.length === 0 ? <p className="text-sm text-muted-foreground">Aucune activité.</p> : (
                  <ul className="flex flex-col gap-2 text-sm">{activity.map((a, i) => (
                    <li key={i} className="flex items-baseline justify-between gap-2"><Link to={a.href ?? "/"} className="min-w-0 truncate text-primary hover:underline">{a.text}</Link><time className="shrink-0 text-xs text-muted-foreground" dateTime={a.at}>{relativeTime(a.at)}</time></li>
                  ))}</ul>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Connecteurs</CardTitle><CardDescription>État réel (jamais « connecté » sans jeton).</CardDescription></CardHeader>
              <CardContent>
                {connectors.isError ? <ErrorState error={connectors.error} /> : connectors.isLoading ? <Skeleton className="h-16" /> : (connectors.data ?? []).length === 0 ? (
                  <EmptyState icon={<Plug className="h-8 w-8" />} title="Aucun connecteur configuré" action={<Link className="text-sm text-primary underline" to="/integrations">Ouvrir les intégrations</Link>} />
                ) : (
                  <ul className="flex flex-col gap-3">{connectors.data!.map((c) => (
                    <li key={c.id} className="flex items-center justify-between gap-2 text-sm">
                      <div className="min-w-0"><p className="truncate font-medium">{c.name}</p><p className="text-xs text-muted-foreground">{providerLabel(c.provider)} · dernière sync {relativeTime(c.last_sync_at)}</p></div>
                      <ConnectionBadge state={c.connection} />
                    </li>
                  ))}</ul>
                )}
              </CardContent>
            </Card>
          </div>
          <p className="mt-4 text-xs text-muted-foreground">Dernière actualisation : {updated ? formatDateTime(new Date(updated).toISOString()) : "—"} · rafraîchissement automatique toutes les 20 s. <Badge>Données réelles</Badge></p>
        </>
      )}
    </>
  );
}
