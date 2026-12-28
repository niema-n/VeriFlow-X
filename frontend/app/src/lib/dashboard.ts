/** Périodes et libellés du tableau de bord. Les agrégations sont faites par le serveur (/dashboard/summary). */
export const PERIODS = { all: "Tout", today: "Aujourd'hui", "7": "7 jours", "30": "30 jours", "90": "90 jours", custom: "Personnalisée" } as const;
export type Period = keyof typeof PERIODS;
export interface Range { from: string | null; to: string | null }

export const localDay = (value: string | Date) => {
  const d = typeof value === "string" ? new Date(value) : value;
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function periodRange(f: { period: Period; from: string; to: string }, now = new Date()): Range {
  if (f.period === "all") return { from: null, to: null };
  if (f.period === "custom") return { from: f.from || null, to: f.to || null };
  const length = f.period === "today" ? 1 : Number(f.period);
  return { from: localDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1 - length)), to: localDay(now) };
}

/** Premier et dernier jour d'un regroupement : « AAAA-MM-JJ » (jour) ou « AAAA-MM » (mois). */
export function bucketRange(bucket: string): { from: string; to: string } {
  if (bucket.length === 10) return { from: bucket, to: bucket };
  const [year, month] = bucket.split("-").map(Number);
  return { from: `${bucket}-01`, to: localDay(new Date(year!, month!, 0)) };
}

export const ANOMALY_KINDS: Record<string, string> = { field: "Champ manquant ou ambigu", financial: "Financière", duplicate: "Doublon", unanalysed: "Non analysé", matching: "Rapprochement", technical: "Erreur technique", review: "Revue" };
export const MATCHING_STATUS: Record<string, string> = { consistent: "Conforme", review_required: "Partiel ou à revoir", discrepancies: "Avec écart", blocked: "Bloqué", not_matchable: "Non rapprochable" };
export const SEVERITIES: Record<string, string> = { critical: "Critique", high: "Élevée", medium: "Moyenne", low: "Faible" };

/** Écart avec la période précédente ; nul si aucune comparaison n'est disponible. */
export const delta = (current: number, previous: number | undefined) => (previous === undefined ? null : current - previous);
export const signed = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : "±"}${Math.abs(value)}`;

export const EVENTS: Record<string, string> = { import: "Document importé", approved: "Facture approuvée", rejected: "Facture rejetée", correction: "Champ corrigé", lines_corrected: "Ligne corrigée", lines_added: "Ligne ajoutée", lines_validated: "Lignes validées" };
