import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError, optional, request, requestBlob } from "./api";
import {
  BatchItemsSchema, BatchSchema, CaptureAnalysisSchema, CaptureVideoSchema, ConnectorSchema, ConnectorsSchema, ConnectStartSchema, CorrectionResponseSchema, DisconnectSchema,
  DocumentSchema, DocumentsSchema, DocumentSearchSchema, ExportSchema, FieldsSchema, HealthSchema, LineItemsSchema, MatchingSchema, MatchingSuggestionSchema, MatchingBatchSchema, MatchingRunsSchema, MatchingRunDetailSchema, MatchingDecisionSchema, MatchingAnomaliesSchema, AnomalyListSchema, AnomalyDetailSchema, AnomalyActionSchema, AssigneesSchema, AnomalyBulkSchema, RectifyInfoSchema, RunsSchema, SavedFieldsSchema, StatsSchema,
  ProcurementSchema, StreamSchema, SyncStartSchema, DriveBrowseSchema, type RectifyInfo,
  TextProvenanceSchema, ReextractSchema, RecentBatchesSchema, ProcessingSchema, SummarySchema,
  AuditPageSchema, AuditVerificationSchema, DecisionSchema, PasswordChangedSchema, SessionSchema, SystemMetricsSchema, SystemStatusSchema, UserSchema, UsersSchema,
} from "./schemas";
import { trackBatch } from "./batches";

export const keys = {
  health: ["health"] as const, documents: ["documents"] as const, document: (id: number) => ["document", id] as const, export: ["export"] as const,
  fields: (id: number) => ["fields", id] as const, saved: (id: number) => ["saved", id] as const, lines: (id: number) => ["lines", id] as const,
  stream: ["stream"] as const, batch: (id: string) => ["batch", id] as const, batchItems: (id: string) => ["batch-items", id] as const,
  connectors: ["connectors"] as const, runs: (id: string) => ["runs", id] as const, stats: (id: string) => ["stats", id] as const,
};

export const useHealth = () => useQuery({ queryKey: keys.health, queryFn: () => request("GET", "/health", HealthSchema), refetchInterval: 15_000, retry: false });
export const useDocuments = (poll: number | false = 20_000) => useQuery({ queryKey: keys.documents, queryFn: () => request("GET", "/documents/", DocumentsSchema), refetchInterval: poll });
// Liste paginée côté serveur ; préfixe « documents » : toute invalidation des documents la rafraîchit.
export const useDocumentSearch = (query: string) => useQuery({ queryKey: [...keys.documents, "search", query], queryFn: () => request("GET", `/documents/search?${query}`, DocumentSearchSchema), refetchInterval: 20_000, placeholderData: keepPreviousData });
// Compteurs et listes de choix : indépendants de la page, rafraîchis moins souvent pour ne pas la retarder.
export const useDocumentFacets = () => useQuery({ queryKey: [...keys.documents, "facets"], queryFn: () => request("GET", "/documents/search?size=1", DocumentSearchSchema), refetchInterval: 60_000 });
export const useDocument = (id: number) => useQuery({ queryKey: keys.document(id), queryFn: () => request("GET", `/documents/${id}`, DocumentSchema) });
export const useExport = (poll: number | false = 20_000) => useQuery({ queryKey: keys.export, queryFn: () => request("GET", "/invoices?limit=5000", ExportSchema), refetchInterval: poll });
export const useFields = (id: number, enabled = true) => useQuery({ queryKey: keys.fields(id), queryFn: () => request("GET", `/documents/${id}/fields`, FieldsSchema), enabled });
export const useProvenance = (id: number, runId: number | null = null, enabled = true) => useQuery({
  queryKey: ["provenance", id, runId], enabled,
  queryFn: () => request("GET", `/documents/${id}/text-provenance${runId ? `?run_id=${runId}` : ""}`, TextProvenanceSchema),
  refetchInterval: (q) => (q.state.data?.state === "processing" || q.state.data?.history.some((h) => h.status === "running") ? 3000 : false),
});
export function useReextract(id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (engine: "tesseract" | "easyocr") => request("POST", `/documents/${id}/reextract?engine=${engine}`, ReextractSchema),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["provenance", id] }),
  });
}
export const useSavedFields = (id: number) => useQuery({ queryKey: keys.saved(id), queryFn: () => optional(request("GET", `/documents/${id}/saved-fields`, SavedFieldsSchema)) });
export const useLineItems = (id: number, enabled = true) => useQuery({ queryKey: keys.lines(id), queryFn: () => request("GET", `/documents/${id}/line-items`, LineItemsSchema), enabled, retry: false });
export const useProcurement = (id: number, enabled: boolean) => useQuery({ queryKey: ["procurement", id], queryFn: () => request("GET", `/documents/${id}/procurement-lines`, ProcurementSchema), enabled, retry: false });
export const useStream = () => useQuery({ queryKey: keys.stream, queryFn: () => request("GET", "/stream/recent?limit=20", StreamSchema), refetchInterval: 15_000 });
export const useDriveBrowse = (id: string, parentId: string, enabled: boolean, pageToken: string | null = null) => useQuery({
  queryKey: ["drive-browse", id, parentId, pageToken],
  queryFn: () => request("GET", `/connectors/${id}/browse?parent_id=${encodeURIComponent(parentId)}${pageToken ? `&page_token=${encodeURIComponent(pageToken)}` : ""}`, DriveBrowseSchema),
  enabled, staleTime: 30_000, retry: false,
});
export const useLocalWatcher = () => useQuery({ queryKey: ["local-watcher"], queryFn: () => request("GET", "/stream/watcher", z.looseObject({ state: z.enum(["running", "stopped", "error"]), inbox_name: z.string().nullable(), supplier: z.string().nullable(), poll_seconds: z.number(), received: z.number(), last_error: z.string().nullable() })), refetchInterval: 3000 });

