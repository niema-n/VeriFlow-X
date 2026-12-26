import type { ReactNode } from "react";
import { Badge, type Tone } from "@/components/ui/badge";
import { CONNECTION_LABELS, jobStatusLabel, validationLabel } from "@/lib/labels";
import type { Anomaly } from "@/lib/analytics";

export const ValidationBadge = ({ status }: { status: string }) => (
  <Badge tone={status === "approved" ? "success" : status === "rejected" ? "danger" : "warning"}>{validationLabel(status)}</Badge>
);
export const JobBadge = ({ status }: { status: string }) => (
  <Badge tone={status === "succeeded" ? "success" : status === "failed" ? "danger" : status === "retry_scheduled" ? "warning" : "info"}>{jobStatusLabel(status)}</Badge>
);
export const ConnectionBadge = ({ state }: { state: string }) => {
  const meta = CONNECTION_LABELS[state] ?? { label: state, tone: "neutral" as const };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
};
const severityTone: Record<Anomaly["severity"], Tone> = { high: "danger", medium: "warning", low: "info" };
const severityLabel: Record<Anomaly["severity"], string> = { high: "Élevée", medium: "Moyenne", low: "Faible" };
export const SeverityBadge = ({ severity }: { severity: Anomaly["severity"] }) => <Badge tone={severityTone[severity]}>{severityLabel[severity]}</Badge>;

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: Tone }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className={`tabular mt-1 text-3xl font-semibold ${tone === "danger" ? "text-danger" : tone === "warning" ? "text-warning" : tone === "success" ? "text-success" : ""}`}>{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
