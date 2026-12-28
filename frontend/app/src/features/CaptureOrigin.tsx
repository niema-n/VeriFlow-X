import { Download } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { downloadCaptureOriginal, useCaptureProvenance } from "@/lib/queries";
import { downloadBlob, formatDateTime } from "@/lib/utils";

const SOURCES: Record<string, string> = { webcam: "Webcam", phone: "Téléphone", mp4: "Vidéo", image: "Image importée" };

/** Provenance d'une capture : rien n'est affiché pour un document importé autrement. */
export function CaptureOrigin({ documentId }: { documentId: number }) {
  const capture = useCaptureProvenance(documentId).data?.capture;
  const { notify } = useToast();
  if (!capture) return null;

  const download = async () => {
    try {
      const { blob } = await downloadCaptureOriginal(documentId);
      downloadBlob(blob, `original-${documentId}.${blob.type === "image/png" ? "png" : "jpg"}`);
    } catch (e) {
      notify({ tone: "danger", title: "Image d'origine indisponible", description: e instanceof Error ? e.message : "Erreur" });
    }
  };

  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-border p-3 text-sm" data-testid="capture-origin">
      <span className="font-semibold">Capture</span>
      <Badge tone="neutral">{SOURCES[capture.source] ?? capture.source}</Badge>
      <Badge tone="neutral">image d'origine {capture.width}×{capture.height}</Badge>
      {capture.full_resolution && <Badge tone="success">Photo pleine résolution</Badge>}
      <span className="text-muted-foreground">enregistrée le {formatDateTime(capture.recorded_at)} par {capture.recorded_by}</span>
      <Button size="sm" variant="outline" onClick={() => void download()}><Download className="h-4 w-4" /> Image d'origine</Button>
    </div>
  );
}