export const useBatch = (id: string) => useQuery({
  queryKey: keys.batch(id), queryFn: () => request("GET", `/batches/${id}`, BatchSchema),
  refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running" || q.state.data.status === "retry_scheduled") ? 2000 : false),
});
export const useBatchList = (ids: string[]) => useQueries({
  queries: ids.map((id) => ({
    queryKey: keys.batch(id), queryFn: () => request("GET", `/batches/${id}`, BatchSchema),
    refetchInterval: (q: { state: { data?: { status: string } } }) => (["queued", "running", "retry_scheduled"].includes(q.state.data?.status ?? "") ? 2000 : false),
  })),
});
export function useRetry(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (positions: number[] | null) => request("POST", `/batches/${id}/retry`, z.looseObject({ requeued: z.array(z.number()) }), { json: { positions } }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: keys.batch(id) }); void qc.invalidateQueries({ queryKey: keys.batchItems(id) }); },
  });
}
export function useRetryAll() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (ids: string[]) => {
      for (const id of ids) await request("POST", `/batches/${id}/retry`, z.looseObject({ requeued: z.array(z.number()) }), { json: { positions: null } });
    },
    onSettled: () => void qc.invalidateQueries(),
  });
}
export const useSummary = (query: string) => useQuery({
  queryKey: ["dashboard-summary", query], queryFn: () => request("GET", `/dashboard/summary?${query}`, SummarySchema), refetchInterval: 20_000, placeholderData: (previous) => previous,
});
export const useProcessing = (query: string) => useQuery({
  queryKey: ["dashboard-processing", query], queryFn: () => request("GET", `/dashboard/processing?${query}`, ProcessingSchema), refetchInterval: 20_000, placeholderData: (previous) => previous,
});
export const useRecentBatches = (limit = 20, offset = 0) => useQuery({ queryKey: ["batches", limit, offset], queryFn: () => request("GET", `/batches?limit=${limit}&offset=${offset}`, RecentBatchesSchema), refetchInterval: 15_000 });
export const useBatchItems = (id: string, enabled = true, offset = 0) => useQuery({
  queryKey: [...keys.batchItems(id), offset], enabled, queryFn: () => request("GET", `/batches/${id}/items?offset=${offset}&limit=100`, BatchItemsSchema),
  refetchInterval: (q) => (q.state.data?.items.some((i) => i.status !== "succeeded" && i.status !== "failed") ? 2000 : false),
});

