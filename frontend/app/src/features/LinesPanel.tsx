import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { formatAmount } from "@/lib/money";
import type { LineItemsResponse, ProcurementResponse } from "@/lib/schemas";

type Extraction = LineItemsResponse["extraction"] | ProcurementResponse["extraction"];

const text = (v: unknown): string | null => (typeof v === "string" || typeof v === "number" ? String(v) : null);

const STATUS_LABELS: Record<string, string> = {
  complete: "complète", partial: "partielle", qualified: "recoupée", review_required: "à vérifier", abstained: "abstention",
};

export function LinesPanel({ extraction, currency }: { extraction: Extraction; currency?: string | null }) {
  const cur = currency ?? text(extraction.currency);
  const message = text(extraction.message) ?? text(extraction.abstention_reason);
  const documentNumber = text((extraction as { document_number?: unknown }).document_number);
  const qualification = (extraction as { qualification?: { status?: string } }).qualification;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={extraction.status === "complete" || extraction.status === "qualified" ? "success" : "warning"}>Extraction des lignes : {STATUS_LABELS[String(extraction.status)] ?? String(extraction.status)}</Badge>
        {documentNumber && <Badge tone="neutral">N° {documentNumber}</Badge>}
      </div>
      {message && <Alert tone="warning" title="Abstention de l'extraction">{message}</Alert>}
      {qualification && <Alert tone={qualification.status === "qualified" ? "info" : "warning"} title={qualification.status === "qualified" ? "Lignes lues par OCR, arithmétique recoupée" : "Lignes lues par OCR, à vérifier sur le document"}>Proposition en lecture seule : ni enregistrée ni utilisée par le rapprochement.</Alert>}
      {extraction.lines.length === 0 ? <p className="text-sm text-muted-foreground">Aucune ligne extraite (aucune ligne n'est inventée).</p> : (
        <Table aria-label="Lignes extraites">
          <THead><TR><TH>#</TH><TH>Référence</TH><TH>Désignation</TH><TH className="text-right">Qté</TH><TH className="text-right">P.U.</TH><TH className="text-right">Montant</TH><TH>Contrôles</TH></TR></THead>
          <TBody>
            {extraction.lines.map((l) => {
              const quantity = "quantity" in l ? l.quantity : "ordered_quantity" in l ? (l.ordered_quantity ?? l.delivered_quantity) : l.delivered_quantity;
              const issues = "issues" in l && Array.isArray(l.issues) ? l.issues : [];
              const arithmetic = "checks" in l && l.checks && typeof l.checks === "object" && "arithmetic" in l.checks ? (l.checks as { arithmetic?: { status?: string } }).arithmetic?.status : undefined;
              return (
                <TR key={l.line_number}>
                  <TD className="tabular">{l.line_number}</TD><TD>{text(l.reference) ?? "—"}</TD><TD>{text(l.description) ?? "—"}</TD>
                  <TD className="tabular text-right">{text(quantity) ?? "—"}</TD><TD className="tabular text-right">{formatAmount(text(l.unit_price), cur)}</TD><TD className="tabular text-right">{formatAmount(text(l.line_total), cur)}</TD>
                  <TD>{arithmetic ? <Badge tone={arithmetic === "ok" ? "success" : "danger"}>Arithmétique : {arithmetic}</Badge> : <span className="text-muted-foreground">—</span>}{issues.length > 0 && <span className="block text-xs text-warning">{issues.length} point(s) à vérifier</span>}</TD>
                </TR>
              );
            })}
          </TBody>
        </Table>
      )}
    </div>
  );
}
