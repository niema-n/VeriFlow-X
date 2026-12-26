export type Point = [number, number];

export function polygonArea(points: Point[]): number {
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2;
}

/** Quadrilatère convexe sans croisement, dans l'ordre fourni (haut-gauche, haut-droit, bas-droit, bas-gauche). */
export function isConvexQuad(points: Point[]): boolean {
  if (points.length !== 4) return false;
  let sign = 0;
  for (let i = 0; i < 4; i++) {
    const [ax, ay] = points[i];
    const [bx, by] = points[(i + 1) % 4];
    const [cx, cy] = points[(i + 2) % 4];
    const cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx);
    if (Math.abs(cross) < 1e-9) return false;
    const current = Math.sign(cross);
    if (sign === 0) sign = current;
    else if (current !== sign) return false;
  }
  return true;
}

/** Même contrôles que le serveur (convexe, ≥ 2 % de l'image, dans l'image) pour informer l'opérateur avant l'envoi. Message ou null. */
export function validateQuad(points: Point[], width: number, height: number): string | null {
  if (points.length !== 4 || points.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y))) return "Il faut quatre coins valides.";
  if (points.some(([x, y]) => x < -0.01 * width || x > 1.01 * width || y < -0.01 * height || y > 1.01 * height)) return "Un coin est hors de l'image.";
  if (!isConvexQuad(points)) return "Les quatre coins doivent former un quadrilatère convexe (sans croisement).";
  if (polygonArea(points) < 0.02 * width * height) return "Le quadrilatère est trop petit (moins de 2 % de l'image).";
  return null;
}

export function clampPoint([x, y]: Point, width: number, height: number): Point {
  return [Math.min(Math.max(x, 0), width), Math.min(Math.max(y, 0), height)];
}

/** Rectangle initial (marge de 10 %) quand aucun document n'a été détecté : point de départ à ajuster, pas une détection. */
export function defaultQuad(width: number, height: number): Point[] {
  const mx = width * 0.1;
  const my = height * 0.1;
  return [[mx, my], [width - mx, my], [width - mx, height - my], [mx, height - my]];
}