export const useConnectors = () => useQuery({ queryKey: keys.connectors, queryFn: () => request("GET", "/connectors", ConnectorsSchema), refetchInterval: 10_000 });
export const useConnectorRuns = (id: string) => useQuery({
  queryKey: keys.runs(id), queryFn: () => request("GET", `/connectors/${id}/runs?limit=20`, RunsSchema),
  refetchInterval: (q) => (q.state.data?.[0]?.status === "running" ? 1500 : 15_000),
});
export const useConnectorStats = (id: string) => useQuery({ queryKey: keys.stats(id), queryFn: () => request("GET", `/connectors/${id}/stats`, StatsSchema), refetchInterval: 15_000 });

export function useSubmitBatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ files, documentType, supplier }: { files: File[]; documentType: string; supplier: string }) => {
      const form = new FormData();
      form.append("document_type", documentType);
      form.append("supplier", supplier);
      for (const file of files) form.append("files", file, file.name);
      try {
        return await request("POST", "/batches", BatchSchema, { form, headers: { "Idempotency-Key": crypto.randomUUID() } });
      } catch (error) {
        // Un envoi entièrement refusé a malgré tout un rapport persisté et un vrai identifiant de lot.
        if (error instanceof ApiError && error.status === 422) {
          const parsed = BatchSchema.safeParse(error.body);
          if (parsed.success && parsed.data.job_count === 0) return parsed.data;
        }
        throw error;
      }
    },
    onSuccess: (batch, vars) => {
      trackBatch({ id: batch.id, total: batch.total, label: vars.files.length === 1 ? vars.files[0].name.slice(0, 120) : `${vars.files.length} fichiers` });
      void qc.invalidateQueries({ queryKey: keys.documents });
    },
  });
}

export function useCorrectInvoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ invoiceId, ...body }: { invoiceId: number; field_name: string; new_value: string | null; reason: string; expected_value?: string | null }) =>
      request("PATCH", `/invoices/${invoiceId}/correct`, CorrectionResponseSchema, { json: body }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.export });
      void qc.invalidateQueries({ queryKey: ["fields"] });
      void qc.invalidateQueries({ queryKey: ["saved"] });
    },
  });
}

