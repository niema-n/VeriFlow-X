import type { Point } from "./geometry";

export const STABLE_FRAMES = 3;          // analyses consécutives nécessaires
export const STABLE_TOLERANCE = 0.015;   // déplacement maximal d'un coin, en part de la diagonale
export const BLOCKING = ["no_document_detected", "low_sharpness", "too_dark", "too_bright", "shadows", "document_cut", "too_far"];
export const MIN_DPI = 90;

export const ordered = (corners: Point[]) => [...corners].sort((a, b) => Math.atan2(a[1] - centre(corners)[1], a[0] - centre(corners)[0]) - Math.atan2(b[1] - centre(corners)[1], b[0] - centre(corners)[0]));
const centre = (c: Point[]) => [c.reduce((s, p) => s + p[0], 0) / c.length, c.reduce((s, p) => s + p[1], 0) / c.length] as Point;

/** Vrai si les derniers quadrilatères détectés ne bougent plus. Une image sans document interrompt la série. */
export function isStable(history: (Point[] | null)[], width: number, height: number): boolean {
  if (history.length < STABLE_FRAMES) return false;
  const last = history.slice(-STABLE_FRAMES);
  if (last.some((q) => q === null)) return false;
  const limit = Math.hypot(width, height) * STABLE_TOLERANCE;
  const quads = last.map((q) => ordered(q!));
  return quads.slice(1).every((q) => q.every((p, i) => Math.hypot(p[0] - quads[0]![i]![0], p[1] - quads[0]![i]![1]) <= limit));
}

/** Résolution estimée de la capture pleine taille (document A4 en portrait, côté court = 8,27 pouces). */
export function estimatedDpi(corners: Point[]): number {
  const c = ordered(corners);
  const side = (a: number, b: number) => Math.hypot(c[a]![0] - c[b]![0], c[a]![1] - c[b]![1]);
  return Math.round(Math.min(Math.max(side(0, 1), side(2, 3)), Math.max(side(1, 2), side(3, 0))) / 8.27);
}

// Ordre de priorité : on règle d'abord ce qui rend les autres mesures fausses. « Coupé » impose de reculer : les consignes
// « rapprochez-vous » ne sont alors jamais affichées en même temps.
export const ADVICE_ORDER = ["no_document_detected", "document_cut", "too_dark", "too_bright", "shadows", "too_far", "below_automatic_minimum", "low_sharpness", "tilted", "low_resolution"];
const CLOSER = ["too_far", "below_automatic_minimum", "low_resolution"];

/** La consigne à afficher : la plus prioritaire seulement. */
export function mainAdvice(problems: string[]): string | null {
  const kept = problems.includes("document_cut") ? problems.filter((p) => !CLOSER.includes(p)) : problems;
  return ADVICE_ORDER.find((p) => kept.includes(p)) ?? null;
}

/** Une image n'est « en direct » que si une nouvelle image est arrivée récemment. */
export const FROZEN_AFTER_MS = 2000;
export const isFrozen = (lastFrameAt: number | null, now: number) => lastFrameAt !== null && now - lastFrameAt > FROZEN_AFTER_MS;

/** Cadence d'analyse : jamais plus vite que 2 fois la durée d'une analyse, et recul croissant quand le serveur refuse. */
export const nextDelay = (latencyMs: number, refusals: number, minimumMs = 600) =>
  Math.min(10_000, Math.max(minimumMs, 2 * latencyMs) * 2 ** Math.min(refusals, 4));

/** Défauts qui empêchent la capture automatique, à partir d'une analyse d'aperçu réduit. */
export function liveProblems(warnings: string[], corners: Point[] | null): string[] {
  const problems = warnings.filter((w) => BLOCKING.includes(w));
  if (corners && estimatedDpi(corners) < MIN_DPI) problems.push("below_automatic_minimum");
  return problems;
}
