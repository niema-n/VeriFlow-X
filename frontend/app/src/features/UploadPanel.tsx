import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import { Upload } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/form";
import { BatchesProgress } from "@/features/batches";
import { FileThumbnail } from "@/features/FileThumbnail";
import { useToast } from "@/components/ui/toast";
import { request } from "@/lib/api";
import { useSubmitBatch } from "@/lib/queries";
import { BatchItemsSchema, InspectionSchema, type Inspection } from "@/lib/schemas";
import { documentTypeLabel } from "@/lib/labels";
import { cn, formatBytes } from "@/lib/utils";

const MAX_BYTES = 10 * 1024 * 1024; // même limite que l'API (10 Mo par fichier)
const ACCEPTED = [".pdf", ".jpg", ".jpeg", ".png"];
export const MAX_FILES = 50;

export function validateFiles(files: File[]): { ok: File[]; problems: string[] } {
  const ok: File[] = [];
  const problems: string[] = [];
  for (const file of files) {
    const extension = file.name.toLowerCase().match(/\.[a-z0-9]+$/)?.[0] ?? "";
    if (!ACCEPTED.includes(extension)) problems.push(`${file.name} : format non pris en charge (PDF, JPG ou PNG).`);
    else if (file.size === 0) problems.push(`${file.name} : fichier vide.`);
    else if (file.size > MAX_BYTES) problems.push(`${file.name} : ${formatBytes(file.size)} dépasse 10 Mo.`);
    else ok.push(file);
  }
  if (ok.length > MAX_FILES) {
    problems.push(`Seuls les ${MAX_FILES} premiers fichiers sont retenus.`);
    ok.length = MAX_FILES;
  }
  return { ok, problems };
}

