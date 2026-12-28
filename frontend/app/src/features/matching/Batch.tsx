import { Layers } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Stat } from "@/components/status";
import { useMatchingBatch } from "@/lib/queries";
import { StatusBadge } from "./status";

const OUTCOMES: Record<string, { label: string; tone: Tone }> = {
  recorded: { label: "Enregistré", tone: "success" }, unchanged: { label: "Inchangé", tone: "neutral" },
  skipped: { label: "Ignoré", tone: "warning" }, error: { label: "Erreur", tone: "danger" },
};

export function Batch({ onOpenRun }: { onOpenRun: (runId: number) => void }) {
  const batch = useMatchingBatch();
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card>
        <CardHeader><CardTitle>Rapprochement automatique par lots</CardTitle><CardDescription>Traite jusqu'à 50 factures jamais rapprochées, en reliant les documents par le numéro de commande. Une facture sans preuve suffisante est ignorée avec son motif ; rien n'est validé automatiquement.</CardDescription></CardHeader>
        <CardContent>
          <Button disabled={batch.isPending} onClick={() => batch.mutate()} data-testid="batch-matching"><Layers className="h-4 w-4" aria-hidden />{batch.isPending ? "Traitement en cours…" : "Rapprocher les factures non traitées"}</Button>
        </CardContent>
      </Card>
      {batch.isError && <Alert tone="danger" title="Traitement impossible">{batch.error.message}</Alert>}
      {batch.data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Enregistrés" value={batch.data.counts.recorded} />
            <Stat label="Inchangés" value={batch.data.counts.unchanged} />
            <Stat label="Ignorés" value={batch.data.counts.skipped} tone={batch.data.counts.skipped ? "warning" : undefined} />
            <Stat label="Erreurs" value={batch.data.counts.error} tone={batch.data.counts.error ? "danger" : undefined} />
          </div>
          {batch.data.items.length === 0 ? <Alert tone="info">Aucune facture à traiter.</Alert> : (
            <Card>
              <Table aria-label="Résultat du lot">
                <THead><TR><TH>Facture</TH><TH>Traitement</TH><TH>Résultat</TH><TH>Motif</TH><TH /></TR></THead>
                <TBody>{batch.data.items.map((i) => (
                  <TR key={i.invoice_document_id} data-testid="batch-row">
                    <TD className="font-medium">#{i.invoice_document_id}</TD>
                    <TD><Badge tone={OUTCOMES[i.outcome]?.tone ?? "neutral"}>{OUTCOMES[i.outcome]?.label ?? i.outcome}</Badge></TD>
                    <TD>{i.status ? <StatusBadge status={i.status} /> : "—"}</TD><TD className="text-sm">{i.reason}</TD>
                    <TD>{i.run_id !== null && <Button size="sm" variant="outline" onClick={() => onOpenRun(i.run_id!)}>Consulter</Button>}</TD>
                  </TR>
                ))}</TBody>
              </Table>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
