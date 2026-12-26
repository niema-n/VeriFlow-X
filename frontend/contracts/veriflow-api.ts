/** Existing VeriFlow X V2 routes. No React runtime is required to use these types. */
export type JobStatus = "queued" | "running" | "retry_scheduled" | "failed" | "succeeded";

export interface BatchSummary {
  id: string;
  status: JobStatus;
  total: number;
  job_count: number;
  counts: Record<JobStatus, number>;
  created_at: string;
  replayed?: boolean;
}

export interface BatchItem {
  position: number;
  name: string;
  status: JobStatus;
  attempts: number;
  job_id: number | null;
  document_id: number | null;
  next_attempt_at?: string | null;
  error?: string | null;
  result?: Record<string, unknown> | null;
  duplicate_of?: number;
}

export interface BatchItemsPage {
  batch_id: string;
  offset: number;
  limit: number;
  total: number;
  items: BatchItem[];
}

export interface StreamReceipt {
  batch_id: string;
  received_at: string;
  name: string;
  status: JobStatus;
  document_id: number | null;
  attempts: number;
  error: string | null;
  result: Record<string, unknown> | null;
}

export interface RecentStream {
  /** Statut agrégé historique. L'état réel de chaque connecteur vient de GET /connectors (ConnectorState). */
  connector_status: "unknown";
  items: StreamReceipt[];
}

export interface DocumentExtraction {
  document_id: number;
  filename: string;
  document_type: string;
  supplier: string;
  extraction: Record<string, unknown>;
  fields?: Record<string, unknown>;
}

export interface SavedInvoiceFields {
  document_id: number;
  invoice_id: number;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier: string | null;
  customer: string | null;
  subtotal_ht: number | null;
  vat_amount: number | null;
  total_ttc: number | null;
  currency: string | null;
  requires_review: boolean;
  validation_status: "pending" | "approved" | "rejected";
  source: string;
}

/** A human-only decision; never call this endpoint automatically after OCR. */
export interface HumanDecisionRequest {
  decision_reason: string;
}

export interface HumanDecisionResponse {
  invoice_id: number;
  event_id: number;
  previous_status: "pending";
  validation_status: "approved" | "rejected";
  decision_reason: string;
  decided_by: string | null;
  decided_at: string;
  requires_review: boolean;
}

/* ------------------------------------------------------------------ P3 : exports (local uniquement, lecture seule) */

export type TextSource = "native_text" | "ocr" | "mixed" | "unknown";
export type OcrEngine = "easyocr" | "tesseract";

export interface ExportProvenance {
  extraction_method: string | null;
  extracted_at: string | null;
  text_source: TextSource | string;
  /** Champs retenus par les gardes P1.5 : la valeur n'a pas été inventée, la revue humaine est requise. */
  withheld_fields: string[];
  /** Moteurs OCR réellement utilisés ; null si la provenance par page n'est pas enregistrée (anciennes extractions). */
  ocr_engines: string[] | null;
  amounts_consistent: boolean | null;
}

export interface ExportedInvoice {
  invoice_id: number;
  document_id: number;
  filename: string | null;
  fields: {
    invoice_number: string | null;
    invoice_date: string | null;
    supplier: string | null;
    customer: string | null;
    /** Montants en chaîne décimale (jamais en flottant). */
    subtotal_ht: string | null;
    vat_amount: string | null;
    total_ttc: string | null;
    currency: string | null;
  };
  validation: {
    status: "pending" | "approved" | "rejected";
    requires_review: boolean;
    human_corrections: { field: string; old: string | null; new: string | null; reason: string; by: string | null; at: string }[];
  };
  provenance: ExportProvenance;
  anomalies: string[];
}

export interface InvoiceExport {
  schema_version: string; // "veriflow-export-1"
  generated_at: string;
  count: number;
  invoices: ExportedInvoice[];
}

/* ------------------------------------------------------------------ P3 : provenance OCR d'une page (extrait de result/provenance.pages) */

export interface OcrPageTrace {
  page_number: number;
  method: "native_text" | "ocr" | "tesseract" | "easyocr";
  /** Présente seulement si un moteur autre qu'EasyOCR a été utilisé ou s'il y a eu repli. */
  ocr_engine?: OcrEngine;
  engine_reason?: string;
  fallback?: boolean;
}

/* ------------------------------------------------------------------ P3 : métadonnées de capture webcam / MP4 (JSON à côté du PNG) */

