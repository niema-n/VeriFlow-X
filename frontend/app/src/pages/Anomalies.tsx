import { anomalyLabel } from "@/lib/labels";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader, SeverityBadge, Stat } from "@/components/status";
import { deriveAnomalies, type Anomaly } from "@/lib/analytics";
import { useDocuments, useExport } from "@/lib/queries";

const KINDS: Record<Anomaly["kind"], string> = { field: "Champ manquant ou ambigu (OCR / extraction)", financial: "Financière", duplicate: "Doublon", unanalysed: "Document non analysé", review: "Revue" };
const ORDER = { high: 0, medium: 1, low: 2 };

export function Anomalies() {
  const docs = useDocuments();
  const exp = useExport();
  const [kind, setKind] = useState("");
  const [severity, setSeverity] = useState("");
  const [q, setQ] = useState("");
  const all = useMemo(() => deriveAnomalies(exp.data?.invoices ?? [], docs.data ?? []), [exp.data, docs.data]);
  const shown = all.filter((a) => (!kind || a.kind === kind) && (!severity || a.severity === severity) && (!q || a.message.toLowerCase().includes(q.toLowerCase()) || String(a.documentId) === q.replace("#", ""))).sort((a, b) => ORDER[a.severity] - ORDER[b.severity] || a.documentId - b.documentId);
  const loading = docs.isLoading || exp.isLoading;
  const error = docs.error ?? exp.error;
  return (
    <>
      <PageHeader title="Centre des anomalies" description="Anomalies financières et documentaires relevées par l'extraction (source « api ») ou calculées sur l'ensemble des factures (doublons, champs absents : source « calculé »). Chaque ligne mène au document concerné." />
      {error && !loading && <div className="mb-4"><ErrorState error={error} onRetry={() => { void docs.refetch(); void exp.refetch(); }} /></div>}
      {loading ? <Skeleton className="h-64" /> : (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Total" value={all.length} />
            <Stat label="Gravité élevée" value={all.filter((a) => a.severity === "high").length} tone={all.some((a) => a.severity === "high") ? "danger" : undefined} />
            <Stat label="Doublons probables" value={all.filter((a) => a.kind === "duplicate").length} />
            <Stat label="Champs à vérifier" value={all.filter((a) => a.kind === "field").length} />
          </div>
          <div className="mb-3 flex flex-wrap items-end gap-3">
            <div className="min-w-56 flex-1"><label htmlFor="aq" className="mb-1 block text-sm font-medium">Recherche</label><Input id="aq" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Message ou n° de document" /></div>
            <div><label htmlFor="ak" className="mb-1 block text-sm font-medium">Type</label><Select id="ak" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">Tous</option>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></div>
            <div><label htmlFor="as" className="mb-1 block text-sm font-medium">Gravité</label><Select id="as" value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="">Toutes</option><option value="high">Élevée</option><option value="medium">Moyenne</option><option value="low">Faible</option></Select></div>
            {(kind || severity || q) && <Button variant="ghost" onClick={() => { setKind(""); setSeverity(""); setQ(""); }}>Réinitialiser</Button>}
          </div>
          {shown.length === 0 ? <EmptyState icon={<ShieldCheck className="h-8 w-8" />} title={all.length === 0 ? "Aucune anomalie" : "Aucun résultat"}>{all.length === 0 ? "Aucune anomalie n'est relevée sur les documents actuellement enregistrés." : "Aucune anomalie ne correspond aux filtres."}</EmptyState> : (
            <Card>
              <Table aria-label="Anomalies">
                <THead><TR><TH>Gravité</TH><TH>Type</TH><TH>Description</TH><TH>Source</TH><TH>Document</TH></TR></THead>
                <TBody>{shown.map((a) => (
                  <TR key={a.id} data-testid="anomaly-row"><TD><SeverityBadge severity={a.severity} /></TD><TD className="text-sm">{KINDS[a.kind]}</TD><TD>{anomalyLabel(a.message)}</TD><TD><Badge tone={a.source === "api" ? "info" : "neutral"}>{a.source}</Badge></TD><TD><Button asChild size="sm" variant="outline"><Link to={`/documents/${a.documentId}`}>#{a.documentId}</Link></Button></TD></TR>
                ))}</TBody>
              </Table>
              <p className="border-t border-border p-3 text-xs text-muted-foreground">{shown.length} anomalie(s) affichée(s) sur {all.length}.</p>
            </Card>
          )}
        </>
      )}
    </>
  );
}
