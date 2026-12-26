import { useState } from "react";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/status";
import { useAuditEvents, useAuditVerify } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";

const OUTCOME_TONE: Record<string, Tone> = { success: "success", authorized: "info", denied: "danger", failure: "danger", conflict: "warning", blocked: "warning" };
const OUTCOMES = ["success", "authorized", "denied", "failure", "conflict", "blocked"];

export function Audit() {
  const [filters, setFilters] = useState({ action: "", actor: "", outcome: "" });
  const [before, setBefore] = useState<number | undefined>(undefined);
  const events = useAuditEvents({ action: filters.action || undefined, actor: filters.actor || undefined, outcome: filters.outcome || undefined, before });
  const verify = useAuditVerify();
  const change = (patch: Partial<typeof filters>) => { setBefore(undefined); setFilters({ ...filters, ...patch }); };

  return (
    <>
      <PageHeader title="Journal d'audit" description="Événements sensibles associés à une identité authentifiée et à un identifiant de corrélation. Lecture seule, chaîné par hachage ; aucun secret ni contenu de document n'y figure."
        actions={<Button variant="outline" onClick={() => verify.mutate()} disabled={verify.isPending}><ShieldCheck className="h-4 w-4" aria-hidden /> Vérifier l'intégrité</Button>} />
      {verify.data && (verify.data.valid
        ? <Alert tone="success" title="Chaîne intègre">{verify.data.checked} événement(s) vérifié(s) : chaque empreinte correspond à son contenu et à l'événement précédent.</Alert>
        : <Alert tone="danger" title="Chaîne rompue">Premier événement invalide : n° {verify.data.first_invalid_id}. Le journal a été modifié ou tronqué.</Alert>)}
      {verify.isError && <Alert tone="danger" title="Vérification impossible">{verify.error.message}</Alert>}
      <Card className="mt-4">
        <CardContent className="flex flex-col gap-4 pt-5">
          <form onSubmit={(e) => e.preventDefault()} className="grid gap-3 sm:grid-cols-3" aria-label="Filtrer le journal">
            <Field label="Action (exacte)">{(p) => <Input {...p} placeholder="ex. invoice.approve" maxLength={64} value={filters.action} onChange={(e) => change({ action: e.target.value.trim() })} />}</Field>
            <Field label="Acteur">{(p) => <Input {...p} placeholder="identifiant" maxLength={64} value={filters.actor} onChange={(e) => change({ actor: e.target.value.trim() })} />}</Field>
            <Field label="Résultat">{(p) => <Select {...p} value={filters.outcome} onChange={(e) => change({ outcome: e.target.value })}><option value="">Tous</option>{OUTCOMES.map((o) => <option key={o} value={o}>{o}</option>)}</Select>}</Field>
          </form>
          {events.isPending ? <Skeleton className="h-40" /> : events.isError ? <ErrorState error={events.error} onRetry={() => void events.refetch()} /> : events.data.items.length === 0 ? <EmptyState icon={<ShieldAlert className="h-5 w-5" />} title="Aucun événement">Aucun événement ne correspond à ces filtres.</EmptyState> : (
            <Table aria-label="Événements d'audit">
              <THead><TR><TH>N°</TH><TH>Date</TH><TH>Acteur</TH><TH>Action</TH><TH>Ressource</TH><TH>Résultat</TH><TH>Corrélation</TH></TR></THead>
              <TBody>{events.data.items.map((e) => (
                <TR key={e.id}>
                  <TD className="tabular text-xs">{e.id}</TD><TD className="whitespace-nowrap text-xs">{formatDateTime(e.occurred_at)}</TD>
                  <TD className="text-xs">{e.actor ?? "—"}{e.role ? ` (${e.role})` : ""}</TD>
                  <TD className="font-mono text-xs" title={e.detail ?? undefined}>{e.action}</TD>
                  <TD className="text-xs">{e.resource_type ? `${e.resource_type} ${e.resource_id ?? ""}` : e.resource_id ?? "—"}</TD>
                  <TD><Badge tone={OUTCOME_TONE[e.outcome] ?? "neutral"}>{e.outcome}</Badge></TD>
                  <TD className="font-mono text-xs">{e.correlation_id?.slice(0, 8) ?? "—"}</TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
          {events.data && (events.data.next_before_id || before) && (
            <div className="flex gap-2">
              {before && <Button variant="outline" size="sm" onClick={() => setBefore(undefined)}>Plus récents</Button>}
              {events.data.next_before_id && <Button variant="outline" size="sm" onClick={() => setBefore(events.data.next_before_id ?? undefined)}>Plus anciens</Button>}
            </div>
          )}
        </CardContent>
      </Card>
    </>
  );
}
