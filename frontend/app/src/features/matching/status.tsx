import { Badge, type Tone } from "@/components/ui/badge";

export const DOSSIER: Record<string, { label: string; tone: Tone }> = {
  consistent: { label: "Cohérent", tone: "success" }, review_required: { label: "À examiner", tone: "warning" },
  discrepancies: { label: "Écarts constatés", tone: "danger" }, blocked: { label: "Bloqué", tone: "danger" },
  not_matchable: { label: "Non rapprochable", tone: "neutral" },
};
const STATUS: Record<string, { label: string; tone: Tone }> = {
  ...DOSSIER,
  matched: { label: "Rapproché", tone: "success" }, ok: { label: "Conforme", tone: "success" }, verified: { label: "Lien vérifié", tone: "success" },
  discrepancy: { label: "Écart", tone: "danger" }, contradictory: { label: "Contradictoire", tone: "danger" },
  partial: { label: "Partiel", tone: "warning" }, review: { label: "À revoir", tone: "warning" }, unverified: { label: "Lien non vérifié", tone: "warning" },
  unverifiable: { label: "Non vérifiable", tone: "warning" }, suggested: { label: "Suggestion", tone: "info" }, ambiguous: { label: "Ambigu", tone: "warning" },
  unmatched: { label: "Hors commande", tone: "danger" }, not_checkable: { label: "Non contrôlable", tone: "neutral" },
};
export const DECISIONS: Record<string, { label: string; tone: Tone }> = {
  approved: { label: "Validé", tone: "success" }, rejected: { label: "Rejeté", tone: "danger" }, cancelled: { label: "Annulé", tone: "neutral" },
};
export const METHODS: Record<string, string> = {
  reference: "Référence identique", description_suggestion: "Désignation identique", description_similarity: "Désignation ressemblante",
  charge: "Frais hors commande", ambiguous: "Plusieurs candidats", none: "Aucun article",
};

export const StatusBadge = ({ status }: { status: string }) => {
  const meta = STATUS[status];
  return <Badge tone={meta?.tone ?? "neutral"}>{meta?.label ?? "Indéterminé"}</Badge>;
};
export const DecisionBadge = ({ decision }: { decision: string | null }) => {
  const meta = decision ? DECISIONS[decision] : undefined;
  return <Badge tone={meta?.tone ?? "info"}>{meta?.label ?? "En attente"}</Badge>;
};
export const scoreTone = (score: number) => (score >= 90 ? "bg-success" : score >= 60 ? "bg-warning" : "bg-danger");
export function ScoreBar({ score }: { score: number }) {
  return (
    <div className="flex flex-wrap items-center gap-2" title="Fiabilité du lien entre les lignes et les articles commandés ; ce n'est pas un score de conformité">
      <span className="text-xs text-muted-foreground">Fiabilité du rattachement</span>
      <div role="meter" aria-label="Score de confiance" aria-valuemin={0} aria-valuemax={100} aria-valuenow={score} className="h-2 w-24 overflow-hidden rounded-full bg-muted">
        <div className={`h-full rounded-full ${scoreTone(score)}`} style={{ width: `${score}%` }} />
      </div>
      <span className="tabular text-sm font-medium">{score}/100</span>
    </div>
  );
}
