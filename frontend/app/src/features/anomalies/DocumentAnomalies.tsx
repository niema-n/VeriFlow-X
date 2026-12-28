import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { useAnomalies } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { AnomalyDetail } from "./Detail";
import { EVENT, MetaBadge, SEVERITY, STATE } from "./meta";

export const documentAnomaliesQuery = (documentId: number) => `state=all&q=%23${documentId}&size=100`;

/** ANO.FIN.02 : la fiche lit le même registre que le centre : statut, responsable, décision et justification. */
export function DocumentAnomalies({ documentId }: { documentId: number }) {
  const list = useAnomalies(documentAnomaliesQuery(documentId));
  const [open, setOpen] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<boolean | null>(null);
  if (list.isError) return <Alert tone="warning" title="Anomalies indisponibles" className="mb-4">{list.error.message}</Alert>;
  if (!list.data) return <Skeleton className="mb-4 h-16" />;
  const items = list.data.items;
  if (items.length === 0) return null;
  const active = items.filter((a) => a.status === "open" || a.status === "in_progress").length;
  /* Résumé seul tant que rien n'a été traité : la fiche affiche déjà les alertes de lecture, sans les répéter. */
  const shown = expanded ?? items.some((a) => a.assignee !== null || !!a.decision?.actor);
  return (
    <Card className="mb-4" data-testid="document-anomalies">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Anomalies suivies : {active} ouverte(s), {items.length - active} fermée(s)</CardTitle>
        <span className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" aria-expanded={shown} onClick={() => setExpanded(!shown)}>{shown ? "Masquer le suivi" : "Afficher le suivi"}</Button>
          <Button asChild size="sm" variant="ghost"><Link to={`/anomalies?state=all&q=%23${documentId}`}>Voir dans le centre</Link></Button>
        </span>
      </CardHeader>
      {shown && <CardContent>
        <ul className="flex flex-col divide-y divide-border">
          {items.map((a) => (
            <li key={a.id} className="flex flex-wrap items-start justify-between gap-2 py-2 text-sm" data-testid="document-anomaly">
              <div className="min-w-0 flex-1">
                <p className="flex flex-wrap items-center gap-2 font-medium"><MetaBadge map={SEVERITY} value={a.severity} /><MetaBadge map={STATE} value={a.status} />{a.title}</p>
                <p className="text-muted-foreground">{a.message}</p>
                <p className="text-xs text-muted-foreground">
                  {a.assignee ? `Responsable : ${a.assignee}. ` : ""}
                  {a.decision ? `${EVENT[a.decision.action] ?? a.decision.action}${a.decision.actor ? ` par ${a.decision.actor}` : ""} le ${formatDateTime(a.decision.at)}${a.decision.reason ? ` : ${a.decision.reason}` : ""}` : ""}
                </p>
              </div>
              <Button size="sm" variant="outline" onClick={() => setOpen(a.id)} aria-label={`Détail de l'anomalie : ${a.title}`}>Détail</Button>
            </li>
          ))}
        </ul>
      </CardContent>}
      <AnomalyDetail id={open} onClose={() => setOpen(null)} />
    </Card>
  );
}
