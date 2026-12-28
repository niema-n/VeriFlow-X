import { Fragment, useState } from "react";
import { Link } from "react-router";
import { ChevronDown, ChevronRight, FileText, PackageCheck, ShoppingCart } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Stat } from "@/components/status";
import { documentTypeLabel, matchingCodeLabel } from "@/lib/labels";
import type { MatchingResponse } from "@/lib/schemas";
import { cn } from "@/lib/utils";
import { METHODS, ScoreBar, StatusBadge } from "./status";

type Line = MatchingResponse["lines"][number];
const text = (v: unknown) => (typeof v === "string" || typeof v === "number" ? String(v) : "—");
/** Met la cellule en évidence selon le pire des contrôles qui la concernent. */
const cell = (line: Line, ...names: string[]) => {
  const found = names.map((n) => line.checks?.[n]?.status);
  return cn("tabular text-right", found.includes("discrepancy") ? "bg-danger-soft font-semibold text-danger" : found.some((s) => s === "review" || s === "not_checkable") ? "bg-warning-soft text-warning" : "");
};
const ICONS: Record<string, typeof FileText> = { invoice: FileText, purchase_order: ShoppingCart, delivery_note: PackageCheck };
const MISSING: Record<string, string> = { delivery_note: "bon de livraison", purchase_order: "bon de commande" };

