import type { Point } from "./geometry";

/** Hachage perceptuel 9×8 (dHash), identique dans son principe à celui du pipeline OpenCV : sert à ne pas empiler des doublons côté navigateur. */
export function dhashFromGray(gray: ArrayLike<number>): bigint {
  if (gray.length !== 72) throw new Error("9×8 pixels attendus");
  let bits = 0n;
  for (let y = 0; y < 8; y++) {
    for (let x = 0; x < 8; x++) bits = (bits << 1n) | (gray[y * 9 + x + 1] > gray[y * 9 + x] ? 1n : 0n);
  }
  return bits;
}

export function hamming(a: bigint, b: bigint): number {
  let x = a ^ b;
  let n = 0;
  while (x) { n += Number(x & 1n); x >>= 1n; }
  return n;
}

export const MIN_HAMMING = 8; // même seuil que le pipeline serveur

export function isDuplicate(hash: bigint, known: bigint[]): boolean {
  return known.some((k) => hamming(hash, k) < MIN_HAMMING);
}

export function hashOfSource(source: CanvasImageSource): bigint {
  const small = document.createElement("canvas");
  small.width = 9;
  small.height = 8;
  const ctx = small.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("Canvas indisponible");
  ctx.drawImage(source, 0, 0, 9, 8);
  const { data } = ctx.getImageData(0, 0, 9, 8);
  const gray = new Array<number>(72);
  for (let i = 0; i < 72; i++) gray[i] = 0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2];
  return dhashFromGray(gray);
}

export interface NegotiationReport { requested: [number, number] | null; actual: [number, number]; matched: boolean; warning: string | null }

/** Compare la résolution demandée à celle réellement livrée : un pilote peut refuser en silence et fournir du 640×480. */
export function negotiationReport(requested: [number, number] | null, actual: [number, number]): NegotiationReport {
  const matched = requested === null || (requested[0] === actual[0] && requested[1] === actual[1]);
  return { requested, actual, matched, warning: matched ? null : `Résolution demandée ${requested![0]}×${requested![1]} non accordée : ${actual[0]}×${actual[1]} reçue.` };
}

export async function frameToBlob(video: HTMLVideoElement, quality = 0.92): Promise<{ blob: Blob; width: number; height: number; hash: bigint }> {
  const width = video.videoWidth;
  const height = video.videoHeight;
  if (!width || !height) throw new Error("La caméra n'a pas encore livré d'image.");
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas indisponible");
  ctx.drawImage(video, 0, 0, width, height);
  const hash = hashOfSource(canvas);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  if (!blob) throw new Error("Encodage de l'image impossible.");
  return { blob, width, height, hash };
}

export function base64ToBlob(base64: string, type: string): Blob {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  return new Blob([bytes], { type });
}

export interface Candidate {
  id: string;
  source: "webcam" | "phone" | "mp4" | "image";
  manual: boolean;
  blob: Blob;
  url: string;
  width: number;
  height: number;
  seconds?: number;
  corners: Point[] | null;
  detected: boolean;
  dpi: number | null;
  warnings: string[];
  hash?: bigint;
  transmitted?: string;
  /** Photo de l'appareil photo (pleine résolution), et non une image extraite de la vidéo. */
  fullResolution?: boolean;
}

export const CAMERA_ERRORS: Record<string, string> = {
  NotAllowedError: "Accès à la caméra refusé. Autorisez la caméra pour ce site dans le navigateur, puis réessayez.",
  NotFoundError: "Aucune caméra détectée sur cet ordinateur.",
  NotReadableError: "La caméra est utilisée par une autre application (Teams, Zoom, Appareil photo…). Fermez-la puis réessayez.",
  OverconstrainedError: "La caméra ne prend pas en charge la résolution demandée.",
  SecurityError: "Le navigateur refuse la caméra sur cette adresse (seul http://127.0.0.1 ou localhost est autorisé en local).",
};
