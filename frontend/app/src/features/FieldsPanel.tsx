import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { anomalyLabel, extractionMethodLabel, fieldLabel, scoreLabel, textSourceLabel } from "@/lib/labels";
import { formatAmount } from "@/lib/money";
import type { ExportedInvoiceRecord, ProvenanceField, TextProvenance } from "@/lib/schemas";
import { formatDate, formatDateTime } from "@/lib/utils";

export interface Highlight { page: number; areas: number[][]; label: string }

const AMOUNTS = new Set(["subtotal_ht", "vat_amount", "total_ttc"]);
const TONES: Record<string, "success" | "warning" | "danger" | "neutral" | "info"> = {
  corroborated: "success", extracted: "success", corrected: "info", absent: "neutral", ambiguous: "warning", unreliable: "warning", invalid: "danger",
};

function display(key: string, value: string | null, currency: string | null) {
  if (value === null) return null;
  if (AMOUNTS.has(key)) return formatAmount(value, currency);
  if (key === "invoice_date") return formatDate(value);
  return value;
}

/** Valeurs enregistrées + état de chaque champ, lus en base (aucune réextraction). Aucune zone n'est inventée. */
export function FieldsPanel({ invoice, provenance, onShow }: { invoice: ExportedInvoiceRecord; provenance?: TextProvenance; onShow: (highlight: Highlight) => void }) {
  const views = new Map<string, ProvenanceField>((provenance?.fields ?? []).map((f) => [f.name, f]));
  const computed = provenance?.run?.computed;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone="info">Source : {textSourceLabel(invoice.provenance.text_source)}</Badge>
        <Badge tone="neutral">Méthode : {extractionMethodLabel(invoice.provenance.extraction_method)}</Badge>
        <Badge tone="neutral">Moteur OCR : {invoice.provenance.ocr_engines === null ? "non enregistré" : invoice.provenance.ocr_engines.length ? invoice.provenance.ocr_engines.join(" + ") : "aucun (texte natif)"}</Badge>
        {invoice.provenance.amounts_consistent === false && <Badge tone="danger">Montants incohérents</Badge>}
        {invoice.provenance.amounts_consistent === true && <Badge tone="success">HT + TVA = TTC</Badge>}
      </div>
      <Table aria-label="Champs extraits">
        <THead><TR><TH>Champ</TH><TH>Valeur enregistrée</TH><TH>État et preuve</TH></TR></THead>
        <TBody>
          {(["invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc", "currency"] as const).map((key) => {
            const view = views.get(key);
            const shown = display(key, invoice.fields[key], invoice.fields.currency);
            const proof = view?.evidence;
            const areas = [proof?.label_area, proof?.value_area].filter((a): a is number[] => Array.isArray(a));
            return (
              <TR key={key} data-testid={`field-${key}`}>
                <TD className="font-medium">{fieldLabel(key)}</TD>
                <TD className="tabular">{shown ?? <span className="text-muted-foreground">Non détecté <span className="text-xs">(aucune valeur inventée)</span></span>}</TD>
                <TD>
                  {view ? (
                    <div className="flex flex-col items-start gap-1">
                      <Badge tone={TONES[view.state] ?? "neutral"}>{view.state_label}</Badge>
                      {view.reasons.length > 0 && <ul className="list-disc pl-4 text-xs text-muted-foreground">{view.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
                      {view.correction && <p className="text-xs text-muted-foreground">Valeur lue : {view.correction.old ?? "aucune"} · corrigée par {view.correction.by ?? "?"}</p>}
                      {proof?.label && <p className="text-xs text-muted-foreground">Imprimé : « {proof.label} » → « {proof.raw} »{proof.page ? ` (page ${proof.page})` : ""} · score natif : {scoreLabel(proof.confidence)}</p>}
                      {areas.length > 0 && proof?.page
                        ? <Button size="sm" variant="ghost" aria-label={`Voir ${fieldLabel(key)} sur le document`} onClick={() => onShow({ page: proof.page!, areas, label: fieldLabel(key) })}>Voir sur le document</Button>
                        : shown !== null && <p className="text-xs text-muted-foreground">Zone de preuve indisponible</p>}
                    </div>
                  ) : <span className="text-xs text-muted-foreground">Aucun contrôle enregistré</span>}
                </TD>
              </TR>
            );
          })}
        </TBody>
      </Table>
      {computed && <p className="text-sm" data-testid="computed-value"><Badge tone="info">Calculé</Badge> Somme des lignes : {formatAmount(computed.calculated, invoice.fields.currency)}{computed.differs ? " — diffère du sous-total imprimé" : ""}</p>}
      {invoice.anomalies.length > 0 && <Alert tone="warning" title="Anomalies relevées par l'extraction"><ul className="list-disc pl-5">{invoice.anomalies.map((a) => <li key={a}>{anomalyLabel(a)}</li>)}</ul></Alert>}
      <p className="text-xs text-muted-foreground">Extrait le {formatDateTime(invoice.provenance.extracted_at)}. Les scores sont ceux du moteur OCR : ils mesurent la reconnaissance des caractères, pas la probabilité que la valeur soit exacte.</p>
    </div>
  );
}