export interface CaptureMetadata {
  id: string;
  source: "webcam" | "mp4" | "manual";
  frame_index: number;
  seconds: number;
  image: string;
  image_sha256: string;
  sharpness: number;
  brightness: number;
  /** Résolution équivalente en DPI (page A4 supposée) ; indicateur, aucune décision automatique. */
  estimated_dpi: number;
  low_resolution: boolean;
  manual: boolean;
  perspective_corrected: boolean;
  corners: [number, number][] | null;
  /** Toujours vrai : une capture n'est jamais acceptée sans revue humaine. */
  review_required: true;
  /** Toujours faux : aucune approbation financière automatique. */
  financial_approval: false;
  /** Facteur d'agrandissement appliqué avant OCR (absent si aucun). */
  upscale_factor?: number;
}

export interface NegotiatedResolution {
  requested: [number, number] | null;
  actual: [number, number];
  source: "webcam" | "file";
  matched: boolean;
  warning: string | null;
}

export type CaptureRejection = "quality" | "duplicate" | "no_document" | "resolution";

/* ------------------------------------------------------------------ P3 : connecteurs Google Drive / OneDrive / Outlook (local uniquement) */

export type ConnectorProvider = "google_drive" | "graph_drive" | "graph_mail";

/** État réel : jamais « connected » sans jeton présent et non révoqué. */
export type ConnectionState =
  | "connected"
  | "disconnected"
  | "reauthorization_required"
  | "secrets_dir_not_configured"
  | "oauth_client_not_configured"
  | "oauth_client_invalid"
  | "token_unreadable";

export type ConnectorScope =
  | { folder_id: string; drive_id?: string | null }                              // google_drive
  | { drive_id: string; folder_id: string; allowed_download_hosts?: string[] }   // graph_drive
  | { mailbox_id: string; folder_id: string };                                   // graph_mail

export interface ConnectorCreateRequest {
  provider: ConnectorProvider;
  name: string;
  scope: ConnectorScope;
  supplier: string;
  document_type: string;
}

export interface SyncRun {
  id: number;
  status: "running" | "succeeded" | "failed";
  trigger: string;
  started_at: string;
  finished_at: string | null;
  pages: number;
  created: number;
  replayed: number;
  rejected: number;
  ignored: number;
  bytes: number;
  /** Vrai si la page maximale a été atteinte avant la fin du flux : relancer la synchronisation. */
  more: boolean;
  /** Code court et stable (provider_permission, oauth_reauthorization_required, ...). Aucun détail fournisseur. */
  error_code: string | null;
}

export interface ConnectorState {
  id: string;
  provider: ConnectorProvider;
  name: string;
  scope: ConnectorScope;
  supplier: string;
  document_type: string;
  connection: ConnectionState;
  /** null = synchronisation périodique désactivée (défaut). */
  sync_interval_minutes: number | null;
  /** vrai seulement si un intervalle est posé ET si le planificateur global (CONNECTOR_SCHEDULER_ENABLED) est actif. */
  periodic_sync_active: boolean;
  created_at: string;
  connected_at: string | null;
  disconnected_at: string | null;
  last_sync_at: string | null;
  last_error: string | null;
  last_run: SyncRun | null;
}

/** Corps de PUT /connectors/{id}/schedule : 15 à 1440 minutes, ou null pour désactiver. */
export interface ScheduleRequest {
  interval_minutes: number | null;
}

export interface ConnectorStats {
  runs: number;
  failed_runs: number;
  documents_created: number;
  documents_replayed: number;
  documents_rejected: number;
  bytes_received: number;
  error_codes: Record<string, number>;
}

/** Aucune réponse de ces routes ne contient de jeton, de secret client ni de curseur. */
export interface ConnectStartResponse {
  authorization_url: string;
  state_expires_in: number;
}

export interface DisconnectResponse {
  local_token_deleted: boolean;
  /** null si le fournisseur n'offre pas de point de révocation (Microsoft v2) : retirer le consentement côté compte. */
  remote_revoked: boolean | null;
  remote_revocation_supported: boolean;
  connection: ConnectionState;
}

export interface SyncStartResponse {
  run_id: number;
  status: "running";
  connector_id: string;
}

