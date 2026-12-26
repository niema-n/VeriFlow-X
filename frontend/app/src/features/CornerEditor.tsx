import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/feedback";
import { clampPoint, defaultQuad, validateQuad, type Point } from "@/lib/geometry";

const NAMES = ["haut-gauche", "haut-droit", "bas-droit", "bas-gauche"];

interface Props {
  imageUrl: string;
  width: number;
  height: number;
  corners: Point[];
  detected: Point[] | null;
  onChange: (corners: Point[]) => void;
}

/** Édition des quatre coins : glisser (souris, tactile) ou clavier (flèches, Maj = 10 px). Les coordonnées sont en pixels de l'image d'origine. */
export function CornerEditor({ imageUrl, width, height, corners, detected, onChange }: Props) {
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const [scale, setScale] = useState(1);
  const problem = useMemo(() => validateQuad(corners, width, height), [corners, width, height]);

  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setScale(el.getBoundingClientRect().width / width || 1));
    observer.observe(el);
    return () => observer.disconnect();
  }, [width]);

  const toImage = useCallback((event: PointerEvent): Point | null => {
    const el = svg.current;
    const matrix = el?.getScreenCTM();
    if (!el || !matrix) return null;
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return clampPoint([p.x, p.y], width, height);
  }, [width, height]);

  const move = (index: number, point: Point) => onChange(corners.map((c, i) => (i === index ? point : c)));
  const onKey = (index: number) => (e: KeyboardEvent) => {
    const step = e.shiftKey ? 10 : 1;
    const delta: Record<string, Point> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const d = delta[e.key];
    if (!d) return;
    e.preventDefault();
    move(index, clampPoint([corners[index][0] + d[0], corners[index][1] + d[1]], width, height));
  };
  const radius = 14 / scale;

  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-hidden rounded-lg border border-border bg-muted">
        <svg
          ref={svg}
          viewBox={`0 0 ${width} ${height}`}
          className="block h-auto w-full touch-none select-none"
          role="group"
          aria-label="Image avec les quatre coins du document, à ajuster"
          onPointerMove={(e) => { if (drag === null) return; const p = toImage(e); if (p) move(drag, p); }}
          onPointerUp={() => setDrag(null)}
          onPointerCancel={() => setDrag(null)}
          data-testid="corner-editor"
        >
          <image href={imageUrl} width={width} height={height} />
          <polygon points={corners.map((c) => c.join(",")).join(" ")} fill={problem ? "rgba(220,38,38,.18)" : "rgba(13,148,136,.18)"} stroke={problem ? "#dc2626" : "#0d9488"} strokeWidth={2.5 / scale} />
          {corners.map(([x, y], i) => (
            <circle
              key={i}
              cx={x}
              cy={y}
              r={radius}
              tabIndex={0}
              role="slider"
              aria-label={`Coin ${NAMES[i]}`}
              aria-valuetext={`x ${Math.round(x)}, y ${Math.round(y)}`}
              aria-valuenow={Math.round(x)}
              data-testid={`corner-${i}`}
              fill={drag === i ? "#0d9488" : "#fff"}
              stroke={problem ? "#dc2626" : "#0d9488"}
              strokeWidth={3 / scale}
              className="cursor-grab"
              onPointerDown={(e) => { (e.target as Element).setPointerCapture(e.pointerId); setDrag(i); }}
              onKeyDown={onKey(i)}
            />
          ))}
        </svg>
      </div>
      {problem && <Alert tone="danger">{problem}</Alert>}
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>Glissez les poignées, ou focalisez-en une puis utilisez les flèches (Maj = 10 px).</span>
        {detected && <Button size="sm" variant="outline" onClick={() => onChange(detected)}>Rétablir la détection automatique</Button>}
        <Button size="sm" variant="outline" onClick={() => onChange(defaultQuad(width, height))}>Rectangle par défaut</Button>
      </div>
    </div>
  );
}
