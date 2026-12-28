import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Download, Send } from "lucide-react";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { CornerEditor } from "@/features/CornerEditor";
import { defaultQuad, validateQuad, type Point } from "@/lib/geometry";
import { CAPTURE_WARNINGS } from "@/lib/labels";
import { keepCaptureOriginal, rectifyImage, useSubmitBatch } from "@/lib/queries";
import type { Candidate } from "@/lib/capture";
import { UNCONFIRMED_SUPPLIER } from "@/lib/supplier";
import type { RectifyInfo } from "@/lib/schemas";
import { downloadBlob } from "@/lib/utils";

/** Confirmation et modification des quatre coins -> redressement OpenCV -> transmission à l'OCR. Rien n'est transmis avant votre action. */
export function CandidateReview({ candidate, alreadySent = false, onTransmitted }: { candidate: Candidate; alreadySent?: boolean; onTransmitted: (id: string, batchId: string, name: string) => void }) {
  const initial = (candidate.corners ?? defaultQuad(candidate.width, candidate.height)) as Point[];
  const [corners, setCorners] = useState<Point[]>(initial);
  const [upscale, setUpscale] = useState(true);
  const [keepOriginal, setKeepOriginal] = useState(false);  // le téléchargement est facultatif : jamais par défaut
  const [storeOriginal, setStoreOriginal] = useState(true); // pièce de comparaison conservée avec le document
  const [documentType, setDocumentType] = useState("invoice");
  const [supplier, setSupplier] = useState("");
  const [rectified, setRectified] = useState<{ png: Blob; url: string; info: RectifyInfo } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = useSubmitBatch();
  const { notify } = useToast();

  // Réinitialise seulement si la capture elle-même change (pas quand son drapeau « transmise » est mis à jour après l'envoi).
  useEffect(() => {
    setCorners((candidate.corners ?? defaultQuad(candidate.width, candidate.height)) as Point[]);
    setRectified(null);
    setError(null);
  }, [candidate.id, candidate.corners, candidate.width, candidate.height]);
  useEffect(() => () => { if (rectified) URL.revokeObjectURL(rectified.url); }, [rectified]);

  const problem = validateQuad(corners, candidate.width, candidate.height);
  
  const rectify = async () => {
    setBusy(true);
    setError(null);
    try {
      const { png, info } = await rectifyImage(candidate.blob, corners, upscale);
      setRectified({ png, url: URL.createObjectURL(png), info });
    } catch (e) {
      setRectified(null);
      setError(e instanceof Error ? e.message : "Redressement impossible.");
    } finally {
      setBusy(false);
    }
  };

  const transmit = () => {
    if (!rectified) return;
    const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
    const jpeg = rectified.png.type === "image/jpeg";
    const file = new File([rectified.png], `capture-${candidate.source}-${stamp}.${jpeg ? "jpg" : "png"}`, { type: jpeg ? "image/jpeg" : "image/png" });  // provenance lisible dans Documents
    if (keepOriginal) downloadBlob(candidate.blob, `capture-originale-${stamp}.${candidate.blob.type === "image/png" ? "png" : "jpg"}`);
    submit.mutate({ files: [file], documentType, supplier: supplier.trim() || UNCONFIRMED_SUPPLIER }, {
      onSuccess: (batch) => { notify({ tone: batch.job_count ? "success" : "danger", title: batch.job_count ? "Capture transmise à l'OCR" : "Capture refusée", description: "La facture sera soumise à revue humaine ; aucune approbation automatique." }); if (batch.job_count) onTransmitted(candidate.id, batch.id, file.name);
        if (batch.job_count && storeOriginal) keepCaptureOriginal(batch.id, candidate.blob, candidate.source, corners, !!candidate.fullResolution)
          .catch((e: Error) => notify({ tone: "danger", title: "Image d'origine non conservée", description: `${e.message} La capture redressée a bien été transmise.` })); },
      onError: (e) => notify({ tone: "danger", title: "Transmission impossible", description: e.message }),
    });
  };

  return (
    <div className="flex flex-col gap-4" data-testid="candidate-review">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="neutral">{candidate.source === "webcam" ? "Webcam" : candidate.source === "phone" ? "Téléphone" : candidate.source === "mp4" ? `Vidéo ${candidate.seconds?.toFixed(1)} s` : "Image importée"}</Badge>
        <Badge tone="neutral">image native {candidate.width}×{candidate.height}</Badge>
        {candidate.dpi !== null && <Badge tone={candidate.dpi < 90 ? "danger" : candidate.dpi < 150 ? "warning" : "success"}>≈ {candidate.dpi} DPI estimés sur la feuille (A4)</Badge>}
        <Badge tone={candidate.detected ? "success" : "warning"}>{candidate.detected ? "Document détecté (OpenCV)" : "Aucune détection : coins par défaut"}</Badge>
        {candidate.manual && <Badge tone="info">Capture manuelle</Badge>}
      </div>
      {candidate.source === "phone" && !candidate.fullResolution && <Alert tone="warning" title="Image extraite de la vidéo">Résolution limitée : pour lire les petits caractères, reprenez avec « Photo haute définition » sur le téléphone.</Alert>}
      {candidate.fullResolution && <Badge tone="success">Photo pleine résolution</Badge>}
      {candidate.warnings.length > 0 && <Alert tone="warning" title="Avertissements de qualité"><ul className="list-disc pl-5" data-testid="quality-warnings">{candidate.warnings.map((w) => <li key={w}>{CAPTURE_WARNINGS[w] ?? w}</li>)}</ul></Alert>}
      <h3 className="text-sm font-semibold">1. Confirmez ou corrigez les quatre coins</h3>
      <CornerEditor imageUrl={candidate.url} width={candidate.width} height={candidate.height} corners={corners} detected={candidate.corners as Point[] | null} onChange={(c) => { setCorners(c); setRectified(null); }} />
      <div className="flex flex-wrap items-center gap-4">
        <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={upscale} onChange={(e) => { setUpscale(e.target.checked); setRectified(null); }} /> Agrandir ×1,5 entre 90 et 120 DPI (gain mesuré en P3)</label>
        <Button onClick={() => void rectify()} disabled={!!problem || busy} data-testid="rectify">{busy ? "Redressement…" : "Confirmer les coins et redresser"}</Button>
        {busy && <Spinner label="Redressement…" />}
      </div>
      {error && <Alert tone="danger" title="Redressement refusé">{error}</Alert>}
      {rectified && (
        <div className="flex flex-col gap-4 rounded-xl border border-border p-4" data-testid="rectified">
          <h3 className="text-sm font-semibold">2. Vérifiez le résultat, puis transmettez</h3>
          <img src={rectified.url} alt="Document redressé" className="max-h-96 self-start rounded-lg border border-border bg-white object-contain" />
          <div className="flex flex-wrap gap-2 text-sm">
            <Badge tone="neutral">{rectified.info.width}×{rectified.info.height}</Badge>
            <Badge tone={rectified.info.below_automatic_minimum ? "danger" : rectified.info.low_resolution ? "warning" : "success"}>≈ {rectified.info.estimated_dpi} DPI</Badge>
            {rectified.info.upscale_factor !== 1 && <Badge tone="info">Agrandi ×{rectified.info.upscale_factor} : pixels interpolés, sans détail ajouté</Badge>}
          </div>
          {rectified.info.below_automatic_minimum && <Alert tone="danger" title="Résolution insuffisante pour un OCR fiable">{CAPTURE_WARNINGS.below_automatic_minimum} Aucun agrandissement n'est appliqué : il fabriquerait des valeurs fausses. Rapprochez le document de la caméra ou utilisez une meilleure résolution.</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Type de document">{(p) => <Select {...p} value={documentType} onChange={(e) => setDocumentType(e.target.value)}><option value="invoice">Facture</option><option value="purchase_order">Bon de commande</option><option value="delivery_note">Bon de livraison</option></Select>}</Field>
            <Field label="Fournisseur" hint="Facultatif : le nom lu sur le document vous sera proposé à confirmer.">{(p) => <Input {...p} value={supplier} maxLength={200} onChange={(e) => setSupplier(e.target.value)} />}</Field>
          </div>
          {alreadySent && !candidate.transmitted && <Alert tone="warning" title="Document peut-être déjà transmis">Cette image ressemble à une capture déjà envoyée. Vérifiez avant de la transmettre : elle créerait un doublon.</Alert>}
          <div className="flex flex-wrap items-center gap-3 rounded-xl border-2 border-primary/40 p-3">
            <Button onClick={transmit} disabled={submit.isPending || !!candidate.transmitted} data-testid="transmit"><Send className="h-4 w-4" /> {submit.isPending ? "Transmission…" : candidate.transmitted ? "Déjà transmise" : "Transmettre à l'OCR"}</Button>
            <span className="text-sm">{candidate.transmitted ? <>Envoyée à la lecture : elle ne peut pas être envoyée deux fois. <Link className="text-primary underline" to="/exports" data-testid="followup">Suivre le traitement</Link></> : "Envoie la capture redressée à la lecture : un document est créé."}</span>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={storeOriginal} disabled={!!candidate.transmitted} onChange={(e) => setStoreOriginal(e.target.checked)} data-testid="store-original" /> Conserver aussi l'image d'origine avec le document (elle montre l'arrière-plan de la photo)</label>
          <details className="rounded-lg border border-border p-3 text-sm">
            <summary className="cursor-pointer font-medium">Facultatif : garder l'image d'origine sur cet ordinateur (rien n'est envoyé)</summary>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <Button size="sm" variant="outline" onClick={() => downloadBlob(candidate.blob, `capture-originale.${candidate.blob.type === "image/png" ? "png" : "jpg"}`)}><Download className="h-4 w-4" /> Télécharger l'original</Button>
              <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={keepOriginal} onChange={(e) => setKeepOriginal(e.target.checked)} /> Conserver la capture originale en même temps que la transmission</label>
            </div>
          </details>
          <p className="text-xs text-muted-foreground">Le traitement OCR est asynchrone. La facture créée restera « en attente » : elle exige une revue humaine et n'est jamais approuvée automatiquement.</p>
        </div>
      )}
    </div>
  );
}
