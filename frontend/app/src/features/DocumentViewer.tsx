import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import * as pdfjs from "pdfjs-dist";
import type { PDFDocumentProxy } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { ChevronLeft, ChevronRight, RotateCcw, RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { downloadDocument } from "@/lib/queries";
import type { LineItemsResponse } from "@/lib/schemas";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

interface Props {
  documentId: number;
  /** Lignes extraites : leurs cellules portent des positions réelles (points PDF). Aucune autre position n'est affichée. */
  lineItems?: LineItemsResponse | null;
  /** Zone de preuve demandée, en proportions de la page non pivotée. */
  highlight?: { page: number; areas: number[][]; label: string } | null;
  onClearHighlight?: () => void;
}
type Source = { kind: "pdf"; pdf: PDFDocumentProxy } | { kind: "image"; image: HTMLImageElement };

const MIN_ZOOM = 0.4;
const MAX_ZOOM = 4;

export function DocumentViewer({ documentId, lineItems, highlight, onClearHighlight }: Props) {
  const blob = useQuery({ queryKey: ["blob", documentId], queryFn: () => downloadDocument(documentId), staleTime: 5 * 60_000, gcTime: 5 * 60_000 });
  const [source, setSource] = useState<Source | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [overlay, setOverlay] = useState(false);
  const [rendered, setRendered] = useState<{ scale: number; width: number; height: number } | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [available, setAvailable] = useState(0);
  const observer = useRef<ResizeObserver | null>(null);
  // Largeur utile de la zone d'aperçu : « 100 % » signifie « ajusté à la largeur ».
  const area = useCallback((node: HTMLDivElement | null) => {
    observer.current?.disconnect();
    if (!node) return;
    const measure = () => setAvailable(Math.max(0, node.clientWidth - 26));
    observer.current = new ResizeObserver(measure);
    observer.current.observe(node);
    measure();
  }, []);

  useEffect(() => {
    if (!blob.data) return;
    let cancelled = false;
    let taskToDestroy: { destroy: () => Promise<void> } | null = null;
    let imageUrl: string | null = null;
    setSource(null);
    setLoadError(null);
    setPage(1);
    (async () => {
      try {
        const { blob: file } = blob.data;
        if (file.type === "application/pdf" || /pdf/i.test(file.type)) {
          const data = new Uint8Array(await file.arrayBuffer());
          const loading = pdfjs.getDocument({ data, standardFontDataUrl: "/pdfjs/standard_fonts/" });
          taskToDestroy = loading;
          const pdf = await loading.promise;
          if (!cancelled) setSource({ kind: "pdf", pdf });
        } else {
          imageUrl = URL.createObjectURL(file);
          const image = new Image();
          image.src = imageUrl;
          await image.decode();
          if (!cancelled) setSource({ kind: "image", image });
        }
      } catch {
        if (!cancelled) setLoadError("Ce document ne peut pas être affiché (fichier illisible ou format non pris en charge).");
      }
    })();
    return () => {
      cancelled = true;
      void taskToDestroy?.destroy();
      if (imageUrl) URL.revokeObjectURL(imageUrl);
    };
  }, [blob.data]);

  const pages = source?.kind === "pdf" ? source.pdf.numPages : source ? 1 : 0;

  useEffect(() => {
    if (highlight && highlight.page >= 1 && highlight.page <= pages) setPage(highlight.page);
  }, [highlight, pages]);

  useEffect(() => {
    if (!source || !canvas.current || !available) return;
    const target = canvas.current;
    let cancelled = false;
    let task: { cancel: () => void; promise: Promise<unknown> } | null = null;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    (async () => {
      try {
        if (source.kind === "pdf") {
          const p = await source.pdf.getPage(page);
          const turn = (p.rotate + rotation) % 360;
          const scale = (available / p.getViewport({ scale: 1, rotation: turn }).width) * zoom;
          const viewport = p.getViewport({ scale, rotation: turn });
          target.width = Math.floor(viewport.width * ratio);
          target.height = Math.floor(viewport.height * ratio);
          target.style.width = `${Math.floor(viewport.width)}px`;
          target.style.height = `${Math.floor(viewport.height)}px`;
          const context = target.getContext("2d");
          if (!context) return;
          task = p.render({ canvas: target, canvasContext: context, viewport, transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : undefined });
          await task.promise;
          if (!cancelled) setRendered({ scale, width: viewport.width, height: viewport.height });
        } else {
          const { image } = source;
          const quarter = rotation % 180 !== 0;
          const base = available / Math.max(quarter ? image.naturalHeight : image.naturalWidth, 1);
          const w = (quarter ? image.naturalHeight : image.naturalWidth) * base * zoom;
          const h = (quarter ? image.naturalWidth : image.naturalHeight) * base * zoom;
          target.width = Math.floor(w * ratio);
          target.height = Math.floor(h * ratio);
          target.style.width = `${Math.floor(w)}px`;
          target.style.height = `${Math.floor(h)}px`;
          const context = target.getContext("2d");
          if (!context) return;
          context.setTransform(ratio, 0, 0, ratio, 0, 0);
          context.clearRect(0, 0, w, h);
          context.translate(w / 2, h / 2);
          context.rotate((rotation * Math.PI) / 180);
          const dw = image.naturalWidth * base * zoom;
          const dh = image.naturalHeight * base * zoom;
          context.drawImage(image, -dw / 2, -dh / 2, dw, dh);
          if (!cancelled) setRendered(null);
        }
      } catch (error) {
        if (!cancelled && !(error instanceof Error && error.name === "RenderingCancelledException")) setLoadError("Le rendu de la page a échoué.");
      }
    })();
    return () => { cancelled = true; task?.cancel(); };
  }, [source, page, zoom, rotation, available]);

  const go = useCallback((delta: number) => setPage((p) => Math.min(pages, Math.max(1, p + delta))), [pages]);
  const cells = overlay && rendered && rotation % 360 === 0 && source?.kind === "pdf"
    ? (lineItems?.extraction.lines ?? []).flatMap((line) => Object.entries(line.source?.cells ?? {}).flatMap(([column, items]) => (line.source?.page ?? 1) === page ? items.map((c, i) => ({ key: `${line.line_number}-${column}-${i}`, text: c.text, bbox: c.bbox })) : []))
    : [];

  // Rotation de la visionneuse appliquée aux proportions : indépendant du zoom et de la taille de la fenêtre.
  const marks = highlight && highlight.page === page ? highlight.areas.map(([x0, y0, x1, y1]) =>
    rotation === 90 ? [1 - y1, x0, 1 - y0, x1] : rotation === 180 ? [1 - x1, 1 - y1, 1 - x0, 1 - y0] : rotation === 270 ? [y0, 1 - x1, y1, 1 - x0] : [x0, y0, x1, y1]) : [];

  if (blob.isLoading) return <Skeleton className="h-96" />;
  if (blob.isError) return <Alert tone="danger" title="Document indisponible">{blob.error.message}</Alert>;
  return (
    <div className="flex flex-col gap-2" data-testid="document-viewer">
      <div className="flex flex-wrap items-center gap-1 rounded-lg border border-border bg-card p-2" role="toolbar" aria-label="Outils de la visionneuse">
        <Button size="icon" variant="ghost" aria-label="Page précédente" disabled={page <= 1} onClick={() => go(-1)}><ChevronLeft className="h-4 w-4" /></Button>
        <span className="tabular min-w-20 text-center text-sm" aria-live="polite" data-testid="page-indicator">Page {page}/{pages || 1}</span>
        <Button size="icon" variant="ghost" aria-label="Page suivante" disabled={page >= pages} onClick={() => go(1)}><ChevronRight className="h-4 w-4" /></Button>
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <Button size="icon" variant="ghost" aria-label="Zoom arrière" disabled={zoom <= MIN_ZOOM} onClick={() => setZoom((z) => Math.max(MIN_ZOOM, +(z - 0.2).toFixed(2)))}><ZoomOut className="h-4 w-4" /></Button>
        <button type="button" className="tabular min-w-14 cursor-pointer rounded px-1 text-sm hover:bg-muted" aria-label={`${Math.round(zoom * 100)} % : réinitialiser le zoom`} onClick={() => setZoom(1)} data-testid="zoom-indicator">{Math.round(zoom * 100)} %</button>
        <Button size="icon" variant="ghost" aria-label="Zoom avant" disabled={zoom >= MAX_ZOOM} onClick={() => setZoom((z) => Math.min(MAX_ZOOM, +(z + 0.2).toFixed(2)))}><ZoomIn className="h-4 w-4" /></Button>
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <Button size="icon" variant="ghost" aria-label="Pivoter à gauche" onClick={() => setRotation((r) => (r + 270) % 360)}><RotateCcw className="h-4 w-4" /></Button>
        <Button size="icon" variant="ghost" aria-label="Pivoter à droite" onClick={() => setRotation((r) => (r + 90) % 360)}><RotateCw className="h-4 w-4" /></Button>
        <span className="tabular text-xs text-muted-foreground" data-testid="rotation-indicator">{rotation}°</span>
        {lineItems && lineItems.extraction.lines.some((l) => l.source?.cells) && source?.kind === "pdf" && (
          <label className="ml-auto flex cursor-pointer items-center gap-2 text-xs"><input type="checkbox" checked={overlay} onChange={(e) => setOverlay(e.target.checked)} /> Cellules de lignes (positions fournies par l'extraction)</label>
        )}
      </div>
      {highlight && <p className="flex items-center gap-2 text-xs" aria-live="polite">Zone surlignée : {highlight.label} (page {highlight.page})<Button size="sm" variant="ghost" onClick={onClearHighlight}>Effacer le surlignage</Button></p>}
      {loadError && <Alert tone="danger">{loadError}</Alert>}
      <div ref={area} tabIndex={0} role="region" aria-label="Zone d'aperçu du document (défilement au clavier)" className="max-h-[75vh] overflow-auto [scrollbar-gutter:stable] rounded-lg border border-border bg-muted p-3">
        {!source && !loadError ? <Skeleton className="mx-auto h-96 w-72" /> : (
          <div className="relative mx-auto w-fit">
            <canvas ref={canvas} className="bg-white shadow" aria-label={`Aperçu du document ${documentId}, page ${page}`} role="img" />
            {marks.map(([x0, y0, x1, y1], i) => (
              <div key={i} data-testid="highlight" ref={i === 0 ? (node) => node?.scrollIntoView({ block: "nearest", inline: "nearest" }) : undefined} className="pointer-events-none absolute rounded-sm bg-warning/10 outline-2 outline-offset-2 outline-warning outline-solid"
                style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }} />
            ))}
            {cells.map((c) => (
              <div key={c.key} title={c.text} className="pointer-events-none absolute rounded-sm border border-accent bg-accent/15" style={{ left: c.bbox[0] * (rendered?.scale ?? 1), top: c.bbox[1] * (rendered?.scale ?? 1), width: (c.bbox[2] - c.bbox[0]) * (rendered?.scale ?? 1), height: (c.bbox[3] - c.bbox[1]) * (rendered?.scale ?? 1) }} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
