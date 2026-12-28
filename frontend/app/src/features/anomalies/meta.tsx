import { Badge, type Tone } from "@/components/ui/badge";

type Meta = { label: string; tone: Tone };
export const SEVERITY: Record<string, Meta> = {
  critical: { label: "Critique", tone: "danger" }, high: { label: "Élevée", tone: "danger" },
  medium: { label: "Moyenne", tone: "warning" }, low: { label: "Faible", tone: "info" },
};
export const STATE: Record<string, Meta> = {
  open: { label: "Ouverte", tone: "warning" }, in_progress: { label: "En cours", tone: "info" },
  resolved: { label: "Résolue", tone: "success" }, rejected: { label: "Rejetée", tone: "neutral" },
};
export const QUALIFICATION: Record<string, Meta> = {
  confirmed: { label: "Confirmée", tone: "danger" }, suspicion: { label: "Suspicion", tone: "warning" },
  technical: { label: "Erreur technique", tone: "neutral" }, insufficient: { label: "Information insuffisante", tone: "info" },
};
export const CATEGORY: Record<string, string> = {
  duplicate: "Doublon", financial: "Financière", field: "Champ manquant ou ambigu", matching: "Rapprochement",
  technical: "Erreur technique", unanalysed: "Non analysé",
};
export const ORIGIN: Record<string, string> = { documents: "Documents", ocr: "OCR", finance: "Contrôles financiers", matching: "Smart Matching" };
export const EVENT: Record<string, string> = {
  detected: "Détectée", updated: "Actualisée", auto_resolved: "Résolue automatiquement", reopened: "Rouverte",
  assigned: "Affectation", started: "Prise en charge", resolved: "Résolue", rejected: "Rejetée", commented: "Commentaire",
};

export const MetaBadge = ({ map, value, className }: { map: Record<string, Meta>; value: string; className?: string }) => (
  <Badge tone={map[value]?.tone ?? "neutral"} className={className}>{map[value]?.label ?? "Indéterminé"}</Badge>
);
