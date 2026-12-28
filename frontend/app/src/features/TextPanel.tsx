import { useState } from "react";
import { Alert, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { requestBlob } from "@/lib/api";
import { anomalyLabel, documentTypeLabel, durationLabel, extractionMethodLabel, fieldLabel, scoreLabel } from "@/lib/labels";
import { useProvenance, useReextract } from "@/lib/queries";
import { useAuth } from "@/lib/auth";
import type { DocumentRecord } from "@/lib/schemas";
import { downloadBlob, formatDateTime } from "@/lib/utils";
import type { Highlight } from "./FieldsPanel";

const ENGINE_REASONS: Record<string, string> = {
  primary_engine: "moteur principal", policy_easyocr: "politique EasyOCR", requested_engine: "moteur demandé",
  tesseract_unavailable_fallback: "Tesseract indisponible", fallback_insufficient_first_reading: "première lecture insuffisante", sparse_second_reading: "seconde lecture, texte épars", arabic_reading: "lecture avec l'arabe", arabic_not_present: "arabe absent", second_engine_no_measured_benefit: "second moteur sans gain mesuré",
};
const engineReason = (code: string) => ENGINE_REASONS[code] ?? (code.startsWith("tesseract_failed_fallback") ? "échec de Tesseract" : code);
const STEPS: Record<string, string> = { load_ms: "chargement", preprocessing_ms: "prétraitement", ocr_ms: "OCR", extraction_ms: "extraction", validation_ms: "validation" };

const PREPROCESSING: Record<string, string> = {
  rotation_deg: "rotation (°)", deskew_deg: "redressement (°)", scale: "échelle", rules_removed: "filets retirés",
  inverted_areas: "aplats inversés", psm: "mode de page", max_edge: "côté maximal (px)",
};
const preprocessingLabel = (steps: Record<string, unknown>) =>
  Object.entries(steps).map(([k, v]) => `${PREPROCESSING[k] ?? k} : ${v === true ? "oui" : v === false ? "non" : String(v)}`).join(", ") || "aucun enregistré";

/** Texte, pages et métadonnées relus en base : ouvrir cet onglet ne relance jamais l'OCR. */
export function TextPanel({ doc, onShow }: { doc: DocumentRecord; onShow: (highlight: Highlight) => void }) {
  const [runId, setRunId] = useState<number | null>(null);
  const [variant, setVariant] = useState<"raw" | "normalized">("raw");
  const [pageNumber, setPageNumber] = useState(1);
  const query = useProvenance(doc.id, runId);
  const reextract = useReextract(doc.id);
  const { can } = useAuth();
  const { notify } = useToast();

  if (query.isLoading) return <div data-testid="provenance-loading"><Skeleton className="h-64" /></div>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} title="Texte et provenance indisponibles" />;
  const { state, message, run, history } = query.data!;
  const busy = reextract.isPending || state === "processing" || history.some((h) => h.status === "running");
  const text = (variant === "raw" ? run?.raw_text : run?.normalized_text) ?? "";
  const page = run?.pages.find((p) => p.number === pageNumber) ?? run?.pages[0];
  const scanned = !run || run.pages.some((p) => p.method !== "pymupdf");
  const textTitle = run && !run.pages.some((p) => p.method !== "pymupdf") && run.pages.length > 0 ? "Texte extrait (PDF natif)" : "Texte OCR";

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      notify({ tone: "success", title: "Texte copié" });
    } catch {
      notify({ tone: "danger", title: "Copie impossible", description: "Le navigateur a refusé l'accès au presse-papiers." });
    }
  };
  const download = async () => {
    try {
      const { blob } = await requestBlob("GET", `/documents/${doc.id}/text-provenance/export?variant=${variant}${run ? `&run_id=${run.id}` : ""}`);
      downloadBlob(blob, `document-${doc.id}-${variant}.txt`);
    } catch (e) {
      notify({ tone: "danger", title: "Export impossible", description: e instanceof Error ? e.message : "Erreur" });
    }
  };
  const again = (engine: "tesseract" | "easyocr") =>
    reextract.mutate(engine, {
      onSuccess: (result) => setRunId(result.run_id),
      onError: (e) => notify({ tone: "danger", title: "Réextraction impossible", description: e.message }),
    });

  return (
    <div className="flex flex-col gap-5">
      {state === "processing" && <Alert tone="info" title="Traitement en cours">{message}</Alert>}
      {state === "failed" && <Alert tone="danger" title="Échec de l'extraction">{message}</Alert>}
      {state === "empty" && <Alert tone="warning" title="Aucun texte">{message}</Alert>}
      {state === "not_run" && <Alert tone="info" title="Pas encore analysé">{message}</Alert>}

      {can("documents:ocr") && doc.document_type === "invoice" && scanned && (
        <section aria-label="Réextraction" className="flex flex-wrap items-center gap-2 text-sm">
          <span>Réextraire avec :</span>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => again("tesseract")}>Tesseract</Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => again("easyocr")}>EasyOCR</Button>
          <span className="text-xs text-muted-foreground" aria-live="polite">{busy ? "Réextraction en cours : vous pouvez continuer à travailler." : "La facture et les corrections ne sont pas modifiées."}</span>
        </section>
      )}

      {history.length > 1 && (
        <label className="flex items-center gap-2 text-sm">Exécution
          <select aria-label="Exécution affichée" className="h-8 rounded-md border border-input bg-card px-2 text-sm" value={run?.id ?? ""} onChange={(e) => setRunId(Number(e.target.value))}>
            {history.map((h) => <option key={h.id} value={h.id}>#{h.id} · {h.kind === "reextraction" ? `essai ${h.method}` : "analyse de référence"} · {formatDateTime(h.created_at)}{h.status === "failed" ? " · échec" : h.status === "running" ? " · en cours" : ""}</option>)}
          </select>
        </label>
      )}

      {run && (
        <>
          <section aria-label="Métadonnées d'extraction">
            <h3 className="mb-2 text-sm font-semibold">Métadonnées et provenance</h3>
            {!run.metadata_available && <Alert tone="info" className="mb-2">Extraction antérieure à l'enregistrement des métadonnées : moteur détaillé, coordonnées, scores et durées indisponibles.</Alert>}
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Document</dt><dd>#{doc.id} · {documentTypeLabel(doc.document_type)} · {doc.supplier}</dd>
              <dt className="text-muted-foreground">Nature</dt><dd>{run.kind === "reextraction" ? "Réextraction (essai, facture inchangée)" : "Analyse de référence"}</dd>
              <dt className="text-muted-foreground">Mode</dt><dd>{extractionMethodLabel(run.method)}</dd>
              <dt className="text-muted-foreground">Traité le</dt><dd>{formatDateTime(run.processed_at ?? run.created_at)}</dd>
              <dt className="text-muted-foreground">Statut</dt><dd>{run.status === "failed" ? `Échec (${run.error})` : run.status === "empty" ? "Aucun texte" : !run.status ? "Non enregistré" : state === "processing" && run.status !== "running" ? "Réussi (résultat précédent) — une nouvelle lecture est en cours" : run.status === "running" ? "Lecture en cours" : "Réussi"}</dd>
              <dt className="text-muted-foreground">Durée du traitement</dt><dd data-testid="run-duration">{durationLabel(run.duration_ms)}{run.from_cache ? " (calcul initial, résultat mémorisé)" : ""}</dd>
              <dt className="text-muted-foreground">Détail</dt><dd>{Object.entries(run.timings).length ? Object.entries(run.timings).map(([k, v]) => `${STEPS[k] ?? k} ${durationLabel(v)}`).join(" · ") : "non mesuré"}</dd>
              <dt className="text-muted-foreground">Attente en file</dt><dd>{durationLabel(run.wait_ms)}</dd>
              <dt className="text-muted-foreground">Identifiant d'exécution</dt><dd className="break-all font-mono text-xs">{run.run_id ?? "non enregistré"}</dd>
              <dt className="text-muted-foreground">Empreinte du document</dt><dd className="break-all font-mono text-xs">{run.document_sha256 ?? "non enregistrée"}</dd>
              <dt className="text-muted-foreground">Version de la chaîne</dt><dd>{run.pipeline_version ?? "historique"}</dd>
            </dl>
          </section>
          <section aria-label="Provenance par page">
            <h3 className="mb-2 text-sm font-semibold">Provenance par page</h3>
            <Table>
              <THead><TR><TH>Page</TH><TH>Moteur</TH><TH>Score moyen</TH><TH>Prétraitements</TH></TR></THead>
              <TBody>{run.pages.map((p) => (
                <TR key={p.number}>
                  <TD className="tabular">{p.number}</TD>
                  <TD>{p.method === "pymupdf" ? "Texte natif (PyMuPDF)" : (p.engine ?? p.method)}{p.engine_version && <span className="block text-xs text-muted-foreground">{p.engine_version}</span>}{p.engine_reason && <span className="block text-xs text-muted-foreground">{engineReason(p.engine_reason)}</span>}</TD>
                  <TD className="tabular">{scoreLabel(p.mean_score)}</TD>
                  <TD className="text-xs">{preprocessingLabel(p.preprocessing ?? {})}</TD>
                </TR>
              ))}</TBody>
            </Table>
          </section>
          {(run.attempts?.length ?? 0) > 1 && (
            <section aria-label="Tentatives de lecture">
              <h3 className="mb-2 text-sm font-semibold">Tentatives de lecture ({run.attempts!.length})</h3>
              <Table>
                <THead><TR><TH>Moteur</TH><TH>Motif</TH><TH>Langues</TH><TH>Score moyen</TH><TH>Caractères</TH></TR></THead>
                <TBody>{run.attempts!.map((a, i) => <TR key={i}><TD>{a.engine}</TD><TD className="text-xs">{engineReason(a.reason)}</TD><TD>{a.languages ?? "—"}</TD><TD className="tabular">{scoreLabel(a.mean_score)}</TD><TD className="tabular">{a.characters ?? "—"}</TD></TR>)}</TBody>
              </Table>
              <p className="mt-1 text-xs text-muted-foreground">Le texte affiché vient de la lecture retenue ; une valeur contredite entre deux lectures n'est pas affirmée.</p>
            </section>
          )}
          <section aria-label="Texte brut">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <h3 className="mr-auto text-sm font-semibold">{textTitle} ({text.length} caractères)</h3>
              <select aria-label="Variante du texte" className="h-8 rounded-md border border-input bg-card px-2 text-sm" value={variant} onChange={(e) => setVariant(e.target.value as "raw" | "normalized")}>
                <option value="raw">Brut</option><option value="normalized" disabled={!run.normalized_text}>Normalisé{run.normalized_text ? "" : " (indisponible)"}</option>
              </select>
              <Button size="sm" variant="outline" disabled={!text} onClick={() => void copy()}>Copier</Button>
              <Button size="sm" variant="outline" disabled={!text} onClick={() => void download()}>Exporter en TXT</Button>
            </div>
            <pre tabIndex={0} aria-label={textTitle} className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-muted p-3 font-mono text-xs" data-testid="raw-text">{text || "(aucun texte)"}</pre>
          </section>
          {page && page.lines.length > 0 && (
            <section aria-label="Mots reconnus">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">Lignes reconnues</h3>
                {run.pages.length > 1 && (
                  <select aria-label="Page des lignes reconnues" className="h-8 rounded-md border border-input bg-card px-2 text-sm" value={page.number} onChange={(e) => setPageNumber(Number(e.target.value))}>
                    {run.pages.map((p) => <option key={p.number} value={p.number}>Page {p.number}</option>)}
                  </select>
                )}
              </div>
              <ol className="max-h-64 overflow-auto rounded-lg border border-border">
                {page.lines.map((line, i) => {
                  const areas = line.map((w) => w.area).filter((a): a is number[] => !!a);
                  const scores = line.map((w) => w.score).filter((s): s is number => s !== null);
                  return (
                    <li key={i}>
                      <button type="button" data-testid="ocr-line" className="flex w-full cursor-pointer justify-between gap-3 px-3 py-1 text-left text-xs hover:bg-muted" onClick={() => onShow({ page: page.number, areas, label: `ligne ${i + 1}` })}>
                        <span className="font-mono">{line.map((w) => w.text).join(" ")}</span>
                        <span className="tabular shrink-0 text-muted-foreground">score min. {scoreLabel(scores.length ? Math.min(...scores) : null)}</span>
                      </button>
                    </li>
                  );
                })}
              </ol>
              <p className="mt-1 text-xs text-muted-foreground">Score natif du moteur, non calibré : ce n'est pas une probabilité d'exactitude.</p>
            </section>
          )}
          {run.warnings && Array.isArray(run.warnings) && run.warnings.length > 0 && <Alert tone="warning" title="Anomalies de cette exécution"><ul className="list-disc pl-5">{(run.warnings as string[]).map((w) => <li key={w}>{anomalyLabel(w)}</li>)}</ul></Alert>}
          {run.kind === "reextraction" && query.data!.fields.length > 0 && (
            <section aria-label="Champs de l'essai">
              <h3 className="mb-2 text-sm font-semibold">Champs lus par cet essai <Badge tone="info">non enregistrés sur la facture</Badge></h3>
              <ul className="text-sm">{query.data!.fields.map((f) => <li key={f.name}>{fieldLabel(f.name)} : {f.value ?? "—"} ({f.state_label})</li>)}</ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