export const useMatchingPreview = () => useMutation({
  mutationFn: (selection: MatchingSelection) => request("POST", "/matching/preview", MatchingSchema, { json: selection }),
});
export interface MatchingSelection { invoice_document_id: number; purchase_order_document_id: number; delivery_note_document_ids: number[]; additional_purchase_order_document_ids?: number[] }
export const useMatchingSuggestion = () => useMutation({
  mutationFn: (invoice_document_id: number) => request("POST", "/matching/suggest", MatchingSuggestionSchema, { json: { invoice_document_id } }),
});
export function useMatchingBatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request("POST", "/matching/batch", MatchingBatchSchema, { json: {} }),
    onSuccess: () => void qc.invalidateQueries(),
  });
}
export const useMatchingRuns = (query: string) => useQuery({ queryKey: ["matching-runs", query], queryFn: () => request("GET", `/matching/runs?${query}`, MatchingRunsSchema), placeholderData: keepPreviousData });
export const useMatchingRun = (id: number | null) => useQuery({ queryKey: ["matching-run", id], queryFn: () => request("GET", `/matching/runs/${id}`, MatchingRunDetailSchema), enabled: id !== null });
export function useMatchingDecision() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, ...body }: { runId: number; action: "approve" | "reject" | "cancel"; reason: string; expected_version: number }) =>
      request("POST", `/matching/runs/${runId}/decision`, MatchingDecisionSchema, { json: body }),
    onSettled: () => void qc.invalidateQueries(),
  });
}
export const useAnomalies = (query: string) => useQuery({ queryKey: ["anomalies", query], queryFn: () => request("GET", `/anomalies?${query}`, AnomalyListSchema), placeholderData: keepPreviousData, refetchInterval: 30_000 });
export const useAnomaly = (id: number | null) => useQuery({ queryKey: ["anomaly", id], queryFn: () => request("GET", `/anomalies/${id}`, AnomalyDetailSchema), enabled: id !== null });
export const useAssignees = (enabled: boolean) => useQuery({ queryKey: ["anomaly-assignees"], queryFn: () => request("GET", "/anomalies/assignees", AssigneesSchema), enabled });
export function useAnomalyAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: number; action: string; reason: string; expected_version: number; assignee?: string | null }) =>
      request("POST", `/anomalies/${id}/action`, AnomalyActionSchema, { json: body }),
    onSettled: () => void qc.invalidateQueries(),
  });
}
export function useAnomalyBulk() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { ids: number[]; action: string; reason: string; assignee?: string | null }) => request("POST", "/anomalies/bulk", AnomalyBulkSchema, { json: body }),
    onSettled: () => void qc.invalidateQueries(),
  });
}
export const useMatchingAnomalies = () => useQuery({ queryKey: ["matching-anomalies"], queryFn: () => request("GET", "/matching/anomalies", MatchingAnomaliesSchema), retry: false });
/* Enregistre le résultat : le serveur le recalcule à partir des mêmes identifiants (rien du navigateur n'est stocké). */
export function useRecordMatching() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (selection: MatchingSelection) => request("POST", "/matching/runs", MatchingSchema, { json: selection }),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

export function useAcceptAnomaly() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ invoiceId, message, reason }: { invoiceId: number; message: string; reason: string }) =>
      request("POST", `/invoices/${invoiceId}/anomalies/accept`, z.looseObject({ invoice_id: z.number() }), { json: { message, reason } }),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

export function useConnectorActions() {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: keys.connectors });
  return {
    create: useMutation({ mutationFn: (body: { provider: string; name: string; scope: Record<string, unknown>; supplier: string; document_type: string }) => request("POST", "/connectors", ConnectorSchema, { json: body }), onSuccess: refresh }),
    connect: useMutation({ mutationFn: (id: string) => request("POST", `/connectors/${id}/connect`, ConnectStartSchema), onSuccess: refresh }),
    disconnect: useMutation({ mutationFn: (id: string) => request("POST", `/connectors/${id}/disconnect`, DisconnectSchema), onSuccess: refresh }),
    sync: useMutation({
      mutationFn: (id: string) => request("POST", `/connectors/${id}/sync`, SyncStartSchema, { json: {} }),
      onSuccess: (_d, id) => { void refresh(); void qc.invalidateQueries({ queryKey: keys.runs(id) }); void qc.invalidateQueries({ queryKey: keys.stats(id) }); },
    }),
    browse: (id: string, parentId: string) => request("GET", `/connectors/${id}/browse?parent_id=${encodeURIComponent(parentId)}`, DriveBrowseSchema),
    selectFolder: useMutation({ mutationFn: ({ id, folder_id }: { id: string; folder_id: string }) => request("PUT", `/connectors/${id}/scope`, ConnectorSchema, { json: { folder_id } }), onSuccess: refresh }),
    importFiles: useMutation({
      mutationFn: ({ id, file_ids }: { id: string; file_ids: string[] }) => request("POST", `/connectors/${id}/import`, SyncStartSchema, { json: { file_ids } }),
      onSuccess: (_data, vars) => { void refresh(); void qc.invalidateQueries({ queryKey: keys.runs(vars.id) }); void qc.invalidateQueries({ queryKey: keys.stats(vars.id) }); void qc.invalidateQueries({ queryKey: keys.documents }); },
    }),
    schedule: useMutation({ mutationFn: ({ id, minutes }: { id: string; minutes: number | null }) => request("PUT", `/connectors/${id}/schedule`, ConnectorSchema, { json: { interval_minutes: minutes } }), onSuccess: refresh }),
  };
}

