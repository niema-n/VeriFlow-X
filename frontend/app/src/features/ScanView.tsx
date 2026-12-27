import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/form";
import { analyzeImage, previewImage } from "@/lib/queries";
import { ApiError } from "@/lib/api";
import { frameToBlob, isDuplicate, type Candidate } from "@/lib/capture";
import { CAPTURE_ADVICE, CAPTURE_REJECTIONS } from "@/lib/labels";
import { isFrozen, isStable, liveProblems, mainAdvice, nextDelay, ordered } from "@/lib/scan";
import { toCandidate } from "@/lib/candidate";
import type { Point } from "@/lib/geometry";

const PREVIEW_SIDE = 960;       // grand côté de l'aperçu analysé, portrait ou paysage : la détection reste fluide
const OUTLINE_TTL_MS = 3000;    // un contour plus ancien que cela n'est plus affiché : il ne décrit plus l'image
export const MAX_AUTO = 8;
export const MAX_TRAY = 12;

interface Live { width: number; height: number; corners: Point[] | null; problems: string[]; stable: boolean; latency: number; at: number }
interface Flow { fps: number; frozen: boolean; rate: number; slowed: boolean }

/** Flux vidéo avec détection en direct, consignes, stabilité, capture manuelle et automatique. L'OCR n'est jamais lancé ici. */
export function ScanView({ video, active, source, count, onCandidate, label, onFrozen }: { video: RefObject<HTMLVideoElement | null>; active: boolean; source: "webcam" | "phone"; count: number; onCandidate: (c: Candidate) => void; label: string; onFrozen?: (frozen: boolean) => void }) {
  const hashes = useRef<bigint[]>([]);
  const busy = useRef(false);
  const autoCount = useRef(0);
  const [auto, setAuto] = useState(false);
  const [status, setStatus] = useState("");
  const [rejections, setRejections] = useState<Record<string, number>>({});
  const [live, setLive] = useState<Live | null>(null);
  const [flow, setFlow] = useState<Flow>({ fps: 0, frozen: false, rate: 0, slowed: false });
  const frozenRef = useRef(false);
  const analyses = useRef(0);
  const refusals = useRef(0);
  const full = count >= MAX_TRAY;
  const reject = useCallback((reason: string) => {
    setRejections((r) => ({ ...r, [reason]: (r[reason] ?? 0) + 1 }));
    setStatus(`Image écartée : ${CAPTURE_REJECTIONS[reason] ?? CAPTURE_ADVICE[reason] ?? reason}.`);
  }, []);

  const grab = useCallback(async (manual: boolean) => {
    if (!video.current || busy.current) return;
    if (frozenRef.current) { setStatus("Image figée : aucune capture tant que la vidéo n'a pas repris."); return; }
    busy.current = true;
    try {
      const frame = await frameToBlob(video.current);
      if (!manual && isDuplicate(frame.hash, hashes.current)) { reject("duplicate"); return; }
      const analysis = await analyzeImage(frame.blob);
      if (!manual && !analysis.automatic_capture.would_be_accepted) { reject(analysis.automatic_capture.reason); return; }
      hashes.current.push(frame.hash);
      if (!manual) autoCount.current += 1;
      onCandidate(toCandidate(frame.blob, analysis, { source, manual, hash: frame.hash }));
      setStatus(manual ? "Capture manuelle ajoutée." : "Capture automatique retenue.");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Capture impossible.");
    } finally {
      busy.current = false;
    }
  }, [video, source, onCandidate, reject]);

  // Fraîcheur du flux, mesurée à part des analyses : une image figée n'est jamais présentée comme « en direct ».
  useEffect(() => {
    if (!active) { frozenRef.current = false; onFrozen?.(false); return; }
    const element = video.current;
    let frames = 0, handle = 0, stopped = false, last: number | null = null;
    let since = performance.now(), analysed = analyses.current;
    const onFrame = () => { frames += 1; last = performance.now(); if (element && !stopped) handle = element.requestVideoFrameCallback(onFrame); };
    if (element) handle = element.requestVideoFrameCallback(onFrame);
    const timer = setInterval(() => {
      const now = performance.now();
      if (document.visibilityState !== "visible") { last = now; since = now; frames = 0; return; }  // onglet masqué : pas de trames, pas de gel
      const seconds = (now - since) / 1000;
      const frozen = isFrozen(last ?? since, now);
      setFlow({ fps: Math.round(frames / seconds), frozen, rate: Math.round(((analyses.current - analysed) / seconds) * 10) / 10, slowed: refusals.current > 0 });
      if (frozen !== frozenRef.current) { frozenRef.current = frozen; onFrozen?.(frozen); }
      frames = 0; since = now; analysed = analyses.current;
    }, 1000);
    return () => { stopped = true; clearInterval(timer); if (element && handle) element.cancelVideoFrameCallback(handle); };
  }, [active, video, onFrozen]);

  // Analyse d'aperçu : une à la fois, cadence adaptée ; elle n'interrompt jamais la vidéo.
  useEffect(() => {
    if (!active) { setLive(null); setAuto(false); hashes.current = []; autoCount.current = 0; refusals.current = 0; return; }
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const history: (Point[] | null)[] = [];
    const canvas = document.createElement("canvas");
    let latency = 0;
    const tick = async () => {
      const v = video.current;
      if (v?.videoWidth && document.visibilityState === "visible" && !frozenRef.current) {
        const started = performance.now();
        const scale = Math.min(1, PREVIEW_SIDE / Math.max(v.videoWidth, v.videoHeight));
        canvas.width = Math.round(v.videoWidth * scale);
        canvas.height = Math.round(v.videoHeight * scale);
        canvas.getContext("2d")!.drawImage(v, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
        try {
          if (blob) {
            const analysis = await previewImage(blob);
            if (stopped) return;
            latency = performance.now() - started;
            refusals.current = 0;
            analyses.current += 1;
            const corners = analysis.corners ? (analysis.corners.map(([x, y]) => [x / scale, y / scale]) as Point[]) : null;
            history.push(corners);
            if (history.length > 8) history.shift();
            setLive({ width: v.videoWidth, height: v.videoHeight, corners, problems: liveProblems(analysis.warnings, corners),
                      stable: isStable(history, v.videoWidth, v.videoHeight), latency: Math.round(latency), at: performance.now() });
          }
        } catch (error) {
          if (error instanceof ApiError && error.status === 429) refusals.current += 1;  // recul, la vidéo continue
          history.length = 0;
          setLive((previous) => (previous && performance.now() - previous.at < OUTLINE_TTL_MS ? previous : null));
        }
      }
      if (!stopped) timer = setTimeout(() => void tick(), nextDelay(latency, refusals.current));
    };
    void tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [active, video]);

  // Capture automatique : conditions réunies ET document immobile ; sinon la raison est affichée (au plus toutes les 3 s).
  const lastNotice = useRef(0);
  useEffect(() => {
    if (!auto || !live || frozenRef.current) return;
    if (full || autoCount.current >= MAX_AUTO) { setAuto(false); setStatus("Plateau plein : retirez des captures avant de continuer."); return; }
    if (live.problems.length === 0 && live.stable) { void grab(false); return; }
    const advice = mainAdvice(live.problems);
    if (advice && performance.now() - lastNotice.current > 3000) { lastNotice.current = performance.now(); reject(advice); }
  }, [auto, live, full, grab, reject]);

  const shown = flow.frozen ? null : live;
  const ready = !!shown && shown.problems.length === 0;
  const advice = shown ? mainAdvice(shown.problems) : null;
  return (
    <div className={active ? "flex flex-col gap-3" : "hidden"}>
      <div className="relative overflow-hidden rounded-xl bg-black">
        <video ref={video} playsInline muted className="max-h-[60vh] w-full object-contain" aria-label={label} data-testid={`${source}-preview`} />
        {shown?.corners && (
          <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${shown.width} ${shown.height}`} preserveAspectRatio="xMidYMid meet" data-testid="live-overlay">
            <polygon points={ordered(shown.corners).map((p) => p.join(",")).join(" ")} fill="none" strokeWidth={Math.max(3, shown.width / 220)}
              stroke={ready && shown.stable ? "#22c55e" : ready ? "#38bdf8" : "#f59e0b"} />
          </svg>
        )}
        {flow.frozen && <div className="absolute inset-0 flex items-center justify-center bg-black/70 text-sm font-semibold text-white" data-testid="frozen">Image figée : en attente de la vidéo…</div>}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs" data-testid="live-indicators">
        <Badge tone={flow.frozen ? "danger" : "success"}>{flow.frozen ? "Image figée" : "En direct"}</Badge>
        <Badge tone={shown?.corners ? "success" : "warning"}>{shown?.corners ? "Document détecté" : "Document non détecté"}</Badge>
        <Badge tone={ready ? "success" : "warning"}>{ready ? "Qualité suffisante" : "Qualité à améliorer"}</Badge>
        <Badge tone={shown?.stable ? "success" : "neutral"}>{shown?.stable ? "Stable" : "En mouvement"}</Badge>
        <span className="text-muted-foreground tabular">{flow.fps} images/s · {flow.rate} analyses/s{shown ? ` · analyse ${shown.latency} ms` : ""}{flow.slowed ? " · analyse ralentie" : ""}</span>
      </div>
      {advice && <p className="text-sm font-medium text-warning" data-testid="live-advice" aria-live="polite">{CAPTURE_ADVICE[advice] ?? advice}</p>}
      <div className="flex flex-wrap items-center gap-4">
        <Button onClick={() => void grab(true)} disabled={full} data-testid={source === "webcam" ? "capture-manual" : "phone-capture"}><Square className="h-4 w-4" /> Capturer maintenant (manuel)</Button>
        <label className="flex items-center gap-2 text-sm"><Switch label="Capture automatique assistée" checked={auto} onCheckedChange={setAuto} /> Capture automatique quand le document est net et immobile</label>
      </div>
      <p className="text-sm text-muted-foreground" aria-live="polite" data-testid="capture-status">{status} {count > 0 && `${count} capture(s) dans le plateau.`}</p>
      {Object.keys(rejections).length > 0 && <p className="text-xs text-muted-foreground">Écartées : {Object.entries(rejections).map(([k, v]) => `${CAPTURE_REJECTIONS[k] ?? CAPTURE_ADVICE[k] ?? k} ×${v}`).join(" · ")}</p>}
    </div>
  );
}
