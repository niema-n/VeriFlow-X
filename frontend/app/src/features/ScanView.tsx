import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/form";
import { analyzeImage } from "@/lib/queries";
import { frameToBlob, isDuplicate, type Candidate } from "@/lib/capture";
import { CAPTURE_ADVICE, CAPTURE_REJECTIONS } from "@/lib/labels";
import { isStable, liveProblems, ordered } from "@/lib/scan";
import { toCandidate } from "@/lib/candidate";
import type { Point } from "@/lib/geometry";

const PREVIEW_WIDTH = 640;      // l'aperçu analysé est réduit : la détection reste fluide
const MIN_PERIOD_MS = 450;      // une seule analyse à la fois, au plus deux par seconde
export const MAX_AUTO = 8;
export const MAX_TRAY = 12;

interface Live { width: number; height: number; corners: Point[] | null; problems: string[]; stable: boolean; latency: number; fps: number | null }

/** Flux vidéo avec détection en direct, consignes, stabilité, capture manuelle et automatique. L'OCR n'est jamais lancé ici. */
export function ScanView({ video, active, source, count, onCandidate, label }: { video: RefObject<HTMLVideoElement | null>; active: boolean; source: "webcam" | "phone"; count: number; onCandidate: (c: Candidate) => void; label: string }) {
  const hashes = useRef<bigint[]>([]);
  const busy = useRef(false);
  const autoCount = useRef(0);
  const [auto, setAuto] = useState(false);
  const [status, setStatus] = useState("");
  const [rejections, setRejections] = useState<Record<string, number>>({});
  const [live, setLive] = useState<Live | null>(null);
  const full = count >= MAX_TRAY;
  const reject = useCallback((reason: string) => {
    setRejections((r) => ({ ...r, [reason]: (r[reason] ?? 0) + 1 }));
    setStatus(`Image écartée : ${CAPTURE_REJECTIONS[reason] ?? CAPTURE_ADVICE[reason] ?? reason}.`);
  }, []);

  const grab = useCallback(async (manual: boolean) => {
    if (!video.current || busy.current) return;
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

  useEffect(() => {
    if (!active) { setLive(null); setAuto(false); hashes.current = []; autoCount.current = 0; return; }
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let frames = 0, fpsSince = performance.now(), fps: number | null = null, handle = 0;
    const element = video.current;
    const count = () => { frames += 1; if (element && !stopped) handle = element.requestVideoFrameCallback(count); };
    if (element && "requestVideoFrameCallback" in element) handle = element.requestVideoFrameCallback(count);
    const history: (Point[] | null)[] = [];
    const canvas = document.createElement("canvas");
    const tick = async () => {
      const started = performance.now();
      const v = video.current;
      if (v?.videoWidth && document.visibilityState === "visible") {
        const scale = Math.min(1, PREVIEW_WIDTH / v.videoWidth);
        canvas.width = Math.round(v.videoWidth * scale);
        canvas.height = Math.round(v.videoHeight * scale);
        canvas.getContext("2d")!.drawImage(v, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
        try {
          if (blob) {
            const analysis = await analyzeImage(blob);
            if (stopped) return;
            const corners = analysis.corners ? (analysis.corners.map(([x, y]) => [x / scale, y / scale]) as Point[]) : null;
            history.push(corners);
            if (history.length > 8) history.shift();
            if (started - fpsSince > 1000) { fps = Math.round((frames * 1000) / (started - fpsSince)); frames = 0; fpsSince = started; }
            setLive({ width: v.videoWidth, height: v.videoHeight, corners, problems: liveProblems(analysis.warnings, corners),
                      stable: isStable(history, v.videoWidth, v.videoHeight), latency: Math.round(performance.now() - started), fps });
          }
        } catch { /* une analyse d'aperçu manquée n'interrompt pas le flux */ }
      }
      if (!stopped) timer = setTimeout(() => void tick(), Math.max(0, MIN_PERIOD_MS - (performance.now() - started)));
    };
    void tick();
    return () => { stopped = true; clearTimeout(timer); if (element && handle) element.cancelVideoFrameCallback(handle); };
  }, [active, video]);

  // Capture automatique : conditions réunies ET document immobile ; sinon la raison est affichée (au plus toutes les 3 s).
  const lastNotice = useRef(0);
  useEffect(() => {
    if (!auto || !live) return;
    if (full || autoCount.current >= MAX_AUTO) { setAuto(false); setStatus("Plateau plein : retirez des captures avant de continuer."); return; }
    if (live.problems.length === 0 && live.stable) { void grab(false); return; }
    if (live.problems.length && performance.now() - lastNotice.current > 3000) { lastNotice.current = performance.now(); reject(live.problems[0]!); }
  }, [auto, live, full, grab, reject]);

  const ready = !!live && live.problems.length === 0;
  return (
    <div className={active ? "flex flex-col gap-3" : "hidden"}>
      <div className="relative overflow-hidden rounded-xl bg-black">
        <video ref={video} playsInline muted className="max-h-[60vh] w-full object-contain" aria-label={label} data-testid={`${source}-preview`} />
        {live?.corners && (
          <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${live.width} ${live.height}`} preserveAspectRatio="xMidYMid meet" data-testid="live-overlay">
            <polygon points={ordered(live.corners).map((p) => p.join(",")).join(" ")} fill="none" strokeWidth={Math.max(3, live.width / 220)}
              stroke={ready && live.stable ? "#22c55e" : ready ? "#38bdf8" : "#f59e0b"} />
          </svg>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs" data-testid="live-indicators">
        <Badge tone={live?.corners ? "success" : "warning"}>{live?.corners ? "Document détecté" : "Document non détecté"}</Badge>
        <Badge tone={ready ? "success" : "warning"}>{ready ? "Qualité suffisante" : "Qualité à améliorer"}</Badge>
        <Badge tone={live?.stable ? "success" : "neutral"}>{live?.stable ? "Stable" : "En mouvement"}</Badge>
        {live && <span className="text-muted-foreground tabular">analyse {live.latency} ms{live.fps !== null ? ` · ${live.fps} images/s` : ""}</span>}
      </div>
      {live && live.problems.length > 0 && <ul className="list-disc pl-5 text-sm text-warning" data-testid="live-advice" aria-live="polite">{live.problems.map((p) => <li key={p}>{CAPTURE_ADVICE[p] ?? p}</li>)}</ul>}
      <div className="flex flex-wrap items-center gap-4">
        <Button onClick={() => void grab(true)} disabled={full} data-testid={source === "webcam" ? "capture-manual" : "phone-capture"}><Square className="h-4 w-4" /> Capturer maintenant (manuel)</Button>
        <label className="flex items-center gap-2 text-sm"><Switch label="Capture automatique assistée" checked={auto} onCheckedChange={setAuto} /> Capture automatique quand le document est net et immobile</label>
      </div>
      <p className="text-sm text-muted-foreground" aria-live="polite" data-testid="capture-status">{status} {count > 0 && `${count} capture(s) dans le plateau.`}</p>
      {Object.keys(rejections).length > 0 && <p className="text-xs text-muted-foreground">Écartées : {Object.entries(rejections).map(([k, v]) => `${CAPTURE_REJECTIONS[k] ?? CAPTURE_ADVICE[k] ?? k} ×${v}`).join(" · ")}</p>}
    </div>
  );
}
