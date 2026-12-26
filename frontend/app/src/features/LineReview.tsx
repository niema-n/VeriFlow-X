import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { request } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Highlight } from "./FieldsPanel";

const FIELDS = [["description", "Désignation"], ["quantity", "Qté"], ["unit_price", "P.U."], ["discount_percent", "Remise %"], ["line_total", "Montant"]] as const;
type Field = (typeof FIELDS)[number][0];
const Values = { description: z.string().nullable(), quantity: z.string().nullable(), unit_price: z.string().nullable(), discount_percent: z.string().nullable(), line_total: z.string().nullable() };
const Schema = z.looseObject({
  exists: z.boolean(), status: z.string().optional(), version: z.number().optional(), validated_by: z.string().nullable().optional(),
  lines: z.array(z.looseObject({ ...Values, line_number: z.number(), page: z.number().nullable(), excluded: z.boolean(), added: z.boolean(), check: z.string(),
    cells: z.record(z.string(), z.looseObject({ text: z.string(), area: z.array(z.number()).nullable() })), original: z.looseObject(Values).nullable() })).optional(),
  controls: z.looseObject({ computed_sum: z.string().nullable(), invoice_subtotal: z.string().nullable(), problems: z.array(z.string()), admissible: z.boolean() }).optional(),
  history: z.array(z.looseObject({ version: z.number(), action: z.string(), actor: z.string().nullable(), line_number: z.number().nullable(), field: z.string().nullable(), old: z.string().nullable(), new: z.string().nullable(), reason: z.string().nullable() })).optional(),
});
const ACTIONS: Record<string, string> = { created: "ouverture", corrected: "correction", added: "ajout de ligne", validated: "validation", reopened: "réouverture" };
const CHECKS: Record<string, string> = { ok: "Cohérente", mismatch: "Écart de calcul", incomplete: "Incomplète" };
const input = "h-9 w-full rounded-md border border-input bg-card px-2 text-sm";
const WIDTH: Record<string, string> = { description: "min-w-56", quantity: "min-w-20", unit_price: "min-w-28", discount_percent: "min-w-20", line_total: "min-w-28" };

