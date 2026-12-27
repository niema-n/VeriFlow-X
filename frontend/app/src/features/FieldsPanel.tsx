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

/** Recoupement des montants LUS : le TTC attendu est calculé, il n'est jamais enregistré à la place du TTC imprimé. */
function TotalsCheck({ checks }: { checks: NonNullable<TextProvenance["checks"]> }) {
  const amount = (value: string) => formatAmount(value, checks.currency);
  const gap = Number(checks.gap);
  const rows: [string, string, string][] = [
    ["HT lu", amount(checks.subtotal_ht), "lu sur le document"], ["TVA lue", amount(checks.vat_amount), "lue sur le document"],
    ["TTC imprimé", amount(checks.total_ttc), "lu sur le document"], ["TTC attendu", amount(checks.expected_total_ttc), "calculé : HT lu + TVA lue"],
    ["Écart", `${gap > 0 ? "+" : ""}${amount(checks.gap)}`, "TTC imprimé − TTC attendu"],
  ];
  return (
    <Alert tone="danger" title="Les montants lus ne concordent pas">
      <dl className="grid grid-cols-[auto_auto_1fr] items-baseline gap-x-4 gap-y-1" data-testid="totals-check">
        {rows.map(([label, value, origin]) => <div key={label} className="contents"><dt className="font-medium">{label}</dt><dd className="tabular text-right font-semibold">{value}</dd><dd className="text-xs opacity-80">{origin}</dd></div>)}
      </dl>
      <p className="mt-2 text-xs">Aucun montant n'est corrigé automatiquement. Vérifiez le document puis corrigez, ou rejetez la facture, dans « Revue humaine ».</p>
    </Alert>
  );
}

/** Valeurs lues et retenues, lues en base (aucune réextraction). Aucune zone n'est inventée. */
export function FieldsPanel({ invoice, provenance, enteredSupplier, onShow }: { invoice: ExportedInvoiceRecord; provenance?: TextProvenance; enteredSupplier?: string; onShow: (highlight: Highlight) => void }) {
  const views = new Map<string, ProvenanceField>((provenance?.fields ?? []).map((f) => [f.name, f]));
  const computed = provenance?.run?.computed;
  const open = invoice.open_anomalies ?? invoice.anomalies;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone="info">Source : {textSourceLabel(invoice.provenance.text_source)}</Badge>
        <Badge tone="neutral">Méthode : {extractionMethodLabel(invoice.provenance.extraction_method)}</Badge>
        <Badge tone="neutral">Moteur OCR : {invoice.provenance.ocr_engines === null ? "non enregistré" : invoice.provenance.ocr_engines.length ? invoice.provenance.ocr_engines.join(" + ") : "aucun (texte natif)"}</Badge>
        {invoice.provenance.amounts_consistent === false && <Badge tone="danger">Montants incohérents</Badge>}
        {invoice.provenance.amounts_consistent === true && <Badge tone="success">HT + TVA = TTC</Badge>}
      </div>
      {provenance?.checks && !provenance.checks.consistent && <TotalsCheck checks={provenance.checks} />}
      <Table aria-label="Champs extraits">
        <THead><TR><TH>Champ</TH><TH>Valeur retenue</TH><TH>Lecture, état et preuve</TH></TR></THead>
        <TBody>
          {(["invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc", "currency"] as const).map((key) => {
            const view = views.get(key);
            const currency = invoice.fields.currency ?? provenance?.checks?.currency ?? null;
            const shown = display(key, invoice.fields[key], currency);
            const read = view?.read_value ?? null;
            const proof = view?.proof;
            return (
              <TR key={key} data-testid={`field-${key}`}>
                <TD className="font-medium">{fieldLabel(key)}</TD>
                <TD className="tabular">
                  {shown ?? (read !== null ? <span className="text-muted-foreground">Non retenu <span className="text-xs">(voir la lecture)</span></span>
                    : <span className="text-muted-foreground">Non détecté <span className="text-xs">(aucune valeur inventée)</span></span>)}
                  {key === "supplier" && enteredSupplier && <span className="mt-1 block text-xs text-muted-foreground">Saisi à l'import : {enteredSupplier}</span>}
                </TD>
                <TD>
                  {view ? (
                    <div className="flex flex-col items-start gap-1">
                      <Badge tone={TONES[view.state] ?? "neutral"}>{view.state_label}</Badge>
                      {read !== null && read !== invoice.fields[key] && <p className="text-xs">Lu sur le document : <strong className="tabular">{display(key, read, currency)}</strong>{shown === null ? " — rejeté par les contrôles" : ""}</p>}
                      {view.reasons.length > 0 && <ul className="list-disc pl-4 text-xs text-muted-foreground">{view.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
                      {view.correction && <p className="text-xs text-muted-foreground">Avant correction : {view.correction.old ?? "aucune"} · par {view.correction.by ?? "?"}</p>}
                      {proof?.kind === "printed" && proof.label && <p className="text-xs text-muted-foreground">Imprimé : « {proof.label} » → « {proof.raw} » (page {proof.page}) · score natif : {scoreLabel(proof.confidence)}</p>}
                      {proof?.kind === "located" && <p className="text-xs text-muted-foreground">Retrouvé dans le texte lu (page {proof.page}) : « {proof.line} » · score natif : {scoreLabel(proof.confidence)}</p>}
                      {proof
                        ? <Button size="sm" variant="ghost" aria-label={`Voir ${fieldLabel(key)} sur le document`} onClick={() => onShow({ page: proof.page, areas: proof.areas, label: fieldLabel(key) })}>Voir sur le document</Button>
                        : (shown !== null || read !== null) && <p className="text-xs text-muted-foreground">Zone de preuve indisponible</p>}
                    </div>
                  ) : <span className="text-xs text-muted-foreground">Aucun contrôle enregistré</span>}
                </TD>
              </TR>
            );
          })}
        </TBody>
      </Table>
      {computed && <p className="text-sm" data-testid="computed-value"><Badge tone="info">Calculé</Badge> Somme des lignes : {formatAmount(computed.calculated, invoice.fields.currency ?? provenance?.checks?.currency ?? null)}{computed.differs ? " — diffère du sous-total imprimé" : ""}</p>}
      {open.length > 0 && <Alert tone="warning" title="Anomalies ouvertes"><ul className="list-disc pl-5">{open.map((a) => <li key={a}>{anomalyLabel(a)}</li>)}</ul></Alert>}
      <p className="text-xs text-muted-foreground">Extrait le {formatDateTime(invoice.provenance.extracted_at)}. Les scores sont ceux du moteur OCR : ils mesurent la reconnaissance des caractères, pas la probabilité que la valeur soit exacte.</p>
    </div>
  );
}
