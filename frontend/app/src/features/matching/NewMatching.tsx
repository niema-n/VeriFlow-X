import { useMemo, useState } from "react";
import { Link } from "react-router";
import { GitCompare, Wand2 } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/form";
import { useDocuments, useMatchingPreview, useMatchingSuggestion, useRecordMatching, type MatchingSelection } from "@/lib/queries";
import { ResultView } from "./ResultView";

export function NewMatching({ onOpenRun }: { onOpenRun: (runId: number) => void }) {
  const docs = useDocuments();
  const preview = useMatchingPreview();
  const record = useRecordMatching();
  const suggestion = useMatchingSuggestion();
  const [invoice, setInvoice] = useState("");
  const [order, setOrder] = useState("");
  const [extra, setExtra] = useState<number[]>([]);
  const [deliveries, setDeliveries] = useState<number[]>([]);
  const byType = useMemo(() => {
    const list = docs.data ?? [];
    return { invoices: list.filter((d) => d.document_type === "invoice"), orders: list.filter((d) => d.document_type === "purchase_order"), deliveries: list.filter((d) => d.document_type === "delivery_note") };
  }, [docs.data]);
  const missing = [byType.invoices.length === 0 && "facture", byType.orders.length === 0 && "bon de commande"].filter(Boolean);
  /* Toute modification de la sélection efface le résultat affiché : il ne décrirait plus les documents choisis. */
  const changed = () => { preview.reset(); record.reset(); };
  const toggle = (list: number[], set: (v: number[]) => void, id: number, on: boolean) => { changed(); set(on ? [...list, id] : list.filter((x) => x !== id)); };
  const selection = (): MatchingSelection => ({
    invoice_document_id: Number(invoice), purchase_order_document_id: Number(order), delivery_note_document_ids: deliveries,
    ...(extra.length ? { additional_purchase_order_document_ids: extra.filter((id) => id !== Number(order)) } : {}),
  });
  const auto = () => suggestion.mutate(Number(invoice), {
    onSuccess: (s) => {
      if (s.status !== "selected") return;
      changed();
      setOrder(String(s.purchase_order_document_ids[0]));
      setExtra(s.purchase_order_document_ids.slice(1));
      setDeliveries(s.delivery_note_document_ids);
    },
  });

  if (docs.isError) return <ErrorState error={docs.error} onRetry={() => void docs.refetch()} />;
  if (docs.isLoading) return <Skeleton className="h-40" />;
  if (missing.length > 0) {
    return <EmptyState icon={<GitCompare className="h-8 w-8" />} title="Documents manquants pour un rapprochement" action={<Button asChild><Link to="/documents">Importer des documents</Link></Button>}>Il manque au moins un document de type : {missing.join(", ")}.</EmptyState>;
  }
  const otherOrders = byType.orders.filter((d) => String(d.id) !== order);
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card>
        <CardHeader><CardTitle>Sélection des documents</CardTitle><CardDescription>Choisissez une facture puis laissez la sélection automatique relier les documents par le numéro de commande, ou sélectionnez-les vous-même.</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="flex min-w-0 flex-col gap-2">
              <Field label="Facture">{(p) => <Select {...p} value={invoice} onChange={(e) => { changed(); suggestion.reset(); setInvoice(e.target.value); }}><option value="">Choisir…</option>{byType.invoices.map((d) => <option key={d.id} value={d.id}>#{d.id} · {d.supplier}</option>)}</Select>}</Field>
              <div><Button variant="outline" size="sm" disabled={!invoice || suggestion.isPending} onClick={auto} data-testid="suggest-matching"><Wand2 className="h-4 w-4" aria-hidden />{suggestion.isPending ? "Recherche…" : "Sélection automatique"}</Button></div>
            </div>
            <Field label="Bon de commande">{(p) => <Select {...p} value={order} onChange={(e) => { changed(); setOrder(e.target.value); }}><option value="">Choisir…</option>{byType.orders.map((d) => <option key={d.id} value={d.id}>#{d.id} · {d.supplier}</option>)}</Select>}</Field>
          </div>
          {suggestion.data && (
            <Alert tone={suggestion.data.status === "selected" ? "success" : "warning"} title={suggestion.data.status === "selected" ? "Documents sélectionnés" : "Sélection automatique impossible"}>
              <p>{suggestion.data.reason}</p>
              {suggestion.data.status !== "selected" && suggestion.data.candidates.length > 0 && <p className="mt-1">Candidats à vérifier : {suggestion.data.candidates.map((c) => `#${c.document_id}${c.document_number ? ` (${c.document_number})` : ""}`).join(", ")}</p>}
            </Alert>
          )}
          {suggestion.isError && <Alert tone="danger" title="Sélection automatique impossible">{suggestion.error.message}</Alert>}
          {order && otherOrders.length > 0 && (
            <details open={extra.length > 0}>
              <summary className="cursor-pointer text-sm font-medium">Facture couvrant plusieurs commandes ({extra.length})</summary>
              <div className="mt-2 flex max-h-40 flex-col gap-1 overflow-y-auto">
                {otherOrders.map((d) => (
                  <label key={d.id} className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={extra.includes(d.id)} disabled={!extra.includes(d.id) && extra.length >= 4} onChange={(e) => toggle(extra, setExtra, d.id, e.target.checked)} /> Commande supplémentaire #{d.id} · {d.supplier}</label>
                ))}
              </div>
            </details>
          )}
          <fieldset className="flex max-h-48 flex-col gap-1 overflow-y-auto">
            <legend className="mb-1 text-sm font-medium">Bons de livraison</legend>
            {byType.deliveries.length === 0 && <p className="text-sm text-muted-foreground">Aucun bon de livraison enregistré.</p>}
            {byType.deliveries.map((d) => (
              <label key={d.id} className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={deliveries.includes(d.id)} onChange={(e) => toggle(deliveries, setDeliveries, d.id, e.target.checked)} /> #{d.id} · {d.supplier}</label>
            ))}
          </fieldset>
          <p className="text-xs text-muted-foreground">{deliveries.length === 0 ? "Sans bon de livraison : rapprochement à 2 documents (la réception n'est pas vérifiée)." : `Rapprochement à 3 documents avec ${deliveries.length} bon(s) de livraison.`}</p>
          <div className="flex flex-wrap items-center gap-3">
            <Button disabled={!invoice || !order || preview.isPending} onClick={() => { record.reset(); preview.mutate(selection()); }} data-testid="run-matching">{preview.isPending ? "Rapprochement…" : "Lancer le rapprochement"}</Button>
            {preview.data && preview.variables && (
              <>
                <Button variant="outline" disabled={record.isPending || record.isSuccess} onClick={() => record.mutate(preview.variables)} data-testid="record-matching">{record.isPending ? "Enregistrement…" : record.isSuccess ? "Résultat enregistré" : "Enregistrer ce résultat"}</Button>
                <span className="text-xs text-muted-foreground">Alimente le tableau de bord et les anomalies ; n'approuve rien.</span>
              </>
            )}
            {record.data?.run_id !== undefined && <Button variant="ghost" onClick={() => onOpenRun(record.data!.run_id!)}>Ouvrir dans l'historique</Button>}
          </div>
          {preview.isError && <Alert tone="danger" title="Rapprochement impossible">{preview.error.message}</Alert>}
          {record.isError && <Alert tone="danger" title="Enregistrement impossible">{record.error.message}</Alert>}
        </CardContent>
      </Card>
      {preview.data && <ResultView result={record.data ?? preview.data} />}
    </div>
  );
}
