import { useState } from "react";
import { Film, ImagePlus } from "lucide-react";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { analyzeImage, analyzeVideo } from "@/lib/queries";
import { base64ToBlob, type Candidate } from "@/lib/capture";
import { CAPTURE_REJECTIONS } from "@/lib/labels";
import { toCandidate } from "@/features/WebcamSource";
import { formatBytes } from "@/lib/utils";

const MAX_VIDEO = 50 * 1024 * 1024;
const MAX_IMAGE = 12 * 1024 * 1024;

export function VideoSource({ onCandidates }: { onCandidates: (c: Candidate[]) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<{ decoded: number; fps: number; size: number[] | null; rejections: Record<string, number>; kept: number } | null>(null);

  const pick = async (file: File | undefined) => {
    setError(null);
    setSummary(null);
    if (!file) return;
    if (!/\.mp4$/i.test(file.name)) return setError("Seuls les fichiers MP4 sont acceptés.");
    if (file.size > MAX_VIDEO) return setError(`${formatBytes(file.size)} : la vidéo dépasse 50 Mo.`);
    setBusy(true);
    try {
      const result = await analyzeVideo(file);
      const candidates = result.candidates.map((c) => {
        const blob = base64ToBlob(c.image_jpeg_base64, "image/jpeg");
        return toCandidate(blob, {
          width: c.width, height: c.height, corners: c.corners, area_ratio: null, sharpness: c.sharpness, brightness: c.brightness, estimated_dpi: c.estimated_dpi,
          warnings: c.low_resolution ? ["low_resolution"] : [], automatic_capture: { would_be_accepted: true, reason: "accepted" },
          thresholds: { min_sharpness: 50, min_brightness: 20, max_brightness: 245, min_automatic_dpi: 90, recommended_dpi: 120 }, review_required: true, financial_approval: false,
        }, { source: "mp4", manual: false, seconds: c.seconds });
      });
      onCandidates(candidates);
      setSummary({ decoded: result.decoded_frames, fps: result.fps, size: result.size, rejections: result.rejections, kept: candidates.length });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analyse impossible.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">Le serveur local échantillonne une image par seconde (60 s maximum), écarte les images floues, trop sombres, sans document ou en doublon, et vous propose jusqu'à 8 captures. Aucune n'est transmise sans votre confirmation.</p>
      <div className="flex items-center gap-3">
        <Button variant="outline" asChild><label className="cursor-pointer"><Film className="h-4 w-4" /> Choisir un fichier MP4<input data-testid="video-input" type="file" accept="video/mp4,.mp4" className="sr-only" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} /></label></Button>
        {busy && <Spinner label="Analyse de la vidéo…" />}
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      {summary && (
        <Alert tone={summary.kept ? "success" : "warning"} title={`${summary.kept} capture(s) proposée(s)`}>
          <p>{summary.decoded} images lues ({summary.size?.[0]}×{summary.size?.[1]}, {summary.fps} i/s).</p>
          {Object.keys(summary.rejections).length > 0 && <p className="mt-1 flex flex-wrap gap-1">Écartées : {Object.entries(summary.rejections).map(([k, v]) => <Badge key={k} tone="neutral">{CAPTURE_REJECTIONS[k] ?? k} ×{v}</Badge>)}</p>}
        </Alert>
      )}
    </div>
  );
}

export function ImageSource({ onCandidate }: { onCandidate: (c: Candidate) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pick = async (file: File | undefined) => {
    setError(null);
    if (!file) return;
    if (!/\.(jpe?g|png)$/i.test(file.name)) return setError("Seuls les fichiers JPG ou PNG sont acceptés.");
    if (file.size > MAX_IMAGE) return setError(`${formatBytes(file.size)} : l'image dépasse 12 Mo.`);
    setBusy(true);
    try {
      const analysis = await analyzeImage(file, file.name);
      onCandidate(toCandidate(file, analysis, { source: "image", manual: true }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analyse impossible.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">Importez une photo ou un scan : le document est détecté, puis vous confirmez les quatre coins avant le redressement.</p>
      <div className="flex items-center gap-3">
        <Button variant="outline" asChild><label className="cursor-pointer"><ImagePlus className="h-4 w-4" /> Choisir une image<input data-testid="image-input" type="file" accept="image/jpeg,image/png,.jpg,.jpeg,.png" className="sr-only" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} /></label></Button>
        {busy && <Spinner label="Analyse de l'image…" />}
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
    </div>
  );
}
