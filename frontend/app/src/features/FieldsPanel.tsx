import { AnomalyList } from "@/features/AnomalyList";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { extractionMethodLabel, fieldLabel, scoreLabel, textSourceLabel } from "@/lib/labels";
import { formatAmount } from "@/lib/money";
import type { ExportedInvoiceRecord, ProvenanceField, TextProvenance } from "@/lib/schemas";
import { formatDate, formatDateTime } from "@/lib/utils";

export interface Highlight { page: number; areas: number[][]; label: string }

const AMOUNTS = new Set(["subtotal_ht", "vat_amount", "total_ttc"]);
const TONES: Record<string, "success" | "warning" | "danger" | "neutral" | "info"> = {
  corroborated: "success", extracted: "success", corrected: "info", absent: "neutral", ambiguous: "warning", unreliable: "warning", invalid: "danger", not_applicable: "neutral",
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

/** Ventilation par taux : ce qui est imprimé, ce qui est calculé, et les écarts. */
function VatBreakdown({ vat, currency }: { vat: NonNullable<TextProvenance["vat"]>; currency: string | null }) {
  const amount = (value: string | null) => (value === null ? "—" : formatAmount(value, currency));
  const status = { ok: ["success", "Conforme"], mismatch: ["danger", "Écart"], incomplete: ["neutral", "Non vérifiable"] } as const;
  return (
    <section aria-label="Ventilation de la TVA" className="rounded-xl border border-border p-3">
      <h3 className="mb-2 text-sm font-semibold">TVA par taux</h3>
      <Table aria-label="TVA par taux">
        <THead><TR><TH>Taux</TH><TH className="text-right">Base</TH><TH className="text-right">TVA imprimée</TH><TH className="text-right">TVA calculée</TH><TH className="text-right">Écart</TH><TH>Contrôle</TH></TR></THead>
        <TBody>{vat.rates.map((r) => (
          <TR key={r.rate}><TD className="tabular">{r.rate.replace(".", ",")} %</TD>
            <TD className="tabular text-right">{amount(r.base)}{r.base !== null && r.base_source === "computed" && <span className="block text-xs text-muted-foreground">calculée</span>}</TD>
            <TD className="tabular text-right">{amount(r.vat)}</TD><TD className="tabular text-right">{amount(r.expected_vat)}</TD><TD className="tabular text-right">{amount(r.gap)}</TD>
            <TD><Badge tone={status[r.status][0]}>{status[r.status][1]}</Badge></TD></TR>
        ))}</TBody>
      </Table>
      <ul className="mt-2 flex flex-col gap-1 text-xs">
        {vat.exempt_base !== null && <li>Part exonérée imprimée : {amount(vat.exempt_base)}</li>}
        {vat.discount !== null && <li>Remise imprimée : {amount(vat.discount)}</li>}
        {vat.fees !== null && <li>Frais imprimés : {amount(vat.fees)}</li>}
        {vat.computed_vat_total !== null && <li>Total TVA calculé : {amount(vat.computed_vat_total)}</li>}
        {vat.checks.map((c) => <li key={c.label} className={c.ok ? "" : "font-semibold text-danger"}>{c.label} : {c.ok ? "conforme" : `écart de ${amount(c.gap)} (imprimé ${amount(c.printed)}, calculé ${amount(c.computed)})`}</li>)}
      </ul>
    </section>
  );
}

/** Valeurs lues et retenues, lues en base (aucune réextraction). Aucune zone n'est inventée. */
const REFERENCE_LABELS: Record<string, string> = { client_reference: "Référence client", contract_reference: "Contrat", meter_reference: "Compteur" };

export function FieldsPanel({ invoice, provenance, enteredSupplier, onShow }: { invoice: ExportedInvoiceRecord; provenance?: TextProvenance; enteredSupplier?: string; onShow: (highlight: Highlight) => void }) {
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
      {provenance?.other_taxes && (
        <div className="rounded-lg border border-border p-3 text-sm" data-testid="other-taxes">
          <p><span className="font-semibold">Autres taxes lues : {formatAmount(provenance.other_taxes.value, invoice.fields.currency)}</span> <span className="text-muted-foreground">(distinctes de la TVA)</span></p>
          <p className="text-xs text-muted-foreground">Imprimé : « {provenance.other_taxes.label ?? "—"} » → « {provenance.other_taxes.raw ?? "—"} »{provenance.other_taxes.page ? ` (page ${provenance.other_taxes.page})` : ""}</p>
          {provenance.other_taxes.explains_gap && <p className="text-xs">Elles correspondent à l'écart entre HT + TVA et le TTC. L'anomalie reste à traiter par une personne.</p>}
        </div>
      )}
      {provenance?.references && provenance.references.length > 0 && (
        <div className="rounded-lg border border-border p-3 text-sm" data-testid="references">
          <p className="font-semibold">Autres références lues <span className="font-normal text-muted-foreground">(à titre d'information, distinctes du numéro de facture)</span></p>
          <ul>{provenance.references.map((r) => <li key={r.kind}>{REFERENCE_LABELS[r.kind] ?? r.kind} : <strong className="tabular">{r.value}</strong> <span className="text-xs text-muted-foreground">(page {r.page})</span></li>)}</ul>
        </div>
      )}
      {provenance?.vat && provenance.vat.rates.length > 0 && <VatBreakdown vat={provenance.vat} currency={invoice.fields.currency ?? provenance.checks?.currency ?? null} />}
      {computed && <p className="text-sm" data-testid="computed-value"><Badge tone="info">Calculé</Badge> Somme des lignes : {formatAmount(computed.calculated, invoice.fields.currency ?? provenance?.checks?.currency ?? null)}{computed.differs ? " — diffère du sous-total imprimé" : ""}</p>}
      <AnomalyList invoice={invoice} />
      <p className="text-xs text-muted-foreground">Extrait le {formatDateTime(invoice.provenance.extracted_at)}. Les scores sont ceux du moteur OCR : ils mesurent la reconnaissance des caractères, pas la probabilité que la valeur soit exacte.</p>
    </div>
  );
}