export const API_PREFIX = "/api/v1";
export const routes = {
  submitBatch: `${API_PREFIX}/batches`,
  batch: (id: string) => `${API_PREFIX}/batches/${encodeURIComponent(id)}`,
  batchItems: (id: string) => `${API_PREFIX}/batches/${encodeURIComponent(id)}/items`,
  recentStream: `${API_PREFIX}/stream/recent`,
  documentFields: (id: number) => `${API_PREFIX}/documents/${id}/fields`,
  savedFields: (id: number) => `${API_PREFIX}/documents/${id}/saved-fields`,
  approve: (id: number) => `${API_PREFIX}/invoices/${id}/approve`,
  reject: (id: number) => `${API_PREFIX}/invoices/${id}/reject`,
  exportJson: `${API_PREFIX}/exports/invoices.json`,
  exportCsv: `${API_PREFIX}/exports/invoices.csv`,
  connectors: `${API_PREFIX}/connectors`,
  connector: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}`,
  connectorConnect: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/connect`,
  connectorDisconnect: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/disconnect`,
  connectorSync: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/sync`,
  connectorRuns: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/runs`,
  connectorStats: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/stats`,
  connectorSchedule: (id: string) => `${API_PREFIX}/connectors/${encodeURIComponent(id)}/schedule`,
} as const;

/* ---- P5 : authentification, rôles, audit, état du système ---------------------------------------------------------------------------- */

export type Role = "admin" | "operator" | "validator" | "auditor";
export type Permission =
  | "invoices:read" | "invoices:correct" | "invoices:decide" | "documents:read" | "documents:write" | "documents:ocr" | "exports:read"
  | "matching:use" | "captures:use" | "connectors:read" | "connectors:sync" | "connectors:manage" | "users:manage" | "audit:read" | "system:read";

/** GET /auth/me et POST /auth/login. Aucun jeton : la session vit dans un cookie HttpOnly (vfx_session) ; le jeton CSRF est lu dans le cookie vfx_csrf. */
export interface SessionView {
  authenticated: true;
  auth_enabled: boolean;
  username: string;
  role: Role;
  permissions: Permission[];
  must_change_password: boolean;
  idle_timeout_minutes: number;
  session_expires_at: string | null;
}

export interface UserAccount {
  id: number;
  username: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
  locked: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuditEventRecord {
  id: number;
  occurred_at: string;
  correlation_id: string | null;
  actor: string | null;
  role: Role | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: "success" | "failure" | "denied" | "authorized" | "conflict" | "blocked";
  detail: string | null;
  client_ip: string | null;
}
export interface AuditPage { items: AuditEventRecord[]; next_before_id: number | null }
export interface AuditVerification { valid: boolean; checked: number; first_invalid_id: number | null }

export interface ServiceStatus { status: "ok" | "stale" | "never_seen" | "disabled"; last_seen_age_seconds?: number | null; enabled?: boolean }
export interface SystemStatus {
  checked_at: string;
  api: { status: "ok"; version: string; env: string; uptime_seconds: number };
  auth: { enabled: boolean };
  database: { status: "ok" | "down"; latency_ms?: number };
  migrations: { status: "ok" | "behind" | "unknown"; current: string | null; head: string | null };
  worker: ServiceStatus;
  scheduler: ServiceStatus & { enabled: boolean };
  queue: { jobs_by_status: Record<string, number> };
}
export interface RouteMetrics { requests: Record<string, number>; samples?: number; p50_ms?: number | null; p95_ms?: number | null }
export interface SystemMetrics { scope: string; uptime_seconds: number; totals: Record<string, number>; routes: Record<string, RouteMetrics> }

export const AUTH_ENDPOINTS = {
  login: `${API_PREFIX}/auth/login`, logout: `${API_PREFIX}/auth/logout`, me: `${API_PREFIX}/auth/me`, password: `${API_PREFIX}/auth/password`,
  users: `${API_PREFIX}/users`, user: (id: number) => `${API_PREFIX}/users/${id}`,
  resetPassword: (id: number) => `${API_PREFIX}/users/${id}/reset-password`, revokeSessions: (id: number) => `${API_PREFIX}/users/${id}/revoke-sessions`,
  auditEvents: `${API_PREFIX}/audit/events`, auditVerify: `${API_PREFIX}/audit/verify`, status: `${API_PREFIX}/system/status`, metrics: `${API_PREFIX}/system/metrics`,
  invoices: `${API_PREFIX}/invoices`, approve: (id: number) => `${API_PREFIX}/invoices/${id}/approve`, reject: (id: number) => `${API_PREFIX}/invoices/${id}/reject`,
} as const;
