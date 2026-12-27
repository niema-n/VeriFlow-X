import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress, Spinner } from "@/components/ui/feedback";
import { useBatch, useBatchItems, useExport } from "@/lib/queries";
import { anomalyLabel } from "@/lib/labels";
import { formatAmount } from "@/lib/money";

export interface Sent { batchId: string; name: string; at: number }

/** Traitement OCR des captures transmises, suivi sans interrompre la vidéo : progression, champs lus et anomalies. */
export function CaptureResults({ sent }: { sent: Sent[] }) {
  if (sent.length === 0) return null;
  return (
    <Card>
      <CardHeader><CardTitle>Résultats OCR ({sent.length})</CardTitle><CardDescription>Chaque capture transmise devient un document à revoir.</CardDescription></CardHeader>
      <CardContent><ul className="flex flex-col gap-3" data-testid="capture-results">{sent.map((s) => <Result key={s.batchId} sent={s} />)}</ul></CardContent>
    </Card>
  );
}

function Result({ sent }: { sent: Sent }) {
  const batch = useBatch(sent.batchId);
  const items = useBatchItems(sent.batchId);
  const invoices = useExport(false);
  const item = items.data?.items[0];
  const finished = item?.status === "succeeded" || item?.status === "failed";
  const [seconds, setSeconds] = useState<number | null>(null);
  const invoice = invoices.data?.invoices.find((i) => i.document_id === item?.document_id);
  const refetch = invoices.refetch;
  useEffect(() => {
    if (!finished) return;
    setSeconds(Math.round((Date.now() - sent.at) / 1000));
    void refetch();
  }, [finished, sent.at, refetch]);
  const fields: [string, string | null | undefined][] = invoice ? [["Fournisseur lu", invoice.fields.supplier], ["N° de facture", invoice.fields.invoice_number],
    ["Date", invoice.fields.invoice_date], ["Total TTC", invoice.fields.total_ttc ? formatAmount(invoice.fields.total_ttc, invoice.fields.currency) : null]] : [];
  return (
    <li className="rounded-lg border border-border p-3 text-sm" data-testid="capture-result">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="truncate font-medium">{sent.name}</span>
        {item?.status === "failed" ? <Badge tone="danger">En échec</Badge> : finished ? <Badge tone="success">Lu en {seconds} s</Badge> : <Spinner label="Lecture OCR en cours…" />}
      </div>
      {!finished && <Progress value={batch.data ? batch.data.counts.succeeded + batch.data.counts.failed : 0} max={batch.data?.total || 1} label={`Traitement de ${sent.name}`} />}
      {item?.error && <p className="text-danger">{item.error}</p>}
      {invoice && (
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
          {fields.map(([k, v]) => <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd>{v ?? <span className="text-muted-foreground">non retenu</span>}</dd></div>)}
        </dl>
      )}
      {invoice && (invoice.open_anomalies?.length ?? 0) > 0 && <ul className="mt-2 list-disc pl-5 text-warning">{invoice.open_anomalies!.map((a) => <li key={a}>{anomalyLabel(a)}</li>)}</ul>}
      {item?.document_id && <Link className="mt-2 inline-block text-primary underline" to={`/documents/${item.document_id}`}>Ouvrir le document #{item.document_id}</Link>}
    </li>
  );
}