/** Revue des lignes : les valeurs lues restent affichées sous chaque cellule corrigée ; rien n'est enregistré sans motif. */
export function LineReview({ documentId, onShow }: { documentId: number; onShow: (highlight: Highlight) => void }) {
  const key = ["line-review", documentId];
  const client = useQueryClient();
  const { can } = useAuth();
  const { notify } = useToast();
  const query = useQuery({ queryKey: key, queryFn: () => request("GET", `/documents/${documentId}/line-review`, Schema) });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const send = useMutation({
    mutationFn: ({ method, path, body }: { method: string; path: string; body?: unknown }) => request(method, `/documents/${documentId}/line-review${path}`, Schema, body === undefined ? undefined : { json: body }),
    onSuccess: (data, { method, path }) => {
      client.setQueryData(key, data);
      // Seules les saisies enregistrées sont effacées : celles en cours sur les autres lignes sont conservées.
      const saved = method === "PATCH" ? `${path.split("/").pop()}.` : method === "POST" && path === "/lines" ? "new." : null;
      if (saved) setEdits((current) => Object.fromEntries(Object.entries(current).filter(([k]) => !k.startsWith(saved))));
    },
    onError: (e) => { notify({ tone: "danger", title: "Action refusée", description: e.message }); void query.refetch(); },
  });

  if (query.isLoading) return <Skeleton className="h-32" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} title="Revue des lignes indisponible" />;
  const review = query.data!;
  if (!review.exists) {
    return (
      <section aria-label="Revue des lignes" className="flex flex-col items-start gap-2 text-sm">
        <h3 className="font-semibold">Revue humaine des lignes</h3>
        <p className="text-muted-foreground">Aucune revue ouverte. L'ouvrir conserve les valeurs lues ; vos corrections seront historisées à part.</p>
        {can("invoices:correct") && <Button size="sm" disabled={send.isPending} onClick={() => send.mutate({ method: "POST", path: "" })}>{send.isPending ? "Lecture des lignes…" : "Ouvrir la revue des lignes"}</Button>}
      </section>
    );
  }
  const lines = review.lines ?? [];
  const draft = review.status === "draft";
  const editable = draft && can("invoices:correct");
  const version = review.version!;
  const reasonOk = reason.trim().length >= 3;

  const save = (number: number, changes: Record<string, string | boolean>) =>
    send.mutate({ method: "PATCH", path: `/lines/${number}`, body: { changes, reason: reason.trim(), expected_version: version } });

  return (
    <section aria-label="Revue des lignes" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <h3 className="font-semibold">Revue humaine des lignes</h3>
        <Badge tone={review.status === "validated" ? "success" : "warning"}>{review.status === "validated" ? `Validées par ${review.validated_by ?? "?"}` : "Brouillon"}</Badge>
        <Badge tone={review.controls!.admissible && review.status === "validated" ? "success" : "neutral"}>Rapprochement : {review.controls!.admissible && review.status === "validated" ? "admissible" : "bloqué"}</Badge>
      </div>
      <p className="text-sm" data-testid="review-sum">Somme des lignes : {review.controls!.computed_sum ?? "—"} · Sous-total de la facture : {review.controls!.invoice_subtotal ?? "—"}</p>
      {review.controls!.problems.length > 0 && <Alert tone="warning" title="Contrôles financiers"><ul className="list-disc pl-5">{review.controls!.problems.map((p) => <li key={p}>{p}</li>)}</ul></Alert>}
      <label className="text-sm">Motif (obligatoire pour modifier)
        <input className={input} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} aria-label="Motif de la modification" />
      </label>
      <Table aria-label="Lignes en revue">
        <THead><TR><TH>#</TH>{FIELDS.map(([f, label]) => <TH key={f}>{label}</TH>)}<TH>Contrôle</TH><TH>Actions</TH></TR></THead>
        <TBody>
          {lines.map((line) => {
            const changes = Object.fromEntries(FIELDS.map(([f]) => [f, edits[`${line.line_number}.${f}`]] as const).filter(([, v]) => v !== undefined)) as Record<string, string>;
            const areas = Object.values(line.cells).map((c) => c.area).filter((a): a is number[] => !!a);
            return (
              <TR key={line.line_number} data-testid={`review-line-${line.line_number}`} className={line.excluded ? "opacity-50" : ""}>
                <TD className="tabular">{line.line_number}{line.added && <Badge tone="info">saisie</Badge>}</TD>
                {FIELDS.map(([f, label]) => {
                  const id = `${line.line_number}.${f}`;
                  const current = line[f as Field] ?? "";
                  const original = line.original?.[f] ?? null;
                  return (
                    <TD key={f} className={WIDTH[f]}>
                      {editable ? <input className={input} aria-label={`${label} ligne ${line.line_number}`} value={edits[id] ?? current} onChange={(e) => setEdits({ ...edits, [id]: e.target.value })} /> : <span>{current || "—"}</span>}
                      {line.original && (original ?? "") !== current && <span className="block text-xs text-muted-foreground">lu : {original ?? "rien"}</span>}
                    </TD>
                  );
                })}
                <TD><Badge tone={line.excluded ? "neutral" : line.check === "ok" ? "success" : "warning"}>{line.excluded ? "Exclue" : CHECKS[line.check] ?? line.check}</Badge></TD>
                <TD className="whitespace-nowrap">
                  {areas.length > 0 && line.page && <Button size="sm" variant="ghost" aria-label={`Voir la ligne ${line.line_number} sur le document`} onClick={() => onShow({ page: line.page!, areas, label: `ligne ${line.line_number}` })}>Voir</Button>}
                  {editable && <Button size="sm" variant="outline" disabled={!reasonOk || Object.keys(changes).length === 0 || send.isPending} onClick={() => save(line.line_number, changes)}>Enregistrer</Button>}
                  {editable && <Button size="sm" variant="ghost" disabled={!reasonOk || send.isPending} onClick={() => save(line.line_number, { excluded: !line.excluded })}>{line.excluded ? "Réintégrer" : "Exclure"}</Button>}
                </TD>
              </TR>
            );
          })}
        </TBody>
      </Table>
      <div className="flex flex-wrap gap-2">
        {editable && <Button size="sm" variant="outline" disabled={!reasonOk || !edits["new.description"] || send.isPending} onClick={() => send.mutate({ method: "POST", path: "/lines", body: { values: Object.fromEntries(FIELDS.map(([f]) => [f, edits[`new.${f}`] || null])), reason: reason.trim(), expected_version: version } })}>Ajouter la ligne saisie</Button>}
        {draft && can("lines:validate") && <Button size="sm" disabled={!review.controls!.admissible || send.isPending} onClick={() => send.mutate({ method: "POST", path: "/validate", body: { expected_version: version } })}>Valider les lignes</Button>}
        {!draft && can("lines:validate") && <Button size="sm" variant="outline" disabled={!reasonOk || send.isPending} onClick={() => send.mutate({ method: "POST", path: "/reopen", body: { reason: reason.trim(), expected_version: version } })}>Rouvrir (motif requis)</Button>}
      </div>
      {editable && (
        <div className="grid grid-cols-5 gap-1" aria-label="Nouvelle ligne">
          {FIELDS.map(([f, label]) => <input key={f} className={input} placeholder={label} aria-label={`${label} nouvelle ligne`} value={edits[`new.${f}`] ?? ""} onChange={(e) => setEdits({ ...edits, [`new.${f}`]: e.target.value })} />)}
        </div>
      )}
      <details className="text-sm"><summary className="cursor-pointer">Historique ({review.history!.length})</summary>
        <ol className="mt-1 text-xs text-muted-foreground" data-testid="review-history">{review.history!.map((e, i) => <li key={i}>v{e.version} · {e.actor ?? "local"} · {ACTIONS[e.action] ?? e.action}{e.line_number ? ` · ligne ${e.line_number}` : ""}{e.field ? ` · ${e.field} : ${e.old ?? "rien"} → ${e.new ?? "rien"}` : ""}{e.reason ? ` · « ${e.reason} »` : ""}</li>)}</ol>
      </details>
    </section>
  );
}
