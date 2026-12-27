import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/feedback";
import { request } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toCsv } from "@/lib/csv";
import { downloadDocument, keys } from "@/lib/queries";
import type { DocumentRecord, ExportedInvoiceRecord } from "@/lib/schemas";
import { downloadBlob } from "@/lib/utils";

interface Row { doc: DocumentRecord; inv?: ExportedInvoiceRecord }

/** Actions sur la sélection. Aucune approbation groupée : la décision financière reste unitaire et motivée. */
export function BulkBar({ selected, onClear }: { selected: Row[]; onClear: () => void }) {
  const { can } = useAuth();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<string[]>([]);
  if (selected.length === 0 && report.length === 0) return null;
  const invoices = selected.filter((r) => r.doc.document_type === "invoice");

  const reanalyze = async () => {
    setBusy(true);
    const lines: string[] = [];
    for (const { doc } of invoices) {
      try {
        await request("POST", `/documents/${doc.id}/analyze-and-save`, z.looseObject({ document_id: z.number() }));
        lines.push(`#${doc.id} : analyse relancée`);
      } catch (e) {
        lines.push(`#${doc.id} : refusée (${e instanceof Error ? e.message : "erreur"})`);
      }
      setReport([...lines]);
    }
    await client.invalidateQueries({ queryKey: keys.export });
    await client.invalidateQueries({ queryKey: keys.documents });
    setBusy(false);
  };
  const exportCsv = () => downloadBlob(toCsv([
    ["document", "type", "fournisseur saisi", "fournisseur lu", "numero", "date", "total ttc", "devise", "validation"],
    ...selected.map(({ doc, inv }) => [doc.id, doc.document_type, doc.supplier, inv?.fields.supplier, inv?.fields.invoice_number, inv?.fields.invoice_date, inv?.fields.total_ttc, inv?.fields.currency, inv?.validation.status]),
  ]), "selection-documents.csv");
  const originals = async () => {
    setBusy(true);
    for (const { doc } of selected) {
      const { blob } = await downloadDocument(doc.id);
      downloadBlob(blob, `document-${doc.id}.${blob.type === "application/pdf" ? "pdf" : blob.type === "image/png" ? "png" : "jpg"}`);
    }
    setBusy(false);
  };

  return (
    <div className="mb-3 flex flex-col gap-2" data-testid="bulk-bar">
      {selected.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <strong>{selected.length} sélectionné(s)</strong>
          {can("documents:write") && <Button size="sm" variant="outline" disabled={busy || invoices.length === 0} onClick={() => void reanalyze()}>Relancer l'analyse ({invoices.length})</Button>}
          <Button size="sm" variant="outline" disabled={busy} onClick={exportCsv}>Exporter la sélection (CSV)</Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void originals()}>Télécharger les originaux</Button>
          <Button size="sm" variant="ghost" onClick={() => { onClear(); setReport([]); }}>Désélectionner</Button>
        </div>
      )}
      {report.length > 0 && <Alert tone="info" title="Résultat de la relance"><ul className="list-disc pl-5" data-testid="bulk-report">{report.map((l) => <li key={l}>{l}</li>)}</ul></Alert>}
    </div>
  );
}