export function useLocalWatcherActions() {
  const qc = useQueryClient();
  const state = z.looseObject({ state: z.enum(["running", "stopped", "error"]), inbox_name: z.string().nullable(), supplier: z.string().nullable(), poll_seconds: z.number(), received: z.number(), last_error: z.string().nullable() });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["local-watcher"] });
  return {
    start: useMutation({ mutationFn: (body: { inbox_path: string; supplier: string; document_type: string; poll_seconds: number }) => request("POST", "/stream/watcher/start", state, { json: body }), onSuccess: refresh }),
    stop: useMutation({ mutationFn: () => request("POST", "/stream/watcher/stop", state, { json: {} }), onSuccess: refresh }),
  };
}

export const analyzeImage = (blob: Blob, name = "capture.jpg") => {
  const form = new FormData();
  form.append("image", blob, name);
  return request("POST", "/captures/analyze", CaptureAnalysisSchema, { form });
};
/** Aperçu en direct : route légère, avec sa propre limite (ne consomme pas celle de la capture et de l'OCR). */
export const previewImage = (blob: Blob) => {
  const form = new FormData();
  form.append("image", blob, "apercu.jpg");
  return request("POST", "/captures/preview", CaptureAnalysisSchema, { form });
};
export const analyzeVideo = (file: File) => {
  const form = new FormData();
  form.append("file", file, file.name);
  return request("POST", "/captures/video", CaptureVideoSchema, { form });
};
export async function rectifyImage(blob: Blob, corners: [number, number][], upscale: boolean): Promise<{ png: Blob; info: RectifyInfo }> {
  const form = new FormData();
  form.append("image", blob, "capture.jpg");
  form.append("corners", JSON.stringify(corners));
  form.append("upscale", String(upscale));
  const { blob: png, headers } = await requestBlob("POST", "/captures/rectify", { form });
  const info = RectifyInfoSchema.safeParse(JSON.parse(headers.get("X-Capture-Info") ?? "null"));
  if (!info.success) throw new ApiError(200, "Réponse de redressement inattendue.");
  return { png, info: info.data };
}
const CaptureRecordSchema = z.looseObject({ source: z.string(), width: z.number(), height: z.number(), full_resolution: z.boolean(), recorded_at: z.string(), recorded_by: z.string() });
export const useCaptureProvenance = (id: number) => useQuery({
  queryKey: ["capture-provenance", id], enabled: id > 0,
  queryFn: () => request("GET", `/documents/${id}/capture-provenance`, z.object({ document_id: z.number(), capture: CaptureRecordSchema.nullable() })),
});
export const downloadCaptureOriginal = (id: number) => requestBlob("GET", `/documents/${id}/capture-original`);
/** Joint l'image d'origine au document que le lot vient de créer. Renvoie l'identifiant du document. */
export async function keepCaptureOriginal(batchId: string, original: Blob, source: string, corners: [number, number][], fullResolution: boolean): Promise<number> {
  const listed = await request("GET", `/batches/${batchId}/items`, z.looseObject({ items: z.array(z.looseObject({ document_id: z.number().nullable() })) }));
  const documentId = listed.items[0]?.document_id;
  if (!documentId) throw new Error("Document introuvable pour cette capture.");
  const form = new FormData();
  form.append("file", original, `original.${original.type === "image/png" ? "png" : "jpg"}`);
  form.append("source", source);
  form.append("corners", JSON.stringify(corners));
  form.append("full_resolution", String(fullResolution));
  await request("POST", `/documents/${documentId}/capture-original`, z.looseObject({ document_id: z.number() }), { form });
  return documentId;
}
export const downloadDocument = (id: number) => requestBlob("GET", `/documents/${id}/download`);
export const exportFile = (format: "json" | "csv" | "xlsx", status?: string) => requestBlob("GET", `/exports/invoices.${format}${status ? `?status=${encodeURIComponent(status)}` : ""}`);
export type { z };

