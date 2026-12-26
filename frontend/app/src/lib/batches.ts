import { z } from "zod";

/** Lots soumis depuis CE navigateur (l'API n'a pas de liste de lots) : seul l'identifiant et la date sont conservés localement, jamais le contenu. */
const KEY = "veriflow.batches.v1";
const MAX = 30;
const TrackedSchema = z.array(z.object({ id: z.string().regex(/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/), total: z.number().int().nonnegative(), submittedAt: z.string(), label: z.string().max(120) }));
export type TrackedBatch = z.infer<typeof TrackedSchema>[number];

export function listTrackedBatches(storage: Pick<Storage, "getItem"> = localStorage): TrackedBatch[] {
  try {
    const parsed = TrackedSchema.safeParse(JSON.parse(storage.getItem(KEY) ?? "[]"));
    return parsed.success ? parsed.data : [];
  } catch {
    return [];
  }
}

export function trackBatch(batch: Omit<TrackedBatch, "submittedAt">, storage: Pick<Storage, "getItem" | "setItem"> = localStorage, now = new Date()): TrackedBatch[] {
  const current = listTrackedBatches(storage).filter((b) => b.id !== batch.id);
  const next = [{ ...batch, submittedAt: now.toISOString() }, ...current].slice(0, MAX);
  storage.setItem(KEY, JSON.stringify(next));
  window.dispatchEvent(new Event("veriflow:batches"));
  return next;
}

export function forgetBatch(id: string, storage: Pick<Storage, "getItem" | "setItem"> = localStorage) {
  storage.setItem(KEY, JSON.stringify(listTrackedBatches(storage).filter((b) => b.id !== id)));
  window.dispatchEvent(new Event("veriflow:batches"));
}
