import { matchingCodeLabel } from "@/lib/labels";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { GitCompare } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/status";
import { documentTypeLabel } from "@/lib/labels";
import { useDocuments, useMatchingPreview, useRecordMatching } from "@/lib/queries";
import type { MatchingResponse } from "@/lib/schemas";
import type { Tone } from "@/components/ui/badge";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  consistent: { label: "Cohérent", tone: "success" }, matched: { label: "Rapproché", tone: "success" }, ok: { label: "Conforme", tone: "success" }, verified: { label: "Lien vérifié", tone: "success" },
  discrepancies: { label: "Écarts constatés", tone: "danger" }, discrepancy: { label: "Écart", tone: "danger" },
  partial: { label: "Partiel", tone: "warning" }, review: { label: "À revoir", tone: "warning" }, unmatched: { label: "Non rapprochée", tone: "warning" }, not_comparable: { label: "Non comparable", tone: "neutral" },
};
const badge = (s: string) => { const m = STATUS[s]; return <Badge tone={m?.tone ?? "neutral"}>{m?.label ?? s}</Badge>; };
const text = (v: unknown) => (typeof v === "string" || typeof v === "number" ? String(v) : "—");

function Result({ result }: { result: MatchingResponse }) {
  const unmatched = result.lines.filter((l) => l.status === "unmatched" || l.status === "not_comparable");
  return (
    <div className="flex flex-col gap-4" data-testid="matching-result">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">Résultat global :</span>{badge(result.status)}
        <Badge tone="neutral">Approbation financière : {result.financial_approval ? "oui" : "aucune"}</Badge>
        {result.requires_review && <Badge tone="warning">Revue humaine requise</Badge>}
      </div>
      <Alert tone="info">{result.notice}</Alert>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-border p-3"><p className="text-xs text-muted-foreground">Quantités</p><p className="mt-1">{badge(result.summary.quantity_consistency)}</p></div>
        <div className="rounded-lg border border-border p-3"><p className="text-xs text-muted-foreground">Prix</p><p className="mt-1">{badge(result.summary.price_consistency)}</p></div>
        <div className="rounded-lg border border-border p-3"><p className="text-xs text-muted-foreground">Lien entre documents</p><p className="mt-1">{badge(result.summary.document_link.quality)}</p></div>
      </div>
      <section aria-label="Documents rapprochés">
        <h3 className="mb-2 text-sm font-semibold">Documents et liens</h3>
        <Table>
          <THead><TR><TH>Rôle</TH><TH>Document</TH><TH>N°</TH><TH>Référence de commande</TH><TH>Lien</TH></TR></THead>
          <TBody>{result.documents.map((d) => (
            <TR key={`${d.role}-${d.document_id}`}><TD>{documentTypeLabel(d.role)}</TD><TD><Link className="text-primary underline" to={`/documents/${d.document_id}`}>#{d.document_id}</Link></TD><TD>{d.document_number ?? "—"}</TD><TD>{d.order_reference ?? "—"}</TD><TD>{d.link ? badge(d.link) : "—"}{d.link_reason && <span className="block text-xs text-muted-foreground">{d.link_reason}</span>}</TD></TR>
          ))}</TBody>
        </Table>
      </section>
      <section aria-label="Comparaison ligne à ligne">
        <h3 className="mb-2 text-sm font-semibold">Comparaison ligne à ligne ({result.lines.length})</h3>
        <Table>
          <THead><TR><TH>Ligne facture</TH><TH className="text-right">Qté facturée</TH><TH className="text-right">Qté commandée</TH><TH className="text-right">Qté livrée</TH><TH className="text-right">Prix facturé / commandé</TH><TH>Statut</TH><TH>Justification</TH></TR></THead>
          <TBody>{result.lines.map((l) => (
            <TR key={l.invoice_line.line_number} className={l.status === "discrepancy" ? "bg-danger-soft/40" : ""}>
              <TD><span className="font-medium">{l.invoice_line.line_number}. {l.invoice_line.reference ?? ""}</span><span className="block text-xs text-muted-foreground">{l.invoice_line.description ?? "—"}</span></TD>
              <TD className="tabular text-right">{text(l.invoice_line.quantity)}</TD>
              <TD className="tabular text-right">{l.order_lines.length ? l.order_lines.map((o) => text(o.ordered_quantity)).join(" + ") : "—"}</TD>
              <TD className="tabular text-right">{l.delivery_lines.length ? l.delivery_lines.map((d) => text(d.delivered_quantity)).join(" + ") : "—"}</TD>
              <TD className="tabular text-right">{text(l.invoice_line.unit_price)} / {l.order_lines.length ? text(l.order_lines[0].unit_price) : "—"}</TD>
              <TD>{badge(l.status)}{l.requires_review && <Badge tone="warning" className="ml-1">Revue</Badge>}</TD>
              <TD className="max-w-xs text-xs">{l.justification.length ? l.justification.join(" ") : "—"}{l.differences && Object.keys(l.differences).length > 0 && <span className="block font-mono text-[11px] text-muted-foreground">{Object.entries(l.differences).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}</span>}</TD>
            </TR>
          ))}</TBody>
        </Table>
      </section>
      {result.anomalies.length > 0 ? (
        <Alert tone="danger" title={`${result.anomalies.length} anomalie(s) de rapprochement`}>
          <ul className="list-disc pl-5" data-testid="matching-anomalies">{result.anomalies.map((a, i) => <li key={i}><strong>{matchingCodeLabel(a.code)}</strong>{a.invoice_line ? ` (ligne ${a.invoice_line})` : ""} : {a.message}</li>)}</ul>
        </Alert>
      ) : <Alert tone="success">Aucune anomalie de rapprochement.</Alert>}
      {(unmatched.length > 0 || result.impossible_checks.length > 0) && (
        <Alert tone="warning" title="Éléments non rapprochables">
          <ul className="list-disc pl-5">
            {unmatched.map((l) => <li key={l.invoice_line.line_number}>Ligne {l.invoice_line.line_number} : aucun rapprochement possible ({l.status}).</li>)}
            {result.impossible_checks.map((c, i) => <li key={i}>{typeof c === "string" ? c : JSON.stringify(c)}</li>)}
          </ul>
        </Alert>
      )}
    </div>
  );
}

