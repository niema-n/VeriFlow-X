import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

type Tone = "info" | "success" | "danger" | "warning";
interface ToastItem { id: number; tone: Tone; title: string; description?: string }
const ToastContext = createContext<{ notify: (t: Omit<ToastItem, "id">) => void } | null>(null);
const tones: Record<Tone, string> = {
  info: "border-info/40", success: "border-success/50", warning: "border-warning/50", danger: "border-danger/50",
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => setItems((current) => current.filter((i) => i.id !== id)), []);
  const notify = useCallback((t: Omit<ToastItem, "id">) => {
    const id = Date.now() + Math.random();
    setItems((current) => [...current.slice(-3), { ...t, id }]);
    setTimeout(() => dismiss(id), t.tone === "danger" ? 12_000 : 6_000);
  }, [dismiss]);
  const value = useMemo(() => ({ notify }), [notify]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
        {items.map((t) => (
          <div key={t.id} role={t.tone === "danger" ? "alert" : "status"} className={cn("pointer-events-auto flex items-start gap-3 rounded-lg border bg-card p-3 text-sm shadow-lg", tones[t.tone])}>
            <div className="min-w-0 flex-1"><p className="font-semibold">{t.title}</p>{t.description && <p className="text-muted-foreground">{t.description}</p>}</div>
            <button type="button" aria-label="Fermer la notification" className="cursor-pointer rounded p-1 text-muted-foreground hover:bg-muted" onClick={() => dismiss(t.id)}><X className="h-4 w-4" /></button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast hors ToastProvider");
  return ctx;
}