function LineRows({ line }: { line: Line }) {
  const [open, setOpen] = useState(false);
  const orders = line.order_lines.length ? line.order_lines : (line.suggested_order_lines ?? []);
  const n = line.invoice_line.line_number;
  return (
    <Fragment>
      <TR data-testid="matching-line">
        <TD>
          <button type="button" className="flex cursor-pointer items-start gap-2 text-left" aria-expanded={open} aria-label={`Explication de la ligne ${n}`} onClick={() => setOpen(!open)}>
            {open ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
            <span><span className="font-medium">{n}. {line.invoice_line.reference ?? ""}</span><span className="block text-xs text-muted-foreground">{line.invoice_line.description ?? "—"}</span></span>
          </button>
        </TD>
        <TD className={cell(line, "invoiced_vs_ordered", "invoiced_vs_delivered")}>{text(line.invoice_line.quantity)}</TD>
        <TD className={cell(line, "delivered_vs_ordered")}>{orders.length ? orders.map((o) => text(o.ordered_quantity)).join(" + ") : "—"}</TD>
        <TD className={cell(line, "invoiced_vs_delivered", "delivered_vs_ordered")}>{line.delivery_lines.length ? line.delivery_lines.map((d) => text(d.delivered_quantity)).join(" + ") : "—"}</TD>
        <TD className={cell(line, "unit_price", "currency")}>{text(line.invoice_line.unit_price)}</TD>
        <TD className="tabular text-right">{orders.length ? text(orders[0]!.unit_price) : "—"}</TD>
        <TD className={cell(line, "amount")}>{text(line.invoice_line.line_total)}</TD>
        <TD><StatusBadge status={line.status} /></TD>
      </TR>
      {open && (
        <tr className="bg-muted/40">
          <td colSpan={8} className="px-4 py-3 text-sm">
            <p className="font-medium">{METHODS[line.match_method ?? "none"] ?? "Rattachement"}{line.score !== undefined && <> · confiance {line.score}/100</>}</p>
            <ul className="mt-1 list-disc pl-5 text-muted-foreground">{line.justification.map((j, i) => <li key={i}>{j}</li>)}</ul>
            {line.score_factors && line.score_factors.length > 1 && <p className="mt-2 text-xs text-muted-foreground">Calcul du score : {line.score_factors.map((f) => `${f.label} (${f.points > 0 ? "+" : ""}${f.points})`).join(" · ")}</p>}
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function ResultView({ result }: { result: MatchingResponse }) {
  const counts = (s: string[]) => result.lines.filter((l) => s.includes(l.status)).length;
  const amounts = result.summary?.amounts;
  const currency = amounts?.currency ?? result.currency ?? "";
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="matching-result">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-muted/40 p-4">
        <span className="text-sm font-medium">Résultat global :</span><StatusBadge status={result.status} />
        {result.score !== undefined && <ScoreBar score={result.score} />}
        {result.mode && <Badge tone="info">{result.mode === "two_way" ? "Rapprochement à 2 documents" : "Rapprochement à 3 documents"}</Badge>}
        {result.kind === "credit_note" && <Badge tone="info">Avoir</Badge>}
        <Badge tone="neutral">Approbation financière : {result.financial_approval ? "oui" : "aucune"}</Badge>
        {result.requires_review && <Badge tone="warning">Revue humaine requise</Badge>}
      </div>
      <Alert tone="info">{result.persisted ? "Résultat enregistré : aucune approbation comptable ni paiement. Une extraction de confiance élevée n'est pas une validation financière." : result.notice}</Alert>
      {!!result.missing_documents?.length && <Alert tone="warning" title="Document manquant">Aucun {result.missing_documents.map((m) => MISSING[m] ?? m).join(" ni ")} exploitable dans ce dossier.</Alert>}
      {!!result.reasons?.length && <Alert tone="warning" title="Rapprochement impossible"><ul className="list-disc pl-5">{result.reasons.map((r) => <li key={r}>{r}</li>)}</ul></Alert>}
      {result.summary && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Lignes conformes" value={`${counts(["matched"])}/${result.lines.length}`} tone={counts(["matched"]) === result.lines.length ? "success" : undefined} />
            <Stat label="Lignes avec écart" value={counts(["discrepancy", "unmatched"])} tone={counts(["discrepancy", "unmatched"]) ? "danger" : undefined} />
            <Stat label="Lignes à examiner" value={counts(["review", "suggested", "ambiguous"])} tone={counts(["review", "suggested", "ambiguous"]) ? "warning" : undefined} />
            <Stat label="Écart de montant" value={amounts?.difference ?? "—"} hint={amounts?.amount_at_order_price ? `Facturé ${amounts.lines_amount} ${currency} · au prix commandé ${amounts.amount_at_order_price} ${currency}` : "Non calculable"} />
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {([["Quantités", result.summary.quantity_consistency], ["Prix et montants", result.summary.price_consistency], ["Lien entre documents", result.summary.document_link.quality]] as const).map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1"><StatusBadge status={value} /></p></div>
            ))}
          </div>
        </>
      )}
      <section aria-label="Documents rapprochés">
        <h3 className="mb-2 text-sm font-semibold">Documents et liens</h3>
        <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {result.documents.map((d) => {
            const Icon = ICONS[d.role] ?? FileText;
            return (
              <li key={`${d.role}-${d.document_id}`} className="min-w-0 rounded-lg border border-border p-3 text-sm">
                <p className="flex flex-wrap items-center gap-2 font-medium"><Icon className="h-4 w-4 text-primary" aria-hidden />{d.is_return ? "Bon de retour" : documentTypeLabel(d.role)}<Link className="text-primary underline" to={`/documents/${d.document_id}`}>#{d.document_id}</Link>{d.link && <StatusBadge status={d.link} />}</p>
                <p className="mt-1 break-words text-muted-foreground">{d.document_number ?? "Numéro non lu"}{d.supplier ? ` · ${d.supplier}` : ""}{d.order_reference ? ` · commande ${d.order_reference}` : ""}</p>
                {d.link_reason && <p className="mt-1 text-xs text-muted-foreground">{d.link_reason}</p>}
              </li>
            );
          })}
        </ul>
      </section>
      {result.lines.length > 0 && (
        <section aria-label="Comparaison ligne à ligne">
          <h3 className="mb-2 text-sm font-semibold">Comparaison ligne à ligne ({result.lines.length})</h3>
          <Table className="min-w-[46rem]">
            <THead><TR><TH>Ligne facture</TH><TH className="text-right">Qté facturée</TH><TH className="text-right">Qté commandée</TH><TH className="text-right">Qté livrée</TH><TH className="text-right">Prix facturé</TH><TH className="text-right">Prix commandé</TH><TH className="text-right">Montant</TH><TH>Conformité</TH></TR></THead>
            <TBody>{result.lines.map((l) => <LineRows key={l.invoice_line.line_number} line={l} />)}</TBody>
          </Table>
          <p className="mt-1 text-xs text-muted-foreground">Cellules en rouge : écart démontré ; en orange : contrôle non prouvé. Ouvrez une ligne pour l'explication.</p>
        </section>
      )}
      {result.anomalies.length > 0 ? (
        <Alert tone={result.anomalies.some((a) => a.kind === "discrepancy") ? "danger" : "warning"} title={`${result.anomalies.length} anomalie(s) de rapprochement`}>
          <ul className="list-disc pl-5" data-testid="matching-anomalies">{result.anomalies.map((a, i) => <li key={i}><strong>{matchingCodeLabel(a.code)}</strong>{a.invoice_line ? ` (ligne ${a.invoice_line})` : ""} : {a.message}</li>)}</ul>
        </Alert>
      ) : result.lines.length > 0 && <Alert tone="success">Aucune anomalie de rapprochement.</Alert>}
      {result.impossible_checks.length > 0 && (
        <Alert tone="warning" title="Contrôles impossibles">
          <ul className="list-disc pl-5">
            {result.impossible_checks.map((c, i) => {
              const item = c as { invoice_line?: number; label?: string; reason?: string };
              return <li key={i}>Ligne {item.invoice_line} · {item.label ?? "Contrôle"} : {item.reason ?? "données insuffisantes"}</li>;
            })}
          </ul>
        </Alert>
      )}
    </div>
  );
}
