import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, AlertTriangle, Camera, CheckCircle2, ClipboardCheck, Download, FileText, GitCompare, PenLine, Plug, Printer, RefreshCw, Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form";
import { ConnectionBadge } from "@/components/status";
import { useAuth } from "@/lib/auth";
import { toCsv } from "@/lib/csv";
import { dashboardRows } from "@/lib/dashboard-export";
import { ANOMALY_KINDS, bucketRange, delta, EVENTS, localDay, MATCHING_STATUS, PERIODS, periodRange, SEVERITIES, signed, type Period } from "@/lib/dashboard";
import { documentTypeLabel, durationLabel, fieldLabel, providerLabel, scoreLabel, textSourceLabel, validationLabel } from "@/lib/labels";
import { minorUnits } from "@/lib/currencies";
import { formatCents } from "@/lib/money";
import { useConnectors, useHealth, useProcessing, useSummary, useSystemStatus } from "@/lib/queries";
import type { Processing, Summary } from "@/lib/schemas";
import { cn, downloadBlob, formatDate, formatDateTime, relativeTime } from "@/lib/utils";

const PALETTE = ["var(--primary)", "var(--accent)", "var(--warning)", "var(--info)", "var(--danger)", "var(--success)"];
const STATUS_COLOR: Record<string, string> = { approved: "var(--success)", rejected: "var(--danger)", pending: "var(--warning)" };
const MATCHING_COLOR: Record<string, string> = { consistent: "var(--success)", review_required: "var(--warning)", discrepancies: "var(--danger)", blocked: "var(--info)", not_matchable: "var(--accent)" };
const TIP = { contentStyle: { background: "var(--card)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--foreground)" }, itemStyle: { color: "var(--foreground)" }, labelStyle: { color: "var(--foreground)" } };
const AXIS = { stroke: "var(--muted-foreground)", fontSize: 12, tickLine: false };
const percent = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1).replace(".", ",")} %`);
const bucketLabel = (b: string) => (b.length === 7 ? `${b.slice(5)}/${b.slice(0, 4)}` : `${b.slice(8)}/${b.slice(5, 7)}`);

function Kpi({ label, value, hint, to, icon, tone = "primary", title }: { label: string; value: ReactNode; hint: string; to: string; icon: ReactNode; tone?: "primary" | "accent" | "warning" | "danger" | "success" | "info"; title: string }) {
  const chip = { primary: "bg-primary/10 text-primary", accent: "bg-accent/10 text-accent", warning: "bg-warning-soft text-warning", danger: "bg-danger-soft text-danger", success: "bg-success-soft text-success", info: "bg-info-soft text-info" }[tone];
  return (
    <Link to={to} title={title} className="rise group relative block overflow-hidden rounded-2xl border border-border bg-card p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-primary/50 hover:shadow-md">
      <span className={cn("absolute right-3 top-3 rounded-xl p-2", chip)} aria-hidden>{icon}</span>
      <p className="pr-10 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="tabular mt-2 text-3xl font-bold tracking-tight">{value}</p>
      <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
    </Link>
  );
}

function Panel({ title, description, children, className, actions }: { title: string; description?: string; children: ReactNode; className?: string; actions?: ReactNode }) {
  return (
    <Card className={cn("rise flex flex-col rounded-2xl", className)}>
      <CardHeader><div className="flex items-start justify-between gap-2"><CardTitle>{title}</CardTitle>{actions}</div>{description && <CardDescription>{description}</CardDescription>}</CardHeader>
      <CardContent className="flex-1">{children}</CardContent>
    </Card>
  );
}
const Nothing = ({ children }: { children: ReactNode }) => <p className="rounded-lg border border-dashed border-border p-4 text-center text-sm text-muted-foreground">{children}</p>;
const Fact = ({ label, value, title }: { label: string; value: ReactNode; title?: string }) => (
  <div className="rounded-xl bg-muted p-3" title={title}><p className="text-xs text-muted-foreground">{label}</p><p className="tabular text-lg font-semibold">{value}</p></div>
);

function Donut({ data, label, onPick }: { data: { key: string; name: string; value: number; color: string }[]; label: string; onPick?: (key: string) => void }) {
  if (data.length === 0) return <Nothing>Aucune donnée sur cette sélection.</Nothing>;
  return (
    <div className="chart-anim h-56" role="img" aria-label={`${label} : ${data.map((d) => `${d.name} ${d.value}`).join(", ")}`}>
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" innerRadius={48} outerRadius={76} paddingAngle={2} stroke="var(--card)" isAnimationActive={false}
            onClick={(slice) => onPick?.(String((slice as unknown as { payload: { key: string } }).payload.key))}>
            {data.map((d) => <Cell key={d.key} fill={d.color} className={onPick ? "cursor-pointer" : undefined} />)}
          </Pie>
          <Tooltip {...TIP} />
          <Legend formatter={(v: string) => <span className="text-xs text-foreground">{v} ({data.find((d) => d.name === v)?.value})</span>} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

function Amounts({ title, totals, before }: { title: string; totals: Record<string, number>; before?: Record<string, number> }) {
  const currencies = [...new Set([...Object.keys(totals), ...Object.keys(before ?? {})])].sort();
  return (
    <div className="rounded-xl bg-muted p-3">
      <p className="text-xs text-muted-foreground">{title}</p>
      {currencies.length === 0 ? <p className="text-lg font-semibold">—</p> : currencies.map((currency) => {
        const change = before ? (totals[currency] ?? 0) - (before[currency] ?? 0) : null;
        return (
          <p key={currency} className="tabular text-lg font-semibold">{formatCents(BigInt(totals[currency] ?? 0), currency)}
            {change !== null && <span className="block text-xs font-normal text-muted-foreground">{change > 0 ? "+" : ""}{formatCents(BigInt(change), currency)} vs période précédente</span>}
          </p>
        );
      })}
    </div>
  );
}

function ServicesPanel() {
  const { can } = useAuth();
  const health = useHealth();
  const full = can("system:read");
  return full ? <ServiceDetails /> : (
    <ul className="flex flex-col gap-2 text-sm">
      <li className="flex justify-between">API<Badge tone={health.isError ? "danger" : "success"}>{health.isError ? "Injoignable" : "En ligne"}</Badge></li>
      <li className="text-xs text-muted-foreground">L'état de la base et du worker est réservé aux rôles ayant accès à la page Système.</li>
    </ul>
  );
}
function ServiceDetails() {
  const status = useSystemStatus();
  if (status.isLoading) return <Skeleton className="h-20" />;
  if (status.isError || !status.data) return <ErrorState error={status.error} />;
  const d = status.data;
  const rows: [string, string][] = d.kind === "full" ? [["API", d.api.status], ["Base de données", d.database.status], ["Migrations", d.migrations.status], ["Worker", d.worker.status], ["Planificateur", d.scheduler.status]] : [["API", d.api.status], ["Base de données", d.database.status]];
  return <ul className="flex flex-col gap-2 text-sm">{rows.map(([name, state]) => <li key={name} className="flex justify-between">{name}<Badge tone={state === "ok" ? "success" : state === "disabled" ? "neutral" : "danger"}>{state === "ok" ? "Opérationnel" : state === "disabled" ? "Désactivé" : state === "never_seen" ? "Jamais vu" : "En défaut"}</Badge></li>)}</ul>;
}

const FILTER_KEYS = ["period", "from", "to", "supplier", "type", "currency", "status", "source"] as const;

export function Dashboard() {
  const [params, setParams] = useSearchParams();

  const navigate = useNavigate();
  const [chosenCurrency, setChosenCurrency] = useState("");
  const get = (k: string) => params.get(k) ?? "";
  const period = (get("period") in PERIODS ? get("period") : "all") as Period;
  const filters = { period, from: get("from"), to: get("to"), supplier: get("supplier"), type: get("type"), currency: get("currency"), status: get("status"), source: get("source") };
  const set = (patch: Record<string, string>) => {
    // l'adresse courante, et non « params » : deux changements rapprochés ne doivent pas ressusciter un filtre effacé
    const next = new URLSearchParams(window.location.search);
    for (const [k, v] of Object.entries(patch)) { if (v && v !== "all") next.set(k, v); else next.delete(k); }
    setParams(next, { replace: true });
  };
  const range = periodRange(filters);
  const badRange = !!(range.from && range.to && range.from > range.to);

  const connectors = useConnectors();
  const query = new URLSearchParams({ offset_minutes: String(new Date().getTimezoneOffset()) });
  if (!badRange && range.from) query.set("date_from", range.from);
  if (!badRange && range.to) query.set("date_to", range.to);
  for (const [key, value] of [["supplier", filters.supplier], ["document_type", filters.type], ["currency", filters.currency], ["status", filters.status], ["source", filters.source]] as const) if (value) query.set(key, value);
  const summary = useSummary(query.toString());
  const processing = useProcessing(query.toString());

  const data: Summary | undefined = summary.data;
  const p: Processing | undefined = processing.data;
  const previous = data?.previous ?? undefined;
  const currencies = Object.keys(data?.amounts.billed ?? {});
  const currency = currencies.includes(chosenCurrency) ? chosenCurrency : (currencies[0] ?? "");
  const points = data?.timeline.points ?? [];
  const amounts = points.filter((point) => point.amounts[currency] !== undefined).map((point) => ({ bucket: point.bucket, cents: point.amounts[currency]!, amount: point.amounts[currency]! / 10 ** minorUnits(currency) }));
  const loading = summary.isLoading;
  const error = summary.error;
  const updated = Math.max(summary.dataUpdatedAt, processing.dataUpdatedAt);
  const refreshing = summary.isFetching || processing.isFetching;
  const refresh = () => { void summary.refetch(); void processing.refetch(); void connectors.refetch(); };
  const listLink = (extra: Record<string, string>) => {
    // mêmes filtres que ceux du tableau de bord : la liste montre ce que la carte a compté
    const q = new URLSearchParams();
    for (const [key, value] of Object.entries({ from: badRange ? "" : range.from, to: badRange ? "" : range.to, supplier: filters.supplier, type: filters.type,
      currency: filters.currency, status: filters.status, source: filters.source, ...extra })) if (value) q.set(key, value);
    return `/documents${q.size ? `?${q}` : ""}`;
  };
  const anomaliesLink = (extra: Record<string, string> = {}) => listLink(extra).replace("/documents", "/anomalies");
  const filtered = FILTER_KEYS.some((k) => params.has(k));
  const trend = (current: number, before: number | undefined) => { const d = delta(current, before); return d === null ? "" : ` · ${signed(d)} vs période précédente`; };
  const zoom = (bar: unknown) => { const { from, to } = bucketRange((bar as { payload: { bucket: string } }).payload.bucket); set({ period: "custom", from, to }); };

  const applied: [string, string][] = [
    ["Période", PERIODS[period]], ["Début", range.from ?? ""], ["Fin", range.to ?? ""], ["Fournisseur", filters.supplier || "Tous"],
    ["Type", filters.type ? documentTypeLabel(filters.type) : "Tous"], ["Devise", filters.currency || "Toutes"],
    ["Statut", filters.status ? validationLabel(filters.status) : "Tous"], ["Source du texte", filters.source ? textSourceLabel(filters.source) : "Toutes"],
  ];
  const exportCsv = () => data && downloadBlob(toCsv([["section", "indicateur", "valeur", "unité"], ...dashboardRows(data, p, applied)]), `tableau-de-bord-${localDay(new Date())}.csv`);

  // Impression : thème clair et largeur de page avant le rendu ; les graphiques sont redimensionnés puis on imprime.
  useEffect(() => {
    const on = () => document.documentElement.classList.add("printing");
    const off = () => document.documentElement.classList.remove("printing");
    window.addEventListener("beforeprint", on);
    window.addEventListener("afterprint", off);
    return () => { window.removeEventListener("beforeprint", on); window.removeEventListener("afterprint", off); off(); };
  }, []);
  const print = () => {
    document.documentElement.classList.add("printing");
    window.setTimeout(() => window.print(), 500);
  };

  const alerts: { tone: "danger" | "warning" | "info"; text: string; to: string }[] = [];
  if (p?.jobs && p.jobs.failed > 0) alerts.push({ tone: "danger", text: `${p.jobs.failed} traitement(s) en échec`, to: "/exports" });
  if (data && data.anomalies.high > 0) alerts.push({ tone: "danger", text: `${data.anomalies.high} anomalie(s) de gravité élevée`, to: "/anomalies" });
  if (data && data.needs_correction > 0) alerts.push({ tone: "warning", text: `${data.needs_correction} facture(s) à corriger avant décision`, to: listLink({ status: "pending", review: "1" }) });
  if (p && (p.rejected_at_intake ?? 0) > 0) alerts.push({ tone: "warning", text: `${p.rejected_at_intake} fichier(s) refusé(s) à la réception`, to: "/exports" });
  if (p?.jobs && p.jobs.pending + p.jobs.running > 0) alerts.push({ tone: "info", text: `${p.jobs.pending + p.jobs.running} traitement(s) en cours`, to: "/exports" });

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-gradient-to-r from-primary/10 via-card to-accent/10 p-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Tableau de bord</h1>
          <p className="mt-1 text-sm text-muted-foreground">Pilotage documentaire et financier, à partir des seuls enregistrements réels.</p>
          <p className="mt-1 text-xs text-muted-foreground" aria-live="polite" data-testid="updated-at">Dernière actualisation : {updated ? formatDateTime(new Date(updated).toISOString()) : "—"} · automatique toutes les 20 s</p>
        </div>
        <div className="no-print flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={refresh}><RefreshCw className={cn("h-4 w-4", refreshing && "motion-safe:animate-spin")} /> Actualiser</Button>
          <Button variant="outline" size="sm" onClick={exportCsv} disabled={!data}><Download className="h-4 w-4" /> Exporter (CSV)</Button>
          <Button variant="outline" size="sm" onClick={print}><Printer className="h-4 w-4" /> Imprimer</Button>
        </div>
      </div>

      <nav aria-label="Raccourcis" className="no-print mb-4 flex flex-wrap gap-2">
        {([["/documents", "Importer des documents", Upload], ["/capture", "Capturer", Camera], ["/matching", "Rapprocher", GitCompare], ["/anomalies", "Traiter les anomalies", AlertTriangle]] as const).map(([to, label, Icon]) => (
          <Button key={to} asChild variant="ghost" size="sm"><Link to={to}><Icon className="h-4 w-4" /> {label}</Link></Button>
        ))}
      </nav>

      <section aria-label="Filtres" className="no-print mb-4 flex flex-wrap items-end gap-3 rounded-2xl border border-border bg-card p-3">
        <label className="text-xs font-medium">Période<Select aria-label="Période" value={period} onChange={(e) => set({ period: e.target.value, from: "", to: "" })}>{Object.entries(PERIODS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></label>
        {period === "custom" && <>
          <label className="text-xs font-medium">Du<Input type="date" aria-label="Date de début" value={filters.from} onChange={(e) => set({ from: e.target.value })} /></label>
          <label className="text-xs font-medium">Au<Input type="date" aria-label="Date de fin" value={filters.to} onChange={(e) => set({ to: e.target.value })} /></label>
        </>}
        <label className="text-xs font-medium">Fournisseur<Select aria-label="Filtre fournisseur" value={filters.supplier} onChange={(e) => set({ supplier: e.target.value })}><option value="">Tous</option>{(data?.options.suppliers ?? []).map((v) => <option key={v} value={v}>{v}</option>)}</Select></label>
        <label className="text-xs font-medium">Type<Select aria-label="Filtre type" value={filters.type} onChange={(e) => set({ type: e.target.value })}><option value="">Tous</option>{["invoice", "purchase_order", "delivery_note"].map((v) => <option key={v} value={v}>{documentTypeLabel(v)}</option>)}</Select></label>
        <label className="text-xs font-medium">Devise<Select aria-label="Filtre devise" value={filters.currency} onChange={(e) => set({ currency: e.target.value })}><option value="">Toutes</option>{(data?.options.currencies ?? []).map((v) => <option key={v} value={v}>{v}</option>)}</Select></label>
        <label className="text-xs font-medium">Statut<Select aria-label="Filtre statut" value={filters.status} onChange={(e) => set({ status: e.target.value })}><option value="">Tous</option>{["pending", "approved", "rejected"].map((v) => <option key={v} value={v}>{validationLabel(v)}</option>)}</Select></label>
        <label className="text-xs font-medium">Source du texte<Select aria-label="Filtre source du texte" value={filters.source} onChange={(e) => set({ source: e.target.value })}><option value="">Toutes</option>{["native", "ocr"].map((v) => <option key={v} value={v}>{textSourceLabel(v)}</option>)}</Select></label>
        {filtered && <Button variant="ghost" size="sm" onClick={() => setParams({}, { replace: true })}>Réinitialiser</Button>}
        <p className="w-full text-xs text-muted-foreground">La période porte sur la date d'import. Avec un filtre de devise, de statut ou de source, les travaux, refus et lots ne sont pas affichés : un traitement non abouti n'a ni devise ni statut.</p>
      </section>

      <p className="mb-3 hidden text-xs print:block" data-testid="print-filters">{applied.filter(([, value]) => value).map(([name, value]) => `${name} : ${value}`).join(" · ")}</p>

      {badRange && <Alert tone="warning" className="mb-4" title="Période invalide">La date de début dépasse la date de fin : la période n'est pas appliquée.</Alert>}
      {error && !loading && <div className="mb-4"><ErrorState error={error} onRetry={refresh} /></div>}
      {loading || !data ? (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 2xl:grid-cols-6">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      ) : (
        <>
          <section aria-label="Indicateurs clés" className="print-kpis grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            <Kpi label="Documents" value={data.documents} to={listLink({})} icon={<FileText className="h-5 w-5" />} title="Ouvrir la liste des documents"
              hint={`${data.by_type.map((t) => `${t.value} × ${documentTypeLabel(t.name).toLowerCase()}`).join(" · ") || "Aucun document"}${trend(data.documents, previous?.documents)}`} />
            <Kpi label="Factures structurées" value={data.invoices} to={listLink({ type: "invoice" })} tone="info" icon={<ClipboardCheck className="h-5 w-5" />} title="Ouvrir les factures" hint={`${data.approved} approuvée(s) · ${data.rejected} rejetée(s) · ${data.pending} en attente${trend(data.invoices, previous?.invoices)}`} />
            <Kpi label="À corriger" value={data.needs_correction} to={listLink({ status: "pending", review: "1" })} tone="warning" icon={<PenLine className="h-5 w-5" />} title="Factures dont l'extraction demande une correction humaine" hint="Correction humaine requise" />
            <Kpi label="À approuver" value={data.awaiting_approval} to={listLink({ status: "pending", review: "0" })} tone="accent" icon={<CheckCircle2 className="h-5 w-5" />} title="Factures sans alerte, en attente d'une décision" hint="Sans alerte, décision attendue" />
            <Kpi label="Anomalies actives" value={data.anomalies.total} to={anomaliesLink()} tone="danger" icon={<AlertTriangle className="h-5 w-5" />} title="Ouvrir le centre des anomalies" hint={`${data.anomalies.high} élevée(s) · ${data.anomalies.duplicates} doublon(s) · ${data.anomalies.financial} financière(s)${trend(data.anomalies.total, previous?.anomalies)}`} />
            <Kpi label="Réussite des traitements" value={percent(p?.success_rate ?? null)} to="/exports" tone="success" icon={<Activity className="h-5 w-5" />} title="Travaux réussis sur travaux terminés ou fichiers refusés" hint={p && !p.jobs ? "Sans objet avec ce filtre" : p?.jobs ? `${p.jobs.succeeded} réussi(s) · ${p.jobs.failed} échec(s)${p.rejected_at_intake === null ? "" : ` · ${p.rejected_at_intake} refusé(s)`}` : "Chargement…"} />
          </section>

          {alerts.length > 0 && (
            <section aria-label="Alertes prioritaires" className="mt-3 flex flex-wrap gap-2">
              {alerts.map((a) => <Link key={a.text} to={a.to} className="rounded-full hover:underline"><Badge tone={a.tone}>{a.text}</Badge></Link>)}
            </section>
          )}

          <div className="print-stack mt-4 grid gap-4 xl:grid-cols-3">
            <Panel className="xl:col-span-2" title="Documents importés par jour" description={data.timeline.monthly ? "Période longue : regroupement par mois. Cliquez sur une barre pour filtrer." : "Selon la date d'import. Cliquez sur une barre pour filtrer."}>
              {data.documents === 0 ? <EmptyState icon={<FileText className="h-8 w-8" />} title="Aucun document sur cette sélection">Modifiez les filtres ou importez des documents.</EmptyState> : (
                <div className="chart-anim h-56" role="img" aria-label={`Documents importés : ${points.filter((d) => d.documents).map((d) => `${bucketLabel(d.bucket)} ${d.documents}`).join(", ")}`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={points}>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis dataKey="bucket" tickFormatter={bucketLabel} {...AXIS} />
                      <YAxis allowDecimals={false} width={32} {...AXIS} />
                      <Tooltip {...TIP} cursor={{ fill: "var(--muted)" }} formatter={(v) => [String(v), "Documents"]} labelFormatter={(l) => bucketLabel(String(l))} />
                      <Bar dataKey="documents" fill="var(--primary)" radius={[6, 6, 0, 0]} isAnimationActive={false} className="cursor-pointer"
                        onClick={zoom} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Panel>
            <Panel title="Statuts de validation" description="Factures. Cliquez sur une part pour filtrer.">
              <Donut label="Statuts de validation" onPick={(key) => set({ status: key })} data={(["approved", "pending", "rejected"] as const).map((k) => ({ key: k, name: validationLabel(k), value: data[k], color: STATUS_COLOR[k]! })).filter((d) => d.value > 0)} />
            </Panel>
          </div>

          <div className="print-stack mt-4 grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
            <Panel title="Types de documents" description="Cliquez sur une part pour filtrer.">
              <Donut label="Types de documents" onPick={(key) => set({ type: key })} data={data.by_type.map((t, i) => ({ key: t.name, name: documentTypeLabel(t.name), value: t.value, color: PALETTE[i % PALETTE.length]! }))} />
            </Panel>
            <Panel title="Répartition des anomalies" description="Par type, avec la gravité ci-dessous.">
              <Donut label="Anomalies par type" onPick={(key) => navigate(anomaliesLink({ kind: key }))} data={data.anomalies.by_kind.map((t, i) => ({ key: t.name, name: ANOMALY_KINDS[t.name] ?? t.name, value: t.value, color: PALETTE[(i + 2) % PALETTE.length]! }))} />
              <ul className="mt-2 flex flex-wrap justify-center gap-2">{data.anomalies.by_severity.map((v) => <li key={v.name}><Link to={anomaliesLink({ severity: v.name })} title="Ouvrir la liste filtrée"><Badge tone={v.name === "high" || v.name === "critical" ? "danger" : v.name === "medium" ? "warning" : "info"}>{SEVERITIES[v.name] ?? v.name} : {v.value}</Badge></Link></li>)}</ul>
            </Panel>
            <Panel title="Fournisseurs les plus signalés" description="Nombre d'anomalies actives, fournisseur saisi à l'import.">
              {data.anomalies.top_suppliers.length === 0 ? <Nothing>Aucune anomalie sur cette sélection.</Nothing> : (
                <ol className="flex flex-col gap-3">{data.anomalies.top_suppliers.map((t) => (
                  <li key={t.name}>
                    <button type="button" className="w-full cursor-pointer text-left" onClick={() => set({ supplier: t.name === "Inconnu" ? "" : t.name })} title={`Filtrer sur ${t.name}`}>
                      <span className="flex justify-between gap-2 text-sm"><span className="truncate">{t.name}</span><strong className="tabular">{t.value}</strong></span>
                      <span className="mt-1 block h-2 rounded-full bg-muted"><span className="block h-2 rounded-full bg-danger" style={{ width: `${(t.value / data.anomalies.top_suppliers[0]!.value) * 100}%` }} /></span>
                    </button>
                  </li>
                ))}</ol>
              )}
            </Panel>
          </div>

          <div className="print-stack mt-4 grid gap-4 xl:grid-cols-3">
            <Panel className="xl:col-span-2" title="Montants par période et devise" description="Totaux TTC enregistrés, par date d'import, jamais additionnés entre devises. Cliquez sur une barre pour filtrer la période."
              actions={currencies.length > 1 ? <Select aria-label="Devise du graphique" className="h-8 w-24" value={currency} onChange={(e) => setChosenCurrency(e.target.value)}>{currencies.map((c) => <option key={c} value={c}>{c}</option>)}</Select> : undefined}>
              <div className="grid gap-3 sm:grid-cols-3">
                <Amounts title="Facturé" totals={data.amounts.billed} before={previous?.billed} /><Amounts title="Approuvé" totals={data.amounts.approved} before={previous?.approved_amount} /><Amounts title="En attente de décision" totals={data.amounts.pending} before={previous?.pending_amount} />
              </div>
              {data.without_amount > 0 && <p className="mt-2 text-xs text-muted-foreground">{data.without_amount} facture(s) sans total ou sans devise : non comptée(s).</p>}
              {amounts.length === 0 ? <div className="mt-3"><Nothing>Aucun montant sur cette sélection.</Nothing></div> : (
                <div className="chart-anim mt-3 h-48" role="img" aria-label={`Montants ${currency} : ${amounts.map((a) => `${bucketLabel(a.bucket)} ${formatCents(BigInt(a.cents), currency)}`).join(", ")}`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={amounts}>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis dataKey="bucket" tickFormatter={bucketLabel} {...AXIS} />
                      <YAxis width={56} {...AXIS} />
                      <Tooltip {...TIP} cursor={{ fill: "var(--muted)" }} formatter={(_v, _n, item) => [formatCents(BigInt((item.payload as { cents: number }).cents), currency), "Total TTC"]} labelFormatter={(l) => bucketLabel(String(l))} />
                      <Bar dataKey="amount" fill="var(--accent)" radius={[6, 6, 0, 0]} isAnimationActive={false} className="cursor-pointer" onClick={zoom} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Panel>
            <Panel title="Source du texte" description="Texte natif du PDF ou OCR, par facture. Cliquez sur une part pour filtrer.">
              <Donut label="Sources du texte" onPick={(key) => set({ source: key })} data={data.text_sources.map((t, i) => ({ key: t.name, name: textSourceLabel(t.name), value: t.value, color: PALETTE[i % PALETTE.length]! }))} />
              <p className="mt-2 text-xs text-muted-foreground">Moteurs OCR : {data.ocr_engines.length ? data.ocr_engines.map((o) => `${o.name} (${o.value})`).join(", ") : "aucune facture traitée par OCR"}.</p>
            </Panel>
          </div>

          <h2 className="mt-6 mb-2 text-lg font-semibold">Performance des traitements</h2>
          {processing.isError ? <ErrorState error={processing.error} onRetry={() => void processing.refetch()} title="Statistiques de traitement indisponibles" /> : !p ? <Skeleton className="h-48 rounded-2xl" /> : (
            <div className="print-stack grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
              <Panel title="Travaux et durées" description="Durée mesurée de la dernière analyse de chaque facture.">
                <div className="grid grid-cols-2 gap-2">
                  <Fact label="En cours" value={p.jobs ? p.jobs.pending + p.jobs.running : "—"} /><Fact label="Terminés" value={p.jobs?.succeeded ?? "—"} />
                  <Fact label="Échoués" value={p.jobs?.failed ?? "—"} /><Fact label="Refusés à la réception" value={p.rejected_at_intake ?? "—"} title="Non attribuables à un fournisseur, un type, une devise ou un statut : masqués quand ces filtres sont actifs" />
                  <Fact label="Échecs et refus" value={percent(p.success_rate === null ? null : 1 - p.success_rate)} title="Part des fichiers soumis qui n'ont pas abouti" />
                  <Fact label="Durée moyenne" value={p.durations.count ? durationLabel(p.durations.mean_ms) : "—"} /><Fact label="Médiane" value={p.durations.count ? durationLabel(p.durations.median_ms) : "—"} />
                  <Fact label="P95" value={p.durations.count ? durationLabel(p.durations.p95_ms) : "—"} /><Fact label="Mesures" value={p.durations.count} title="Factures dont la durée a été enregistrée" />
                </div>
              </Panel>
              <Panel title="Tesseract et EasyOCR" description="Exécutions lues par un seul moteur. La comparaison porte sur les documents lus par les deux.">
                <table className="w-full text-sm" aria-label="Comparaison des moteurs OCR">
                  <thead><tr className="text-left text-xs text-muted-foreground"><th className="py-1">Moteur</th><th>Documents</th><th>Durée médiane</th><th>Score moyen</th></tr></thead>
                  <tbody>{p.engines.map((e) => <tr key={e.engine} className="border-t border-border"><td className="py-1 font-medium">{e.engine === "easyocr" ? "EasyOCR" : "Tesseract"}</td><td className="tabular">{e.documents}</td><td className="tabular">{e.documents ? durationLabel(e.median_ms) : "—"}</td><td className="tabular">{e.documents ? scoreLabel(e.mean_score) : "—"}</td></tr>)}</tbody>
                </table>
                {p.comparable_documents === 0 ? <p className="mt-2 text-xs text-muted-foreground">Aucun document n'a encore été lu par les deux moteurs : pas de comparaison à périmètre égal.</p> : (
                  <p className="mt-2 text-xs">Sur les <strong>{p.comparable_documents}</strong> document(s) communs : {p.engines.map((e) => `${e.engine === "easyocr" ? "EasyOCR" : "Tesseract"} ${durationLabel(e.comparable.median_ms)}, score ${scoreLabel(e.comparable.mean_score)}`).join(" · ")}. Effectif trop faible pour conclure en général.</p>
                )}
              </Panel>
              <Panel title="Complétude, confiance, exactitude" description="Trois notions différentes.">
                <div className="grid gap-2">
                  <Fact label="Complétude moyenne (champs renseignés)" value={percent(p.completeness.mean_ratio)} />
                  <p className="text-xs text-muted-foreground">{p.completeness.complete} complète(s), {p.completeness.partial} partielle(s), {p.completeness.empty} vide(s) sur {p.completeness.invoices}.</p>
                  <Fact label="Confiance OCR moyenne (score du moteur)" value={p.confidence.pages ? scoreLabel(p.confidence.mean_score) : "—"} title="Score natif non calibré : ce n'est pas une probabilité d'exactitude" />
                  <Fact label="Exactitude mesurée" value="Non mesurée en exploitation" />
                </div>
              </Panel>
              <Panel title="Derniers lots reçus" description="Enregistrés par le serveur, tous navigateurs confondus.">
                {!p.jobs ? <Nothing>Les lots ne sont pas filtrables par devise, statut ou source.</Nothing> : p.batches.length === 0 ? <Nothing>Aucun lot sur cette période. <Link className="text-primary underline" to="/documents">Importer des documents</Link></Nothing> : (
                  <ul className="flex flex-col gap-2 text-sm">{p.batches.map((b) => (
                    <li key={b.id}><Link to="/exports" className="flex items-center justify-between gap-2 rounded-lg p-2 hover:bg-muted">
                      <span className="min-w-0"><span className="block truncate font-medium">{b.label || "Lot"}{b.total > 1 ? ` + ${b.total - 1}` : ""}</span><span className="text-xs text-muted-foreground">{relativeTime(b.created_at)}</span></span>
                      <span className="flex shrink-0 gap-1">{b.in_progress > 0 && <Badge tone="info">{b.in_progress} en cours</Badge>}<Badge tone={b.failed ? "danger" : "success"}>{b.succeeded}/{b.total}</Badge></span>
                    </Link></li>
                  ))}</ul>
                )}
              </Panel>
              <Panel title="Activité récente" description="Imports, corrections et décisions.">
                {p.events.length === 0 ? <Nothing>Aucune activité sur cette sélection.</Nothing> : (
                  <ul className="flex flex-col gap-1 text-sm">{p.events.map((e, i) => (
                    <li key={i}><Link to={`/documents/${e.document_id}`} className="flex items-baseline justify-between gap-2 rounded px-1 py-1 hover:bg-muted">
                      <span className="min-w-0 truncate">{EVENTS[e.kind] ?? "Événement"}{e.kind === "correction" && e.detail ? ` : ${fieldLabel(e.detail)}` : ""} · document #{e.document_id}</span>
                      <time className="shrink-0 text-xs text-muted-foreground" dateTime={e.at} title={formatDateTime(e.at)}>{relativeTime(e.at)}</time>
                    </Link></li>
                  ))}</ul>
                )}
              </Panel>
              <Panel title="Smart Matching" description="Rapprochement facture, commande, livraison.">
                {data.matching.invoices === 0 ? <Nothing>Aucun rapprochement enregistré sur cette sélection.</Nothing> : (
                  <>
                    <Donut label="Résultats de rapprochement" data={data.matching.by_status.map((t) => ({ key: t.name, name: MATCHING_STATUS[t.name] ?? t.name, value: t.value, color: MATCHING_COLOR[t.name] ?? PALETTE[0]! }))} />
                    <p className="mt-2 text-sm" data-testid="matching-lines">Lignes comparées : <strong className="tabular">{data.matching.lines.total}</strong> · conformes {data.matching.lines.matched} · avec écart {data.matching.lines.discrepancy} · à revoir {data.matching.lines.to_review}</p>
                    <p className="text-xs text-muted-foreground">Dernier résultat enregistré de chaque facture ({data.matching.invoices}).</p>
                  </>
                )}
                <p className="mt-2 text-sm">Factures avec lignes validées : <strong className="tabular">{p.lines_validated}</strong></p>
                <Button asChild size="sm" variant="outline" className="mt-2"><Link to="/matching"><GitCompare className="h-4 w-4" /> Lancer un rapprochement</Link></Button>
              </Panel>
              <Panel title="État des services" description="Mesuré à l'instant."><ServicesPanel /></Panel>
              <Panel title="Connecteurs" description="Jamais « connecté » sans jeton.">
                {connectors.isError ? <ErrorState error={connectors.error} /> : connectors.isLoading ? <Skeleton className="h-16" /> : (connectors.data ?? []).length === 0 ? (
                  <EmptyState icon={<Plug className="h-8 w-8" />} title="Aucun connecteur configuré" action={<Link className="text-sm text-primary underline" to="/integrations">Ouvrir les intégrations</Link>} />
                ) : (
                  <ul className="flex flex-col gap-3">{connectors.data!.map((c) => (
                    <li key={c.id} className="flex items-center justify-between gap-2 text-sm">
                      <div className="min-w-0"><p className="truncate font-medium">{c.name}</p><p className="text-xs text-muted-foreground">{providerLabel(c.provider)} · dernière synchronisation {relativeTime(c.last_sync_at)}</p></div>
                      <ConnectionBadge state={c.connection} />
                    </li>
                  ))}</ul>
                )}
              </Panel>
            </div>
          )}
          <p className="mt-4 text-xs text-muted-foreground">Données au {formatDate(localDay(new Date()))}, calculées à partir des enregistrements de la base.</p>
        </>
      )}
    </>
  );
}
