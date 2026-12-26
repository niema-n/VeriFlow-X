import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CameraOff, Square } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Switch } from "@/components/ui/form";
import { analyzeImage } from "@/lib/queries";
import { CAMERA_ERRORS, frameToBlob, isDuplicate, negotiationReport, type Candidate, type NegotiationReport } from "@/lib/capture";
import { CAPTURE_REJECTIONS } from "@/lib/labels";
import type { CaptureAnalysis } from "@/lib/schemas";

const RESOLUTIONS: [number, number][] = [[1280, 720], [1920, 1080], [2560, 1440]];
const AUTO_INTERVAL_MS = 2000;
const MAX_AUTO = 8;

export function toCandidate(blob: Blob, analysis: CaptureAnalysis, extra: Partial<Candidate> & Pick<Candidate, "source" | "manual">): Candidate {
  return {
    id: crypto.randomUUID(), blob, url: URL.createObjectURL(blob), width: analysis.width, height: analysis.height,
    corners: analysis.corners, detected: analysis.corners !== null, dpi: analysis.estimated_dpi, warnings: analysis.warnings, ...extra,
  };
}

export function WebcamSource({ onCandidate, count }: { onCandidate: (c: Candidate) => void; count: number }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const hashes = useRef<bigint[]>([]);
  const busy = useRef(false);
  const autoCount = useRef(0);
  const [resolution, setResolution] = useState("1920x1080");
  const [active, setActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<NegotiationReport | null>(null);
  const [auto, setAuto] = useState(false);
  const [status, setStatus] = useState<string>("");
  const [rejections, setRejections] = useState<Record<string, number>>({});

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    if (video.current) video.current.srcObject = null;
    setActive(false);
    setAuto(false);
  }, []);
  useEffect(() => stop, [stop]);

  const start = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(CAMERA_ERRORS.SecurityError);
      return;
    }
    const [w, h] = resolution.split("x").map(Number) as [number, number];
    try {
      // Demande explicite : le navigateur affiche sa propre invite de permission, rien ne démarre avant ce clic.
      const media = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: w }, height: { ideal: h } }, audio: false });
      stream.current = media;
      const settings = media.getVideoTracks()[0]?.getSettings();
      setReport(negotiationReport([w, h], [settings?.width ?? 0, settings?.height ?? 0]));
      if (video.current) {
        video.current.srcObject = media;
        await video.current.play();
      }
      setActive(true);
      hashes.current = [];
      autoCount.current = 0;
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      setError(CAMERA_ERRORS[name] ?? "Impossible de démarrer la caméra.");
    }
  };

  const grab = useCallback(async (manual: boolean) => {
    if (!video.current || busy.current) return;
    busy.current = true;
    try {
      const frame = await frameToBlob(video.current);
      if (!manual && isDuplicate(frame.hash, hashes.current)) {
        setRejections((r) => ({ ...r, duplicate: (r.duplicate ?? 0) + 1 }));
        setStatus("Image identique à une capture déjà retenue (doublon).");
        return;
      }
      const analysis = await analyzeImage(frame.blob);
      if (!manual && !analysis.automatic_capture.would_be_accepted) {
        const reason = analysis.automatic_capture.reason;
        setRejections((r) => ({ ...r, [reason]: (r[reason] ?? 0) + 1 }));
        setStatus(`Image écartée : ${CAPTURE_REJECTIONS[reason] ?? reason}.`);
        return;
      }
      hashes.current.push(frame.hash);
      if (!manual) autoCount.current += 1;
      onCandidate(toCandidate(frame.blob, analysis, { source: "webcam", manual, hash: frame.hash }));
      setStatus(manual ? "Capture manuelle ajoutée." : "Capture automatique retenue.");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Capture impossible.");
    } finally {
      busy.current = false;
    }
  }, [onCandidate]);

  useEffect(() => {
    if (!auto || !active) return;
    const timer = setInterval(() => { if (autoCount.current < MAX_AUTO) void grab(false); else setAuto(false); }, AUTO_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [auto, active, grab]);

  return (
    <div className="flex flex-col gap-4">
      {!active && (
        <Alert tone="info" title="La caméra reste éteinte tant que vous ne l'activez pas">
          Le navigateur vous demandera l'autorisation. Le flux vidéo reste dans votre navigateur ; seules les images que vous capturez sont envoyées à l'API locale pour analyse.
        </Alert>
      )}
      {error && <Alert tone="danger" title="Caméra indisponible">{error}</Alert>}
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Résolution demandée">{(p) => <Select {...p} value={resolution} disabled={active} onChange={(e) => setResolution(e.target.value)}>{RESOLUTIONS.map(([w, h]) => <option key={`${w}x${h}`} value={`${w}x${h}`}>{w}×{h}</option>)}</Select>}</Field>
        {!active ? <Button onClick={() => void start()}><Camera className="h-4 w-4" /> Activer la caméra</Button> : <Button variant="outline" onClick={stop}><CameraOff className="h-4 w-4" /> Arrêter la caméra</Button>}
      </div>
      <div className={active ? "" : "hidden"}>
        <video ref={video} playsInline muted className="max-h-[60vh] w-full rounded-lg bg-black object-contain" aria-label="Aperçu de la caméra" data-testid="webcam-preview" />
        {report && (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm" data-testid="negotiation">
            <Badge tone={report.matched ? "success" : "warning"}>Résolution reçue : {report.actual[0]}×{report.actual[1]}</Badge>
            {report.warning && <span className="text-warning">{report.warning}</span>}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-4">
          <Button onClick={() => void grab(true)} data-testid="capture-manual"><Square className="h-4 w-4" /> Capturer maintenant (manuel)</Button>
          <label className="flex items-center gap-2 text-sm"><Switch label="Capture automatique assistée" checked={auto} onCheckedChange={setAuto} /> Capture automatique assistée (une image toutes les 2 s, qualité et résolution contrôlées, doublons écartés)</label>
        </div>
        <p className="mt-2 text-sm text-muted-foreground" aria-live="polite" data-testid="capture-status">{status} {count > 0 && `${count} capture(s) dans le plateau.`}</p>
        {Object.keys(rejections).length > 0 && <p className="text-xs text-muted-foreground">Écartées : {Object.entries(rejections).map(([k, v]) => `${CAPTURE_REJECTIONS[k] ?? k} ×${v}`).join(" · ")}</p>}
      </div>
    </div>
  );
}
