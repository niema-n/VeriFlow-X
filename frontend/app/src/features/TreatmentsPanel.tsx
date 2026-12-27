import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/form";
import { BatchRow, useTrackedBatches } from "@/features/batches";
import { useAuth } from "@/lib/auth";
import { useBatchList, useRecentBatches, useRetryAll } from "@/lib/queries";
import { cn } from "@/lib/utils";

const LIMIT = 50;  // maximum servi par l'API : les compteurs portent sur les lots les plus récents, et le disent
type State = "active" | "done" | "failed";
const STATE_LABELS: Record<State, string> = { active: "En cours", done: "Terminés", failed: "En échec" };

/** Traitements : le dernier lot et les lots actifs restent visibles ; le reste est un historique repliable. Lecture seule. */
export function TreatmentsPanel() {
  const tracked = useTrackedBatches();
  const recent = useRecentBatches(LIMIT);
  const { can } = useAuth();
  const retry = useRetryAll();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<State>("done");
  const [needle, setNeedle] = useState("");

  const mine = new Set(tracked.map((b) => b.id));
  const entries = [...tracked, ...(recent.data?.batches ?? []).filter((b) => !mine.has(b.id))
    .map((b) => ({ id: b.id, total: b.total, submittedAt: b.created_at, label: b.label || "Lot" }))]
    .sort((a, b) => Date.parse(b.submittedAt) - Date.parse(a.submittedAt));
  const summaries = useBatchList(entries.map((e) => e.id));
  const known = entries.map((entry, index) => {
    const data = summaries[index]?.data;
    const state: State | null = !data ? null : ["queued", "running", "retry_scheduled"].includes(data.status) ? "active" : data.counts.failed > 0 ? "failed" : "done";
    return { entry, state, retryable: !!data && data.counts.failed > 0 && data.job_count > 0 };
  });
  const count = (state: State) => known.filter((k) => k.state === state).length;
  const latest = known[0];
  const running = known.slice(1).filter((k) => k.state === "active");
  const retryable = known.filter((k) => k.retryable).map((k) => k.entry.id);
  const history = known.filter((k) => k.state === tab && k.entry.label.toLowerCase().includes(needle.trim().toLowerCase()));
  const row = ({ entry }: (typeof known)[number]) => <BatchRow key={entry.id} detailed forgettable={mine.has(entry.id)} tracked={entry} />;

  return (
    <Card className="rounded-2xl">
      <CardContent className="flex flex-col gap-3 pt-5">
        <h2 className="text-base font-semibold">Traitements</h2>
        <ul className="grid grid-cols-3 gap-2" aria-label="Compteurs des traitements">
          {(["active", "done", "failed"] as const).map((state) => (
            <li key={state} className="rounded-xl bg-muted p-2 text-center" data-testid={`treatments-${state}`}>
              <p className={cn("tabular text-xl font-bold", state === "failed" && count(state) > 0 && "text-danger")}>{count(state)}</p>
              <p className="text-xs font-medium">{STATE_LABELS[state]}</p>
            </li>
          ))}
        </ul>
        {recent.isError && <ErrorState error={recent.error} onRetry={() => void recent.refetch()} />}
        {!latest ? <p className="text-sm text-muted-foreground">Aucun lot pour l'instant.</p> : (
          <section aria-label="Dernier lot">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide">Dernier lot</h3>
            <ul className="flex flex-col gap-2">{row(latest)}</ul>
          </section>
        )}
        {running.length > 0 && (
          <section aria-label="Autres traitements actifs">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide">Autres lots en cours</h3>
            <ul className="flex max-h-56 flex-col gap-2 overflow-y-auto">{running.map(row)}</ul>
          </section>
        )}
        <Button variant="outline" size="sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />} {open ? "Masquer l'historique" : "Afficher l'historique"}
        </Button>
        {open && (
          <section aria-label="Historique des traitements" className="flex flex-col gap-2">
            <div role="group" aria-label="Filtre de l'historique" className="flex flex-wrap gap-2">
              {(["done", "failed", "active"] as const).map((state) => (
                <Button key={state} size="sm" variant={tab === state ? "default" : "outline"} aria-pressed={tab === state} onClick={() => setTab(state)}>{STATE_LABELS[state]} ({count(state)})</Button>
              ))}
            </div>
            <Input type="search" aria-label="Filtrer l'historique par fichier" placeholder="Nom de fichier…" value={needle} onChange={(e) => setNeedle(e.target.value)} />
            {tab === "failed" && can("documents:write") && (
              <Button size="sm" variant="outline" disabled={retryable.length === 0 || retry.isPending} onClick={() => retry.mutate(retryable)}>Relancer tous les échecs ({retryable.length} lot(s))</Button>
            )}
            {history.length === 0 ? <p className="text-sm text-muted-foreground">Aucun lot dans cette catégorie.</p>
              : <ul className="flex max-h-96 flex-col gap-2 overflow-y-auto pr-1">{history.map(row)}</ul>}
            <p className="text-xs text-muted-foreground">Lots de ce navigateur et {LIMIT} derniers lots reçus par le serveur. Rien n'est supprimé.</p>
          </section>
        )}
      </CardContent>
    </Card>
  );
}
