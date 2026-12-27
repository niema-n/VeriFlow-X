import { useCallback, useEffect, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, EmptyState } from "@/components/ui/feedback";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/status";
import { CandidateReview } from "@/features/CandidateReview";
import { ImageSource, VideoSource } from "@/features/FileSources";
import { WebcamSource } from "@/features/WebcamSource";
import { PhoneSource } from "@/features/PhoneSource";
import { CaptureResults, type Sent } from "@/features/CaptureResults";
import { isDuplicate } from "@/lib/capture";
import type { Candidate } from "@/lib/capture";

export function Capture() {
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const urls = useRef<string[]>([]);
  const [sent, setSent] = useState<Sent[]>([]);

  const add = useCallback((c: Candidate) => { urls.current.push(c.url); setCandidates((list) => [...list, c]); setSelectedId((current) => current ?? c.id); }, []);
  const addMany = useCallback((cs: Candidate[]) => { cs.forEach((c) => urls.current.push(c.url)); setCandidates((list) => [...list, ...cs]); setSelectedId((current) => current ?? cs[0]?.id ?? null); }, []);
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);
  const selected = candidates.find((c) => c.id === selectedId) ?? null;
  const sentHashes = candidates.flatMap((c) => (c.transmitted && c.hash !== undefined ? [c.hash] : []));
  const remove = (id: string) => { setCandidates((list) => list.filter((c) => c.id !== id)); setSelectedId((cur) => (cur === id ? null : cur)); };

  return (
    <>
      <PageHeader title="Capture caméra et vidéo" description="Webcam, téléphone, vidéo MP4 ou image : le pipeline OpenCV détecte le document, vous confirmez les quatre coins, puis la capture redressée part à l'OCR hybride. Le modèle neuronal n'est pas utilisé (non qualifié)." />
      <Alert tone="info" className="mb-4" title="Revue humaine obligatoire">Toute capture reste « à revoir » : aucune facture n'est approuvée automatiquement. La webcam et le téléphone physiques restent à qualifier sur matériel réel.</Alert>
      <ol className="mb-4 grid gap-2 text-sm sm:grid-cols-3" aria-label="Étapes de la capture">
        {([["Capturer", candidates.length > 0], ["Vérifier les coins et transmettre", sent.length > 0], ["Lire le résultat", false]] as const).map(([label, done], i) => {
          const current = i === (sent.length > 0 ? 2 : candidates.length > 0 ? 1 : 0);
          return <li key={label} aria-current={current ? "step" : undefined} className={`flex items-center gap-2 rounded-xl border px-3 py-2 ${current ? "border-primary bg-primary/10 font-semibold" : "border-border"}`}><span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs ${done ? "bg-success text-white" : "bg-muted"}`}>{done ? "✓" : i + 1}</span>{label}</li>;
        })}
      </ol>
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader><CardTitle>1. Source</CardTitle><CardDescription>Choisissez comment obtenir des captures.</CardDescription></CardHeader>
            <CardContent>
              <Tabs defaultValue="webcam">
                <TabsList aria-label="Source de capture"><TabsTrigger value="webcam">Webcam</TabsTrigger><TabsTrigger value="phone">Téléphone</TabsTrigger><TabsTrigger value="video">Vidéo MP4</TabsTrigger><TabsTrigger value="image">Image</TabsTrigger></TabsList>
                <TabsContent value="webcam"><WebcamSource onCandidate={add} count={candidates.length} /></TabsContent>
                <TabsContent value="phone"><PhoneSource onCandidate={add} count={candidates.length} /></TabsContent>
                <TabsContent value="video"><VideoSource onCandidates={addMany} /></TabsContent>
                <TabsContent value="image"><ImageSource onCandidate={add} /></TabsContent>
              </Tabs>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Plateau de captures ({candidates.length})</CardTitle><CardDescription>Sélectionnez une capture pour confirmer ses coins.</CardDescription></CardHeader>
            <CardContent>
              {candidates.length === 0 ? <EmptyState title="Aucune capture">Activez la caméra, importez une vidéo ou une image.</EmptyState> : (
                <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3" data-testid="tray">
                  {candidates.map((c) => (
                    <li key={c.id} className={`overflow-hidden rounded-lg border-2 ${c.id === selectedId ? "border-primary" : "border-border"}`}>
                      <button type="button" className="block w-full cursor-pointer" onClick={() => setSelectedId(c.id)} aria-label={`Sélectionner la capture ${c.source}${c.seconds !== undefined ? ` à ${c.seconds.toFixed(1)} s` : ""}`} aria-pressed={c.id === selectedId}>
                        <img src={c.url} alt="" className="aspect-video w-full object-cover" />
                      </button>
                      <div className="flex items-center justify-between gap-1 p-1.5 text-xs">
                        <span className="flex flex-wrap gap-1">{c.transmitted ? <Badge tone="success">Transmise</Badge> : c.warnings.length ? <Badge tone="warning">{c.warnings.length} alerte(s)</Badge> : <Badge tone="neutral">{c.dpi ? `${c.dpi} DPI` : "—"}</Badge>}</span>
                        <Button size="icon" variant="ghost" aria-label="Retirer cette capture" onClick={() => remove(c.id)}><Trash2 className="h-3.5 w-3.5" /></Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
        <div className="flex flex-col gap-4">
        <CaptureResults sent={sent} />
        <Card>
          <CardHeader><CardTitle>2. Confirmation et transmission</CardTitle><CardDescription>Coins, redressement, résolution, puis envoi à l'OCR.</CardDescription></CardHeader>
          <CardContent>
            {selected ? <CandidateReview key={selected.id} candidate={selected} alreadySent={selected.hash !== undefined && isDuplicate(selected.hash, sentHashes)} onTransmitted={(id, batch, name) => { setSent((list) => [{ batchId: batch, name, at: Date.now() }, ...list]); setCandidates((list) => list.map((c) => (c.id === id ? { ...c, transmitted: batch } : c))); }} /> : <EmptyState title="Sélectionnez une capture">Le détecteur propose les quatre coins ; vous les confirmez ou les déplacez.</EmptyState>}
          </CardContent>
        </Card>
        </div>
      </div>
    </>
  );
}
