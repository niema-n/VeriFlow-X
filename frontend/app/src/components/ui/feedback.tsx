import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/utils";
import { ApiError } from "@/lib/api";
import { Button } from "./button";

const alertTones = {
  info: { icon: Info, cls: "border-info/40 bg-info-soft text-info" },
  success: { icon: CheckCircle2, cls: "border-success/40 bg-success-soft text-success" },
  warning: { icon: AlertTriangle, cls: "border-warning/40 bg-warning-soft text-warning" },
  danger: { icon: XCircle, cls: "border-danger/40 bg-danger-soft text-danger" },
};

export function Alert({ tone = "info", title, children, className }: { tone?: keyof typeof alertTones; title?: string; children?: ReactNode; className?: string }) {
  const { icon: Icon, cls } = alertTones[tone];
  return (
    <div role={tone === "danger" || tone === "warning" ? "alert" : "status"} className={cn("flex gap-3 rounded-lg border p-3 text-sm", cls, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? "mt-0.5" : ""}>{children}</div>}
      </div>
    </div>
  );
}

export const Skeleton = ({ className, ...props }: HTMLAttributes<HTMLDivElement>) => <div aria-hidden className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />;

export const Spinner = ({ label = "Chargement…" }: { label?: string }) => (
  <span role="status" className="inline-flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />{label}</span>
);

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-border px-6 py-10 text-center">
      {icon && <div className="text-muted-foreground" aria-hidden>{icon}</div>}
      <p className="font-semibold">{title}</p>
      {children && <p className="max-w-md text-sm text-muted-foreground">{children}</p>}
      {action}
    </div>
  );
}

/** Erreur de chargement : distingue « serveur local injoignable » d'une réponse refusée, avec nouvelle tentative. */
export function ErrorState({ error, onRetry, title = "Impossible de charger ces données" }: { error: unknown; onRetry?: () => void; title?: string }) {
  const network = error instanceof ApiError && error.isNetwork;
  const message = error instanceof Error ? error.message : "Erreur inconnue.";
  return (
    <Alert tone="danger" title={network ? "Serveur local injoignable" : title}>
      <p>{network ? "L'API VeriFlow X ne répond pas (est-elle démarrée ?). Les données affichées peuvent être périmées." : message}</p>
      {onRetry && <Button className="mt-2" size="sm" variant="outline" onClick={onRetry}>Réessayer</Button>}
    </Alert>
  );
}

export function Progress({ value, max = 100, label }: { value: number; max?: number; label: string }) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} className="h-2 w-full overflow-hidden rounded-full bg-muted">
      <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
    </div>
  );
}