export function Matching() {
  const docs = useDocuments();
  const preview = useMatchingPreview();
  const record = useRecordMatching();
  const [invoice, setInvoice] = useState("");
  const [order, setOrder] = useState("");
  const [deliveries, setDeliveries] = useState<number[]>([]);
  const byType = useMemo(() => {
    const list = docs.data ?? [];
    return { invoices: list.filter((d) => d.document_type === "invoice"), orders: list.filter((d) => d.document_type === "purchase_order"), deliveries: list.filter((d) => d.document_type === "delivery_note") };
  }, [docs.data]);
  const ready = invoice && order && deliveries.length > 0;
  const missing = [byType.invoices.length === 0 && "facture", byType.orders.length === 0 && "bon de commande", byType.deliveries.length === 0 && "bon de livraison"].filter(Boolean);

  return (
    <>
      <PageHeader title="Smart Matching" description="Rapprochement d'une facture avec son bon de commande et ses bons de livraison : montants, quantités et prix sont comparés ligne à ligne. L'aperçu n'écrit rien et n'approuve rien ; l'enregistrement du résultat est un geste distinct." />
      {docs.isError ? <ErrorState error={docs.error} onRetry={() => void docs.refetch()} /> : docs.isLoading ? <Skeleton className="h-40" /> : missing.length > 0 ? (
        <EmptyState icon={<GitCompare className="h-8 w-8" />} title="Documents manquants pour un rapprochement" action={<Button asChild><Link to="/documents">Importer des documents</Link></Button>}>Il manque au moins un document de type : {missing.join(", ")}.</EmptyState>
      ) : (
        <Card>
          <CardHeader><CardTitle>Sélection des documents</CardTitle><CardDescription>Un bon de commande, au moins un bon de livraison.</CardDescription></CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Facture">{(p) => <Select {...p} value={invoice} onChange={(e) => setInvoice(e.target.value)}><option value="">Choisir…</option>{byType.invoices.map((d) => <option key={d.id} value={d.id}>#{d.id} · {d.supplier}</option>)}</Select>}</Field>
              <Field label="Bon de commande">{(p) => <Select {...p} value={order} onChange={(e) => setOrder(e.target.value)}><option value="">Choisir…</option>{byType.orders.map((d) => <option key={d.id} value={d.id}>#{d.id} · {d.supplier}</option>)}</Select>}</Field>
            </div>
            <fieldset className="flex flex-col gap-1">
              <legend className="mb-1 text-sm font-medium">Bons de livraison</legend>
              {byType.deliveries.map((d) => (
                <label key={d.id} className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={deliveries.includes(d.id)} onChange={(e) => setDeliveries(e.target.checked ? [...deliveries, d.id] : deliveries.filter((x) => x !== d.id))} /> #{d.id} · {d.supplier}</label>
              ))}
            </fieldset>
            <div><Button disabled={!ready || preview.isPending} onClick={() => { record.reset(); preview.mutate({ invoice_document_id: Number(invoice), purchase_order_document_id: Number(order), delivery_note_document_ids: deliveries }); }} data-testid="run-matching">{preview.isPending ? "Rapprochement…" : "Lancer le rapprochement"}</Button></div>
            {preview.isError && <Alert tone="danger" title="Rapprochement impossible">{preview.error.message}</Alert>}
            {preview.data && (
              <div className="flex flex-wrap items-center gap-3">
                <Button variant="outline" disabled={record.isPending || record.isSuccess} onClick={() => record.mutate(preview.variables)} data-testid="record-matching">{record.isPending ? "Enregistrement…" : record.isSuccess ? "Résultat enregistré" : "Enregistrer ce résultat"}</Button>
                <span className="text-xs text-muted-foreground">Alimente les statistiques du tableau de bord ; n'approuve rien.</span>
              </div>
            )}
            {record.isError && <Alert tone="danger" title="Enregistrement impossible">{record.error.message}</Alert>}
            {preview.data && <Result result={record.data ?? preview.data} />}
          </CardContent>
        </Card>
      )}
    </>
  );
}