export function UploadPanel() {
  const [files, setFiles] = useState<File[]>([]);
  const [problems, setProblems] = useState<string[]>([]);
  const [documentType, setDocumentType] = useState("invoice");
  const [typeChosen, setTypeChosen] = useState(false);
  const [supplier, setSupplier] = useState("");
  const [perFile, setPerFile] = useState<Record<string, string>>({});
  const [submitted, setSubmitted] = useState<string[]>([]);
  const [types, setTypes] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [hints, setHints] = useState<Record<string, Inspection>>({});
  const [inspecting, setInspecting] = useState(false);

  // Propositions avant envoi : elles ne servent que si l'opérateur n'a rien saisi ni choisi.
  const inspect = async (chosen: File[]) => {
    const fresh = chosen.filter((f) => !hints[`${f.name}|${f.size}`]).slice(0, 10);
    if (fresh.length === 0) return;
    setInspecting(true);
    try {
      const form = new FormData();
      fresh.forEach((f) => form.append("files", f));
      const { files: found } = await request("POST", "/batches/inspect", InspectionSchema, { form });
      const entries = found.map((hint, i) => [`${fresh[i]!.name}|${fresh[i]!.size}`, hint] as const);
      setHints((previous) => ({ ...previous, ...Object.fromEntries(entries) }));
    } catch {
      /* sans proposition, l'import reste possible : l'opérateur saisit lui-même */
    }
    setInspecting(false);
  };
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const submit = useSubmitBatch();
  const { notify } = useToast();

  const add = (incoming: File[]) => {
    const { ok, problems: p } = validateFiles([...files, ...incoming]);
    setFiles(ok);
    setProblems(p);
    void inspect(ok);
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDragging(false); add([...e.dataTransfer.files]); };
  const supplierOf = (file: File) => (perFile[`${file.name}|${file.size}`] ?? (supplier.trim() || (hints[`${file.name}|${file.size}`]?.suggested_supplier ?? ""))).trim();
  const kindOf = (file: File) => types[`${file.name}|${file.size}`] ?? (typeChosen ? documentType : (hints[`${file.name}|${file.size}`]?.suggested_type ?? documentType));
  const missing = files.some((f) => !supplierOf(f));
  const supplierError = missing ? "Chaque fichier doit avoir un fournisseur (commun ou propre à la ligne)." : supplier.length > 200 ? "200 caractères maximum." : null;

  // Un lot par fournisseur : le contrat de l'API reste inchangé, un échec n'annule pas les autres lots.
  const send = async () => {
    if (supplierError || files.length === 0) return;
    const groups = new Map<string, { name: string; kind: string; group: File[] }>();
    for (const file of files) {
      const name = supplierOf(file), kind = kindOf(file);
      const key = JSON.stringify([name, kind]);
      groups.set(key, { name, kind, group: [...(groups.get(key)?.group ?? []), file] });
    }
    setSending(true);
    const ids: string[] = [];
    const refused: string[] = [];
    let rest = files;
    for (const { name, kind, group } of groups.values()) {
      try {
        const batch = await submit.mutateAsync({ files: group, documentType: kind, supplier: name });
        ids.push(batch.id);
        if (batch.job_count < batch.total) {  // le motif du refus est affiché ici, pas seulement dans le suivi
          const detail = await request("GET", `/batches/${batch.id}/items?offset=0&limit=100`, BatchItemsSchema);
          refused.push(...detail.items.filter((item) => item.status === "failed" && item.error).map((item) => `${String(item.name)} : ${String(item.error)}`));
        }
        if (batch.job_count > 0) rest = rest.filter((f) => !group.includes(f));
        notify({ tone: batch.job_count === 0 ? "danger" : "success", title: batch.job_count === 0 ? "Aucun fichier accepté" : "Lot accepté", description: `${name} : ${batch.job_count}/${batch.total} fichier(s) en traitement${batch.replayed ? " (lot déjà reçu)" : ""}.` });
      } catch (e) {
        notify({ tone: "danger", title: `Envoi impossible (${name})`, description: e instanceof Error ? e.message : "Erreur" });
      }
    }
    setSubmitted(ids);
    setFiles(rest);
    setProblems(refused);
    if (rest.length === 0) { setPerFile({}); setTypes({}); }
    setSending(false);
  };

  const hintOf = (f: File) => hints[`${f.name}|${f.size}`];
  const stateOf = (f: File): [tone: "neutral" | "danger" | "warning" | "success" | "info", label: string] => {
    const hint = hintOf(f);
    if (hint?.error) return ["danger", "Sera refusé"];
    if (!hint && inspecting) return ["info", "Analyse…"];
    if (!supplierOf(f)) return ["warning", "Fournisseur requis"];
    if (hint && hint.duplicate_of.length > 0) return ["warning", "Déjà importé"];
    return ["success", "Prêt"];
  };
  const step = submitted.length > 0 && files.length === 0 ? 3 : files.length > 0 ? 2 : 1;

  return (
    <Card className="overflow-hidden rounded-2xl">
      <CardHeader className="border-b border-border bg-gradient-to-r from-primary/10 via-card to-accent/10">
        <CardTitle>Importer des documents</CardTitle>
        <CardDescription>PDF, JPG ou PNG (10 Mo maximum par fichier, 50 fichiers par lot). Le traitement OCR est asynchrone et suivi en direct.</CardDescription>
        <ol className="mt-2 flex flex-wrap gap-2 text-xs" aria-label="Étapes de l'import">{["Choisir", "Vérifier", "Suivre"].map((label, i) => (
          <li key={label} aria-current={step === i + 1 ? "step" : undefined} className={cn("flex items-center gap-1.5 rounded-full border px-2.5 py-1", step === i + 1 ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground")}><span className="font-semibold">{i + 1}</span>{label}</li>
        ))}</ol>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 pt-4">
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn("flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed text-center transition", files.length ? "p-3 sm:flex-row sm:justify-center" : "p-8", dragging ? "scale-[1.01] border-primary bg-primary/10" : "border-border bg-muted/40 hover:border-primary/60")}
        >
          <span className="rounded-2xl bg-primary/10 p-3 text-primary" aria-hidden><Upload className={cn(files.length ? "h-5 w-5" : "h-7 w-7")} /></span>
          <p className="text-sm font-medium">{dragging ? "Relâchez pour ajouter" : "Glissez-déposez vos fichiers ici ou"}</p>
          <Button variant="outline" onClick={() => input.current?.click()}>Choisir des fichiers</Button>
          {!files.length && <p className="flex flex-wrap justify-center gap-1.5 text-xs text-muted-foreground"><Badge tone="neutral">Factures</Badge><Badge tone="neutral">Bons de commande</Badge><Badge tone="neutral">Bons de livraison</Badge><Badge tone="neutral">Plusieurs fournisseurs à la fois</Badge></p>}
          <input ref={input} data-testid="file-input" type="file" multiple accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" className="sr-only" aria-label="Choisir des fichiers à importer" onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = ""; }} />
        </div>
        {problems.length > 0 && <Alert tone="warning" title="Fichiers écartés ou refusés"><ul className="list-disc pl-5">{problems.map((p) => <li key={p}>{p}</li>)}</ul></Alert>}
        {inspecting && <p className="text-xs text-muted-foreground" aria-live="polite">Analyse des fichiers (type et fournisseur proposés)…</p>}
        <div className="grid gap-4 rounded-2xl border border-border p-3 sm:grid-cols-2">
          <Field label="Type de document">{(p) => <Select {...p} value={documentType} onChange={(e) => { setDocumentType(e.target.value); setTypeChosen(true); }}><option value="invoice">Facture</option><option value="purchase_order">Bon de commande</option><option value="delivery_note">Bon de livraison</option></Select>}</Field>
          <Field label="Fournisseur" error={files.length > 0 ? supplierError : null} hint="Commun à tous les fichiers, sauf ceux dont le fournisseur est saisi sur leur ligne.">{(p) => <Input {...p} value={supplier} maxLength={200} onChange={(e) => setSupplier(e.target.value)} placeholder="Nom du fournisseur" />}</Field>
        </div>
        {files.length > 0 && (
          <ul className="flex flex-col gap-2 text-sm" aria-label="Fichiers sélectionnés" data-testid="import-hints">
            {files.map((f, i) => {
              const id = `${f.name}|${f.size}`, hint = hintOf(f), [tone, label] = stateOf(f);
              return (
                <li key={`${f.name}-${i}`} className={cn("flex gap-3 rounded-2xl border bg-card p-3 shadow-sm", hint?.error ? "border-danger/60" : "border-border")}>
                  <FileThumbnail file={f} />
                  <div className="flex min-w-0 flex-1 flex-col gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="min-w-0 flex-1 truncate font-medium" title={f.name}>{f.name}</span>
                      <span className="tabular text-xs text-muted-foreground">{formatBytes(f.size)}</span>
                      <Badge tone={tone}>{label}</Badge>
                      <Button size="sm" variant="ghost" onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label={`Retirer ${f.name}`}>Retirer</Button>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Select aria-label={`Nature de ${f.name}`} value={types[id] ?? ""} onChange={(e) => setTypes(({ [id]: _old, ...others }) => (e.target.value ? { ...others, [id]: e.target.value } : others))}><option value="">{`Auto : ${documentTypeLabel(kindOf(f))}`}</option><option value="invoice">Facture</option><option value="purchase_order">Bon de commande</option><option value="delivery_note">Bon de livraison</option></Select>
                      <Input aria-label={`Émetteur propre à ${f.name}`} placeholder={supplierOf(f) || "Fournisseur"} maxLength={200} value={perFile[id] ?? ""} onChange={(e) => setPerFile(({ [id]: _old, ...others }) => (e.target.value ? { ...others, [id]: e.target.value } : others))} />
                    </div>
                    {hint && <p className="text-xs text-muted-foreground">
                      {hint.error ? <span className="text-danger">{hint.error}</span> : <>type proposé : {hint.suggested_type ? documentTypeLabel(hint.suggested_type) : "non déterminé"} · fournisseur proposé : {hint.suggested_supplier ?? "non déterminé"}</>}
                      {hint.duplicate_of.length > 0 && <span className="text-warning"> · déjà importé (document {hint.duplicate_of.map((n) => `#${n}`).join(", ")})</span>}
                    </p>}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => void send()} disabled={files.length === 0 || !!supplierError || sending}>{sending ? "Envoi…" : `Importer ${files.length || ""} fichier(s)`.replace("  ", " ")}</Button>
          {files.length > 0 && <Button variant="ghost" onClick={() => { setFiles([]); setProblems([]); setPerFile({}); setTypes({}); }}>Vider la sélection</Button>}
          <Link className="text-sm text-primary underline" to="/exports">Suivre les traitements</Link>
        </div>
        <BatchesProgress ids={submitted} />
      </CardContent>
    </Card>
  );
}
