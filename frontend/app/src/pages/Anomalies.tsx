import { anomalyLabel, matchingCodeLabel } from "@/lib/labels";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader, SeverityBadge, Stat } from "@/components/status";
import { deriveAnomalies, type Anomaly } from "@/lib/analytics";
import { inScope, readScope } from "@/lib/anomalyScope";
import { documentTypeLabel, textSourceLabel, validationLabel } from "@/lib/labels";
import { useDocuments, useExport, useMatchingAnomalies } from "@/lib/queries";

const KINDS: Record<Anomaly["kind"], string> = { field: "Champ manquant ou ambigu (OCR / extraction)", financial: "Financière", duplicate: "Doublon", unanalysed: "Document non analysé", review: "Revue" };
const ORDER = { high: 0, medium: 1, low: 2 };

export function Anomalies() {
  const docs = useDocuments();
  const exp = useExport();
  const matching = useMatchingAnomalies();
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState(() => (Object.hasOwn(KINDS, params.get("kind") ?? "") ? params.get("kind")! : ""));
  const [severity, setSeverity] = useState(() => (Object.hasOwn(ORDER, params.get("severity") ?? "") ? params.get("severity")! : ""));
  const [q, setQ] = useState("");
  const search = params.toString();
  const scope = useMemo(() => readScope(new URLSearchParams(search)), [search]);
  const all = useMemo(() => {
    const kept = inScope(exp.data?.invoices ?? [], docs.data ?? [], scope);
    return deriveAnomalies(kept.invoices, kept.documents);
  }, [exp.data, docs.data, scope]);
  const scopeText = [scope.from && `depuis le ${scope.from}`, scope.to && `jusqu'au ${scope.to}`, scope.supplier && `fournisseur ${scope.supplier}`,
    scope.type && documentTypeLabel(scope.type), scope.currency, scope.status && validationLabel(scope.status), scope.source && textSourceLabel(scope.source)].filter(Boolean).join(" · ");
  const shown = all.filter((a) => (!kind || a.kind === kind) && (!severity || a.severity === severity) && (!q || a.message.toLowerCase().includes(q.toLowerCase()) || String(a.documentId) === q.replace("#", ""))).sort((a, b) => ORDER[a.severity] - ORDER[b.severity] || a.documentId - b.documentId);
  // Section distincte : les compteurs ci-dessus restent ceux du tableau de bord.
  const matchingShown = useMemo(() => {
    const kept = new Set(inScope(exp.data?.invoices ?? [], docs.data ?? [], scope).documents.map((d) => d.id));
    return (matching.data?.items ?? []).filter((a) => kept.has(a.document_id));
  }, [matching.data, exp.data, docs.data, scope]);
  const loading = docs.isLoading || exp.isLoading;
  const error = docs.error ?? exp.error;
  return (
    <>
      <PageHeader title="Centre des anomalies" description="Anomalies financières et documentaires relevées par l'extraction (source « api ») ou calculées sur l'ensemble des factures (doublons, champs absents : source « calculé »). Chaque ligne mène au document concerné." />
      {error && !loading && <div className="mb-4"><ErrorState error={error} onRetry={() => { void docs.refetch(); void exp.refetch(); }} /></div>}
      {loading ? <Skeleton className="h-64" /> : (
        <>
          {scopeText && (
            <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-sm" data-testid="anomaly-scope">
              <span>Filtres du tableau de bord : {scopeText}</span>
              <Button variant="ghost" size="sm" onClick={() => setParams({}, { replace: true })}>Retirer</Button>
            </div>
          )}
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
          {matchingShown.length > 0 && (
            <Card className="mt-4">
              <h2 className="p-4 pb-2 text-base font-semibold">Anomalies de rapprochement ({matchingShown.length})</h2>
              <p className="px-4 pb-2 text-xs text-muted-foreground">Dernier rapprochement enregistré de chaque facture, tant qu'il n'est pas validé, rejeté ou annulé.</p>
              <Table aria-label="Anomalies de rapprochement">
                <THead><TR><TH>Gravité</TH><TH>Type</TH><TH>Description</TH><TH>Facture</TH></TR></THead>
                <TBody>{matchingShown.map((a, i) => (
                  <TR key={`${a.run_id}-${i}`} data-testid="matching-anomaly-row"><TD><SeverityBadge severity={a.kind === "discrepancy" ? "high" : "medium"} /></TD><TD className="text-sm">{matchingCodeLabel(a.code)}</TD><TD>{a.message}{a.invoice_line ? ` (ligne ${a.invoice_line})` : ""}</TD><TD><Button asChild size="sm" variant="outline"><Link to={`/matching?run=${a.run_id}`}>#{a.document_id}</Link></Button></TD></TR>
                ))}</TBody>
              </Table>
            </Card>
          )}
        </>
      )}
    </>
  );
}
