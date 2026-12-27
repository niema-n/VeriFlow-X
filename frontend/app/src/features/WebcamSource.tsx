import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CameraOff } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/form";
import { ScanView } from "@/features/ScanView";
import { CAMERA_ERRORS, negotiationReport, type Candidate, type NegotiationReport } from "@/lib/capture";

const RESOLUTIONS: [number, number][] = [[1280, 720], [1920, 1080], [2560, 1440]];

export function WebcamSource({ onCandidate, count }: { onCandidate: (c: Candidate) => void; count: number }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [resolution, setResolution] = useState("1920x1080");
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([]);
  const [camera, setCamera] = useState("");
  const [active, setActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<NegotiationReport | null>(null);

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    if (video.current) video.current.srcObject = null;
    setActive(false);
  }, []);
  useEffect(() => stop, [stop]);

  // La liste n'a de noms qu'après l'autorisation ; elle suit les branchements et débranchements.
  const listCameras = useCallback(async () => {
    const devices = await navigator.mediaDevices?.enumerateDevices?.();
    setCameras((devices ?? []).filter((d) => d.kind === "videoinput" && d.deviceId));
  }, []);
  useEffect(() => {
    void listCameras();
    navigator.mediaDevices?.addEventListener?.("devicechange", listCameras);
    return () => navigator.mediaDevices?.removeEventListener?.("devicechange", listCameras);
  }, [listCameras]);

  const start = async (deviceId = camera) => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) { setError(CAMERA_ERRORS.SecurityError!); return; }
    stop();
    const [w, h] = resolution.split("x").map(Number) as [number, number];
    try {
      // Demande explicite : le navigateur affiche sa propre invite de permission, rien ne démarre avant ce clic.
      const media = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: w }, height: { ideal: h }, ...(deviceId ? { deviceId: { exact: deviceId } } : {}) }, audio: false });
      stream.current = media;
      const track = media.getVideoTracks()[0];
      const settings = track?.getSettings();
      setReport(negotiationReport([w, h], [settings?.width ?? 0, settings?.height ?? 0]));
      setCamera(settings?.deviceId ?? deviceId);
      track?.addEventListener("ended", () => { stop(); setError("La caméra s'est déconnectée. Rebranchez-la puis réactivez-la."); });
      if (video.current) { video.current.srcObject = media; await video.current.play(); }
      setActive(true);
      void listCameras();
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      setError(CAMERA_ERRORS[name] ?? "Impossible de démarrer la caméra.");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {!active && (
        <Alert tone="info" title="La caméra reste éteinte tant que vous ne l'activez pas">
          Le navigateur vous demandera l'autorisation. Le flux vidéo reste dans votre navigateur ; des images réduites sont analysées par l'API locale pour le contour et la qualité, sans OCR ni enregistrement.
        </Alert>
      )}
      {error && <Alert tone="danger" title="Caméra indisponible">{error}</Alert>}
      <div className="flex flex-wrap items-end gap-3">
        {cameras.length > 0 && <Field label="Caméra">{(p) => <Select {...p} value={camera} onChange={(e) => { setCamera(e.target.value); if (active) void start(e.target.value); }}><option value="">Caméra par défaut</option>{cameras.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Caméra ${i + 1}`}</option>)}</Select>}</Field>}
        <Field label="Résolution demandée">{(p) => <Select {...p} value={resolution} disabled={active} onChange={(e) => setResolution(e.target.value)}>{RESOLUTIONS.map(([w, h]) => <option key={`${w}x${h}`} value={`${w}x${h}`}>{w}×{h}</option>)}</Select>}</Field>
        {!active ? <Button onClick={() => void start()}><Camera className="h-4 w-4" /> Activer la caméra</Button> : <Button variant="outline" onClick={stop}><CameraOff className="h-4 w-4" /> Arrêter la caméra</Button>}
      </div>
      {active && report && (
        <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="negotiation">
          <Badge tone={report.matched ? "success" : "warning"}>Résolution reçue : {report.actual[0]}×{report.actual[1]}</Badge>
          {report.warning && <span className="text-warning">{report.warning}</span>}
        </div>
      )}
      <ScanView video={video} active={active} source="webcam" count={count} onCandidate={onCandidate} label="Aperçu de la caméra" />
    </div>
  );
}
