import { useEffect, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { FileImage, FileText, FileWarning } from "lucide-react";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

/** Aperçu local d'un fichier choisi (image, ou première page d'un PDF). Rien n'est envoyé au serveur. */
export function FileThumbnail({ file }: { file: File }) {
  const image = /\.(png|jpe?g)$/i.test(file.name);
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    setFailed(false);
    if (image) {
      const created = URL.createObjectURL(file);
      setUrl(created);
      return () => URL.revokeObjectURL(created);
    }
    let cancelled = false;
    let destroy: (() => Promise<void>) | null = null;
    (async () => {
      try {
        const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()), standardFontDataUrl: "/pdfjs/standard_fonts/" });
        destroy = () => task.destroy();
        const page = await (await task.promise).getPage(1);
        const target = canvas.current;
        const context = target?.getContext("2d");
        if (cancelled || !target || !context) return;
        const viewport = page.getViewport({ scale: 112 / page.getViewport({ scale: 1 }).width });
        target.width = viewport.width;
        target.height = viewport.height;
        await page.render({ canvas: target, canvasContext: context, viewport }).promise;
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => { cancelled = true; void destroy?.(); };
  }, [file, image]);

  const Icon = failed ? FileWarning : image ? FileImage : FileText;
  return (
    <a className="relative flex h-20 w-14 shrink-0 items-start justify-center overflow-hidden rounded-md border border-border bg-muted focus-visible:outline-2"
      href="#apercu" aria-label={`Aperçu de ${file.name}`} title="Ouvrir l'aperçu"
      onClick={(e) => { e.preventDefault(); window.open(URL.createObjectURL(file), "_blank", "noopener"); }}>
      {failed ? <Icon className="mt-6 h-6 w-6 text-muted-foreground" aria-hidden />
        : image ? (url && <img src={url} alt="" className="h-full w-full bg-white object-cover object-top" onError={() => setFailed(true)} />)
          : <canvas ref={canvas} className="w-full bg-white" />}
      <span className="absolute bottom-0 w-full bg-card/90 text-center text-[10px] font-semibold uppercase">{file.name.split(".").pop()}</span>
    </a>
  );
}