/* ---- P5 : session, comptes, audit, état du système ----------------------------------------------------------------------------------- */
export const useSession = () => useQuery({
  queryKey: ["session"], queryFn: async () => {
    try { return await request("GET", "/auth/me", SessionSchema); } catch (error) { if (error instanceof ApiError && error.status === 401) return null; throw error; }
  }, retry: false, staleTime: 30_000, refetchInterval: 60_000,
});
export const useUsers = () => useQuery({ queryKey: ["users"], queryFn: () => request("GET", "/users", UsersSchema) });
export const useAuditEvents = (filters: { action?: string; actor?: string; outcome?: string; before?: number }) => useQuery({
  queryKey: ["audit", filters], queryFn: () => {
    const q = new URLSearchParams({ limit: "50" });
    if (filters.action) q.set("action", filters.action);
    if (filters.actor) q.set("actor", filters.actor);
    if (filters.outcome) q.set("outcome", filters.outcome);
    if (filters.before) q.set("before_id", String(filters.before));
    return request("GET", `/audit/events?${q}`, AuditPageSchema);
  }, refetchInterval: 20_000,
});
export const useAuditVerify = () => useMutation({ mutationFn: () => request("GET", "/audit/verify", AuditVerificationSchema) });
export const useSystemStatus = () => useQuery({ queryKey: ["system-status"], queryFn: () => request("GET", "/system/status", SystemStatusSchema), refetchInterval: 10_000 });
export const useSystemMetrics = () => useQuery({ queryKey: ["system-metrics"], queryFn: () => request("GET", "/system/metrics", SystemMetricsSchema), refetchInterval: 15_000 });
export function useUserActions() {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: ["users"] });
  return {
    create: useMutation({ mutationFn: (b: { username: string; role: string; initial_password: string }) => request("POST", "/users", UserSchema, { json: b }), onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, ...b }: { id: number; role?: string; is_active?: boolean }) => request("PATCH", `/users/${id}`, UserSchema, { json: b }), onSuccess: done }),
    reset: useMutation({ mutationFn: ({ id, new_password }: { id: number; new_password: string }) => request("POST", `/users/${id}/reset-password`, UserSchema, { json: { new_password } }), onSuccess: done }),
    revoke: useMutation({ mutationFn: (id: number) => request("POST", `/users/${id}/revoke-sessions`, z.looseObject({ sessions_revoked: z.number() })), onSuccess: done }),
  };
}
/** Oublie toutes les données métier (changement d'identité) SANS détruire la requête « session » : un observateur monté la perdrait de vue. */
export function forgetBusinessData(qc: ReturnType<typeof useQueryClient>) {
  qc.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
}
export function useAuthActions() {
  const qc = useQueryClient();
  return {
    login: useMutation({
      mutationFn: (b: { username: string; password: string }) => request("POST", "/auth/login", SessionSchema, { json: b }),
      onSuccess: (session) => { forgetBusinessData(qc); qc.setQueryData(["session"], session); },
    }),
    logout: useMutation({ mutationFn: () => request("POST", "/auth/logout", z.looseObject({ authenticated: z.literal(false) })), onSettled: () => { forgetBusinessData(qc); qc.setQueryData(["session"], null); } }),
    changePassword: useMutation({
      mutationFn: (b: { current_password: string; new_password: string }) => request("POST", "/auth/password", PasswordChangedSchema, { json: b }),
      onSuccess: () => void qc.invalidateQueries({ queryKey: ["session"] }),
    }),
  };
}
export function useDecideInvoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ invoiceId, decision, reason }: { invoiceId: number; decision: "approve" | "reject"; reason: string }) =>
      request("POST", `/invoices/${invoiceId}/${decision}`, DecisionSchema, { json: { decision_reason: reason } }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: keys.export }); void qc.invalidateQueries({ queryKey: ["audit"] }); },
  });
}

