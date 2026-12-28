import { z } from "zod";
import type { BatchItemsPage, BatchSummary, ConnectorState, ConnectorStats, InvoiceExport, RecentStream, SyncRun } from "@contracts";

/* Schémas de validation à l'exécution des réponses réelles de l'API. Les objets sont « loose » : un champ ajouté plus tard côté API ne casse pas
   l'interface, mais un champ requis absent ou mal typé est refusé. Les assertions de type en bas de fichier lient ces schémas au contrat TypeScript. */

const nullableString = z.string().nullable();

export const DocumentSchema = z.looseObject({
  id: z.number(), filename: z.string(), document_type: z.string(), supplier: z.string(), status: z.string(), created_at: z.string(),
});
export const DocumentsSchema = z.array(DocumentSchema);
export type DocumentRecord = z.infer<typeof DocumentSchema>;

export const HealthSchema = z.looseObject({ status: z.string(), application: z.string(), version: z.string(), document_engine: z.string().optional() });

const ProvenanceSchema = z.looseObject({
  extraction_method: nullableString, extracted_at: nullableString, text_source: z.string(),
  withheld_fields: z.array(z.string()), ocr_engines: z.array(z.string()).nullable(), amounts_consistent: z.boolean().nullable(),
  unvalidated_total: nullableString.optional(),
});
export const ExportedInvoiceSchema = z.looseObject({
  invoice_id: z.number(), document_id: z.number(), filename: nullableString,
  fields: z.looseObject({
    invoice_number: nullableString, invoice_date: nullableString, supplier: nullableString, customer: nullableString,
    subtotal_ht: nullableString, vat_amount: nullableString, total_ttc: nullableString, currency: nullableString,
  }),
  validation: z.looseObject({
    status: z.enum(["pending", "approved", "rejected"]), requires_review: z.boolean(),
    supplier_confirmed: z.boolean().optional(),
    human_corrections: z.array(z.looseObject({ field: z.string(), old: nullableString, new: nullableString, reason: z.string(), by: nullableString, at: z.string() })),
  }),
  provenance: ProvenanceSchema,
  anomalies: z.array(z.string()), open_anomalies: z.array(z.string()).optional(),
  accepted_anomalies: z.array(z.object({ message: z.string(), reason: z.string(), by: nullableString, at: z.string() })).optional(),
  resolved_anomalies: z.array(z.string()).optional(),
});
export const ExportSchema = z.looseObject({ schema_version: z.string(), generated_at: z.string(), count: z.number(), invoices: z.array(ExportedInvoiceSchema) });
export type ExportedInvoiceRecord = z.infer<typeof ExportedInvoiceSchema>;
export const DocumentSearchSchema = z.object({
  total: z.number(), page: z.number(), size: z.number(),
  summary: z.object({ documents: z.number(), to_correct: z.number(), to_approve: z.number(), with_anomaly: z.number() }).nullable(),
  options: z.object({ suppliers: z.array(z.string()), currencies: z.array(z.string()), engines: z.array(z.string()) }).nullable(),
  items: z.array(z.object({
    document: z.looseObject({ id: z.number(), filename: z.string(), supplier: z.string(), document_type: z.enum(["invoice", "purchase_order", "delivery_note"]), status: z.string(), created_at: z.string() }),
    invoice: ExportedInvoiceSchema.nullable(),
    open_anomaly_count: z.number().optional(),
  })),
});
export type DocumentSearch = z.infer<typeof DocumentSearchSchema>;

const FieldVerification = z.looseObject({ status: z.string(), extracted: z.unknown().optional(), reasons: z.array(z.string()), evidence: z.unknown().optional() });
export const FieldsSchema = z.looseObject({
  document_id: z.number(), filename: z.string(), document_type: z.string(), supplier: z.string(),
  extraction: z.looseObject({
    page_count: z.number(), ocr_pages: z.number(), extraction_mode: z.string(), text: z.string(),
    pages: z.array(z.looseObject({ page_number: z.number(), method: z.string(), text: z.string(), ocr_engine: z.string().optional(), ocr_engine_reason: z.string().optional(), ocr_engine_version: z.string().nullable().optional() })),
  }),
  fields: z.looseObject({
    invoice_number: nullableString, invoice_date: nullableString, supplier: nullableString, customer: nullableString,
    subtotal_ht: nullableString, vat_amount: nullableString, total_ttc: nullableString, currency: nullableString,
    amounts_consistent: z.boolean().nullable(), warnings: z.array(z.unknown()), requires_review: z.boolean(),
    verification: z.looseObject({ version: z.string(), text_source: z.string(), withheld: z.array(z.string()), fields: z.record(z.string(), FieldVerification) }),
    explanations: z.record(z.string(), z.array(z.string())).optional(),
    evidence: z.record(z.string(), z.looseObject({ source: z.string(), page: z.number().nullable().optional(), label: z.string().nullable().optional(), raw: z.string().nullable().optional() })).optional(),
  }),
});
export type FieldsResponse = z.infer<typeof FieldsSchema>;

export const SavedFieldsSchema = z.looseObject({
  document_id: z.number(), invoice_id: z.number(), invoice_number: nullableString, invoice_date: nullableString, supplier: nullableString, customer: nullableString,
  subtotal_ht: z.union([z.string(), z.number()]).nullable(), vat_amount: z.union([z.string(), z.number()]).nullable(), total_ttc: z.union([z.string(), z.number()]).nullable(),
  currency: nullableString, requires_review: z.boolean(), validation_status: z.enum(["pending", "approved", "rejected"]), source: z.string(),
});

export const CorrectionResponseSchema = z.looseObject({
  invoice_id: z.number(), changed: z.boolean(), validation_status: z.string(), requires_review: z.boolean(),
  correction: z.looseObject({ id: z.number(), field_name: z.string(), old_value: nullableString, new_value: nullableString, reason: z.string(), corrected_by: nullableString, corrected_at: z.string() }).nullable(),
});

export const LineItemsSchema = z.looseObject({
  document_id: z.number(),
  extraction: z.looseObject({
    status: z.string(), abstention_reason: z.string().nullable().optional(), message: z.string().nullable().optional(), page_count: z.number(), currency: nullableString.optional(),
    columns: z.array(z.string()).optional(),
    lines: z.array(z.looseObject({
      line_number: z.number(), reference: nullableString.optional(), description: nullableString.optional(), quantity: nullableString.optional(), unit_price: nullableString.optional(),
      line_total: nullableString.optional(), issues: z.array(z.unknown()).optional(), checks: z.unknown().optional(),
      source: z.looseObject({ page: z.number().optional(), cells: z.record(z.string(), z.array(z.looseObject({ text: z.string(), bbox: z.array(z.number()).length(4) }))).optional() }).optional(),
    })),
  }),
});
export type LineItemsResponse = z.infer<typeof LineItemsSchema>;

const JobStatus = z.enum(["queued", "running", "retry_scheduled", "failed", "succeeded"]);
export const BatchSchema = z.looseObject({
  id: z.string(), status: JobStatus, total: z.number(), job_count: z.number(), created_at: z.string(), replayed: z.boolean().optional(),
  counts: z.record(JobStatus, z.number()),
  rejected_count: z.number().optional(), duplicate_count: z.number().optional(),
});
export const BatchItemsSchema = z.looseObject({
  batch_id: z.string(), offset: z.number(), limit: z.number(), total: z.number(),
  items: z.array(z.looseObject({
    position: z.number(), name: z.string(), status: JobStatus, attempts: z.number(), job_id: z.number().nullable(), document_id: z.number().nullable(),
    next_attempt_at: nullableString.optional(), error: nullableString.optional(), duplicate_of: z.number().optional(),
  })),
});
export const StreamSchema = z.looseObject({
  connector_status: z.string(),
  items: z.array(z.looseObject({ batch_id: z.string(), received_at: z.string(), name: z.string(), status: JobStatus, document_id: z.number().nullable(), attempts: z.number(), error: nullableString, result: z.record(z.string(), z.unknown()).nullable() })),
});

const optionalText = z.string().nullable().optional();
export const MatchingSchema = z.looseObject({
  version: z.string(), status: z.string(), requires_review: z.boolean(), financial_approval: z.boolean(), notice: z.string(),
  mode: z.string().optional(), kind: z.string().optional(), score: z.number().optional(), currency: optionalText, supplier: optionalText,
  missing_documents: z.array(z.string()).optional(), reasons: z.array(z.string()).optional(),
  documents: z.array(z.looseObject({ role: z.string(), document_id: z.number(), extraction_status: optionalText, document_number: optionalText, order_reference: optionalText, link: optionalText, link_reason: optionalText, supplier: optionalText, is_return: z.boolean().optional() })),
  summary: z.looseObject({
    quantity_consistency: z.string(), price_consistency: z.string(), document_link: z.looseObject({ quality: z.string() }),
    amounts: z.looseObject({ currency: optionalText, lines_amount: optionalText, amount_at_order_price: optionalText, difference: optionalText }).optional(),
  }).nullable(),
  lines: z.array(z.looseObject({
    match_method: z.string().nullable().optional(), status: z.string(), justification: z.array(z.string()), requires_review: z.boolean(),
    score: z.number().optional(), score_factors: z.array(z.looseObject({ label: z.string(), points: z.number() })).optional(),
    checks: z.record(z.string(), z.looseObject({ status: z.string(), expected_at_order_price: optionalText })).optional(),
    invoice_line: z.looseObject({ line_number: z.number(), reference: nullableString.optional(), description: nullableString.optional(), quantity: nullableString.optional(), unit_price: nullableString.optional(), line_total: nullableString.optional() }),
    order_lines: z.array(z.looseObject({ line_number: z.number().optional(), ordered_quantity: nullableString.optional(), unit_price: nullableString.optional() })),
    suggested_order_lines: z.array(z.looseObject({ reference: optionalText, description: optionalText, ordered_quantity: optionalText, unit_price: optionalText })).optional(),
    delivery_lines: z.array(z.looseObject({ document_id: z.number().optional(), delivered_quantity: nullableString.optional() })),
    quantities: z.record(z.string(), z.unknown()).optional(),
    differences: z.record(z.string(), z.unknown()).optional(),
  })),
  anomalies: z.array(z.looseObject({ code: z.string(), kind: z.string(), invoice_line: z.number().nullable().optional(), message: z.string() })),
  impossible_checks: z.array(z.unknown()),
  persisted: z.boolean().optional(), run_id: z.number().optional(),
});
export type MatchingResponse = z.infer<typeof MatchingSchema>;

const ConnectionState = z.enum(["connected", "disconnected", "reauthorization_required", "secrets_dir_not_configured", "oauth_client_not_configured", "oauth_client_invalid", "token_unreadable"]);
export const SyncRunSchema = z.looseObject({
  id: z.number(), status: z.enum(["running", "succeeded", "failed"]), trigger: z.string(), started_at: z.string(), finished_at: nullableString,
  pages: z.number(), created: z.number(), replayed: z.number(), rejected: z.number(), ignored: z.number(), bytes: z.number(), more: z.boolean(), error_code: nullableString,
});
export const ConnectorSchema = z.looseObject({
  id: z.string(), provider: z.enum(["google_drive", "graph_drive", "graph_mail"]), name: z.string(), scope: z.union([
    z.looseObject({ mailbox_id: z.string(), folder_id: z.string() }),
    z.looseObject({ drive_id: z.string(), folder_id: z.string(), allowed_download_hosts: z.array(z.string()).optional() }),
    z.looseObject({ folder_id: z.string(), drive_id: z.string().nullable().optional() }),
  ]), supplier: z.string(), document_type: z.string(),
  connection: ConnectionState, sync_interval_minutes: z.number().nullable(), periodic_sync_active: z.boolean(), created_at: z.string(),
  connected_at: nullableString, disconnected_at: nullableString, last_sync_at: nullableString, last_error: nullableString, last_run: SyncRunSchema.nullable(),
});
export const ConnectorsSchema = z.array(ConnectorSchema);
export const RunsSchema = z.array(SyncRunSchema);
export const StatsSchema = z.looseObject({
  runs: z.number(), failed_runs: z.number(), documents_created: z.number(), documents_replayed: z.number(), documents_rejected: z.number(), bytes_received: z.number(),
  error_codes: z.record(z.string(), z.number()),
});
export const ConnectStartSchema = z.looseObject({ authorization_url: z.string(), state_expires_in: z.number() });
export const DisconnectSchema = z.looseObject({ local_token_deleted: z.boolean(), remote_revoked: z.boolean().nullable(), remote_revocation_supported: z.boolean(), connection: ConnectionState });
export const SyncStartSchema = z.looseObject({ run_id: z.number(), status: z.literal("running"), connector_id: z.string() });
export const DriveBrowseSchema = z.looseObject({
  parent_id: z.string(), next_page_token: z.string().nullable().optional(),
  items: z.array(z.looseObject({ id: z.string(), name: z.string(), mimeType: z.string(), size: z.string().nullable().optional(), modifiedTime: z.string().nullable().optional() })),
});

export const CaptureAnalysisSchema = z.looseObject({
  width: z.number(), height: z.number(), corners: z.array(z.tuple([z.number(), z.number()])).length(4).nullable(), area_ratio: z.number().nullable(),
  sharpness: z.number(), brightness: z.number(), estimated_dpi: z.number().nullable(), warnings: z.array(z.string()),
  automatic_capture: z.looseObject({ would_be_accepted: z.boolean(), reason: z.string() }),
  thresholds: z.looseObject({ min_sharpness: z.number(), min_brightness: z.number(), max_brightness: z.number(), min_automatic_dpi: z.number(), recommended_dpi: z.number() }),
  review_required: z.literal(true), financial_approval: z.literal(false),
});
export type CaptureAnalysis = z.infer<typeof CaptureAnalysisSchema>;
export const CaptureVideoSchema = z.looseObject({
  decoded_frames: z.number(), fps: z.number(), size: z.array(z.number()).length(2).nullable(), rejections: z.record(z.string(), z.number()),
  candidates: z.array(z.looseObject({
    index: z.number(), seconds: z.number(), corners: z.array(z.tuple([z.number(), z.number()])).length(4), sharpness: z.number(), brightness: z.number(),
    estimated_dpi: z.number(), low_resolution: z.boolean(), upscale_factor: z.number(), width: z.number(), height: z.number(), image_jpeg_base64: z.string(),
  })),
});
export type CaptureVideo = z.infer<typeof CaptureVideoSchema>;
export const RectifyInfoSchema = z.looseObject({
  width: z.number(), height: z.number(), estimated_dpi: z.number(), upscale_factor: z.number(), low_resolution: z.boolean(), below_automatic_minimum: z.boolean(),
  corners: z.array(z.tuple([z.number(), z.number()])).length(4), review_required: z.literal(true), financial_approval: z.literal(false),
});
export type RectifyInfo = z.infer<typeof RectifyInfoSchema>;

/* Liaison avec frontend/contracts/veriflow-api.ts : la compilation échoue si un schéma d'exécution n'est plus assignable au contrat. */
type Assignable<A, B> = A extends B ? true : never;
export const contractChecks: [
  Assignable<z.infer<typeof ExportSchema>, InvoiceExport>,
  Assignable<z.infer<typeof BatchSchema>, BatchSummary>,
  Assignable<z.infer<typeof BatchItemsSchema>, BatchItemsPage>,
  Assignable<z.infer<typeof StreamSchema>, Omit<RecentStream, "connector_status"> & { connector_status: string }>,
  Assignable<z.infer<typeof ConnectorSchema>, ConnectorState>,
  Assignable<z.infer<typeof SyncRunSchema>, SyncRun>,
  Assignable<z.infer<typeof StatsSchema>, ConnectorStats>,
] = [true, true, true, true, true, true, true];

export const ProcurementSchema = z.looseObject({
  document_id: z.number(), document_type: z.string(),
  extraction: z.looseObject({
    status: z.string(), message: z.string().nullable().optional(), abstention_reason: z.string().nullable().optional(), document_number: z.string().nullable().optional(),
    currency: z.string().nullable().optional(), page_count: z.number().optional(),
    lines: z.array(z.looseObject({ line_number: z.number(), reference: z.string().nullable().optional(), description: z.string().nullable().optional(), ordered_quantity: z.string().nullable().optional(), delivered_quantity: z.string().nullable().optional(), unit_price: z.string().nullable().optional(), line_total: z.string().nullable().optional() })),
  }),
});
export type ProcurementResponse = z.infer<typeof ProcurementSchema>;

/* ---- P5 : session, comptes, audit, état du système --------------------------------------------------------------------------------- */
export const SessionSchema = z.looseObject({
  authenticated: z.literal(true), auth_enabled: z.boolean(), username: z.string(), role: z.enum(["admin", "operator", "validator", "auditor"]),
  permissions: z.array(z.string()), must_change_password: z.boolean(), idle_timeout_minutes: z.number(), session_expires_at: z.string().nullable(),
});
export type Session = z.infer<typeof SessionSchema>;
export const UserSchema = z.looseObject({
  id: z.number(), username: z.string(), role: z.enum(["admin", "operator", "validator", "auditor"]), is_active: z.boolean(),
  must_change_password: z.boolean(), locked: z.boolean(), last_login_at: z.string().nullable(), created_at: z.string(),
});
export const UsersSchema = z.array(UserSchema);
export type UserRecord = z.infer<typeof UserSchema>;
export const AuditEventSchema = z.looseObject({
  id: z.number(), occurred_at: z.string(), correlation_id: z.string().nullable(), actor: z.string().nullable(), role: z.string().nullable(), action: z.string(),
  resource_type: z.string().nullable(), resource_id: z.string().nullable(), outcome: z.string(), detail: z.string().nullable(), client_ip: z.string().nullable(),
});
export const AuditPageSchema = z.looseObject({ items: z.array(AuditEventSchema), next_before_id: z.number().nullable() });
export type AuditEvent = z.infer<typeof AuditEventSchema>;
export const AuditVerificationSchema = z.looseObject({ valid: z.boolean(), checked: z.number(), first_invalid_id: z.number().nullable() });
const ServiceSchema = z.looseObject({ status: z.string(), last_seen_age_seconds: z.number().nullable().optional(), enabled: z.boolean().optional() });
export const SystemStatusSchema = z.union([
  z.looseObject({
    checked_at: z.string(), api: z.looseObject({ status: z.string(), version: z.string(), env: z.string(), uptime_seconds: z.number() }),
    auth: z.looseObject({ enabled: z.boolean() }), database: z.looseObject({ status: z.string(), latency_ms: z.number().optional() }),
    migrations: z.looseObject({ status: z.string(), current: z.string().nullable(), head: z.string().nullable() }),
    worker: ServiceSchema, scheduler: ServiceSchema.extend({ enabled: z.boolean() }), queue: z.looseObject({ jobs_by_status: z.record(z.string(), z.number()) }),
  }).transform((d) => ({ ...d, kind: "full" as const })),
  z.looseObject({ api: z.looseObject({ status: z.string() }), database: z.looseObject({ status: z.literal("down") }) }).transform((d) => ({ ...d, kind: "down" as const })),
]);
export const SystemMetricsSchema = z.looseObject({
  scope: z.string(), uptime_seconds: z.number(), totals: z.record(z.string(), z.number()),
  routes: z.record(z.string(), z.looseObject({ requests: z.record(z.string(), z.number()), samples: z.number().optional(), p50_ms: z.number().nullable().optional(), p95_ms: z.number().nullable().optional() })),
});
export const DecisionSchema = z.looseObject({
  invoice_id: z.number(), event_id: z.number(), validation_status: z.enum(["approved", "rejected"]), decision_reason: z.string(), decided_by: z.string().nullable(), decided_at: z.string(), requires_review: z.boolean(),
});
export const PasswordChangedSchema = z.looseObject({ changed: z.literal(true), other_sessions_revoked: z.number() });

const Area = z.array(z.number()).length(4).nullable();
const ProvenanceFieldSchema = z.looseObject({
  name: z.string(), state: z.string(), state_label: z.string(), value: z.string().nullable(), extracted_value: z.unknown().optional(), reasons: z.array(z.string()),
  read_value: z.string().nullable().optional(),
  proof: z.looseObject({ kind: z.enum(["printed", "located"]), page: z.number(), areas: z.array(z.array(z.number())), label: z.string().nullable(), raw: z.string().nullable(), line: z.string().optional(), confidence: z.number().nullable().optional(), occurrences: z.number().optional() }).nullable().optional(),
  evidence: z.looseObject({ page: z.number().nullable().optional(), label: z.string().nullable().optional(), raw: z.string().nullable().optional(), source: z.string().optional(), engine: z.string().optional(), confidence: z.number().nullable().optional(), value_area: Area.optional(), label_area: Area.optional() }).nullable(),
  correction: z.looseObject({ old: z.string().nullable(), by: z.string().nullable().optional(), reason: z.string().nullable().optional(), at: z.string() }).nullable(),
});
export const TextProvenanceSchema = z.looseObject({
  document_id: z.number(), state: z.enum(["ready", "empty", "processing", "failed", "not_run"]), message: z.string().nullable(),
  history: z.array(z.looseObject({ id: z.number(), kind: z.string(), created_at: z.string(), method: z.string(), status: z.string().nullable(), duration_ms: z.number().nullable() })),
  fields: z.array(ProvenanceFieldSchema),
  checks: z.object({ subtotal_ht: z.string(), vat_amount: z.string(), total_ttc: z.string(), expected_total_ttc: z.string(), gap: z.string(), consistent: z.boolean(), currency: z.string().nullable() }).nullable().optional(),
  vat: z.object({
    rates: z.array(z.object({ rate: z.string(), base: z.string().nullable(), base_source: z.string(), vat: z.string().nullable(), expected_vat: z.string().nullable(), gap: z.string().nullable(), status: z.enum(["ok", "mismatch", "incomplete"]) })),
    exempt_base: z.string().nullable(), discount: z.string().nullable(), fees: z.string().nullable(), computed_vat_total: z.string().nullable(),
    checks: z.array(z.object({ label: z.string(), printed: z.string(), computed: z.string(), gap: z.string(), ok: z.boolean() })),
    status: z.enum(["ok", "mismatch", "partial"]),
  }).nullable().optional(),
  other_taxes: z.looseObject({ value: z.string(), label: z.string().nullable().optional(), raw: z.string().nullable().optional(), page: z.number().nullable().optional(), explains_gap: z.boolean() }).nullable().optional(),
  references: z.array(z.looseObject({ kind: z.string(), value: z.string(), page: z.number(), confidence: z.number().nullable().optional() })).optional(),
  run: z.looseObject({
    attempts: z.array(z.looseObject({ engine: z.string(), reason: z.string(), languages: z.string().nullable().optional(), mean_score: z.number().nullable().optional(), characters: z.number().optional() })).optional(),
    id: z.number(), kind: z.string(), created_at: z.string(), method: z.string(), metadata_available: z.boolean(),
    run_id: z.string().nullable(), document_sha256: z.string().nullable(), processed_at: z.string().nullable(), status: z.string().nullable(), error: z.string().nullable(),
    pipeline_version: z.string().nullable(), duration_ms: z.number().nullable(), wait_ms: z.number().nullable(), from_cache: z.boolean().nullable(), requested_engine: z.string().nullable(),
    timings: z.record(z.string(), z.number()), raw_text: z.string().nullable(), normalized_text: z.string().nullable(),
    computed: z.looseObject({ calculated: z.string(), differs: z.boolean().optional() }).nullable(),
    pages: z.array(z.looseObject({
      number: z.number(), method: z.string().nullable(), engine: z.string().nullable().optional(), engine_version: z.string().nullable().optional(), engine_reason: z.string().nullable().optional(),
      mean_score: z.number().nullable().optional(), preprocessing: z.record(z.string(), z.unknown()).optional(), timings: z.record(z.string(), z.number()).optional(),
      lines: z.array(z.array(z.looseObject({ text: z.string(), score: z.number().nullable(), area: Area }))),
    })),
  }).nullable(),
});
export type TextProvenance = z.infer<typeof TextProvenanceSchema>;
export type ProvenanceField = TextProvenance["fields"][number];
export const ReextractSchema = z.looseObject({ run_id: z.number(), status: z.string(), duration_ms: z.number().nullable() });

export const InspectionSchema = z.object({ files: z.array(z.looseObject({ name: z.string(), error: z.string().nullable(), duplicate_of: z.array(z.number()), suggested_type: z.string().nullable().optional(), suggested_supplier: z.string().nullable().optional() })) });
export type Inspection = z.infer<typeof InspectionSchema>["files"][number];
export const RecentBatchesSchema = z.object({ batches: z.array(z.object({ id: z.string(), created_at: z.string(), total: z.number(), label: z.string() })) });

const Durations = z.object({ count: z.number(), mean_ms: z.number().nullable(), median_ms: z.number().nullable(), p95_ms: z.number().nullable() });
const EngineStats = z.object({ documents: z.number(), median_ms: z.number().nullable(), mean_score: z.number().nullable() });
export const ProcessingSchema = z.looseObject({
  generated_at: z.string(), documents_in_scope: z.number(),
  jobs: z.object({ pending: z.number(), running: z.number(), succeeded: z.number(), failed: z.number() }).nullable(),
  rejected_at_intake: z.number().nullable(), success_rate: z.number().nullable(), finished: z.number(),
  batches: z.array(z.object({ id: z.string(), created_at: z.string(), total: z.number(), label: z.string(), succeeded: z.number(), failed: z.number(), in_progress: z.number() })),
  durations: Durations,
  engines: z.array(EngineStats.extend({ engine: z.string(), comparable: EngineStats })), comparable_documents: z.number(),
  completeness: z.object({ invoices: z.number(), complete: z.number(), partial: z.number(), empty: z.number(), mean_ratio: z.number().nullable() }),
  confidence: z.object({ pages: z.number(), mean_score: z.number().nullable() }),
  lines_validated: z.number(),
  events: z.array(z.object({ at: z.string(), kind: z.string(), document_id: z.number(), detail: z.string().nullable() })),
});
export type Processing = z.infer<typeof ProcessingSchema>;

const Tally = z.array(z.object({ name: z.string(), value: z.number() }));
const Cents = z.record(z.string(), z.number());
export const SummarySchema = z.looseObject({
  generated_at: z.string(), options: z.object({ suppliers: z.array(z.string()), currencies: z.array(z.string()) }),
  documents: z.number(), by_type: Tally, invoices: z.number(), approved: z.number(), rejected: z.number(), pending: z.number(), needs_correction: z.number(), awaiting_approval: z.number(),
  anomalies: z.object({ total: z.number(), high: z.number(), duplicates: z.number(), financial: z.number(), by_kind: Tally, by_severity: Tally, top_suppliers: Tally }),
  amounts: z.object({ billed: Cents, approved: Cents, pending: Cents }), without_amount: z.number(), text_sources: Tally, ocr_engines: Tally,
  timeline: z.object({ monthly: z.boolean(), points: z.array(z.object({ bucket: z.string(), documents: z.number(), amounts: Cents })) }),
  matching: z.object({ invoices: z.number(), by_status: Tally, lines: z.object({ total: z.number(), matched: z.number(), discrepancy: z.number(), to_review: z.number() }) }),
  previous: z.object({ date_from: z.string(), date_to: z.string(), documents: z.number(), invoices: z.number(), anomalies: z.number(), billed: Cents, approved_amount: Cents, pending_amount: Cents }).nullable(),
});
export type Summary = z.infer<typeof SummarySchema>;

export const MatchingSuggestionSchema = z.looseObject({
  status: z.string(), reason: z.string(), purchase_order_document_ids: z.array(z.number()), delivery_note_document_ids: z.array(z.number()),
  candidates: z.array(z.looseObject({ document_id: z.number(), document_number: z.string().nullable().optional(), common_references: z.number().optional() })),
});
export type MatchingSuggestion = z.infer<typeof MatchingSuggestionSchema>;
export const MatchingBatchSchema = z.object({
  items: z.array(z.looseObject({ invoice_document_id: z.number(), outcome: z.string(), reason: z.string(), run_id: z.number().nullable(), status: z.string().nullable(), score: z.number().nullable() })),
  counts: z.object({ recorded: z.number(), unchanged: z.number(), skipped: z.number(), error: z.number() }),
});
const MatchingRunSummary = z.looseObject({
  run_id: z.number(), invoice_document_id: z.number(), purchase_order_document_ids: z.array(z.number()), delivery_note_document_ids: z.array(z.number()),
  status: z.string(), mode: z.string().nullable(), score: z.number().nullable(), supplier: z.string().nullable(), invoice_number: z.string().nullable(),
  lines_total: z.number(), lines_matched: z.number(), lines_discrepancy: z.number(), origin: z.string().nullable(), actor: z.string().nullable(), created_at: z.string().nullable(),
  decision: z.string().nullable(), decision_reason: z.string().nullable(), decided_by: z.string().nullable(), decided_at: z.string().nullable(), version: z.number(), latest: z.boolean(),
});
export type MatchingRunSummary = z.infer<typeof MatchingRunSummary>;
export const MatchingRunsSchema = z.object({ items: z.array(MatchingRunSummary), total: z.number(), page: z.number(), size: z.number() });
export const MatchingRunDetailSchema = MatchingRunSummary.extend({
  result: MatchingSchema.nullable(), history: z.array(MatchingRunSummary),
  events: z.array(z.looseObject({ action: z.string(), actor: z.string().nullable(), reason: z.string().nullable(), at: z.string(), derogation: z.boolean() })),
});
export const MatchingDecisionSchema = MatchingRunSummary;
export const MatchingAnomaliesSchema = z.object({
  items: z.array(z.looseObject({ run_id: z.number(), document_id: z.number(), code: z.string(), kind: z.string(), message: z.string(), invoice_line: z.number().nullable(), supplier: z.string().nullable() })),
});

const AnomalyRecord = z.object({
  id: z.number(), origin: z.string(), category: z.string(), rule: z.string(), qualification: z.string(), severity: z.string(),
  title: z.string(), message: z.string(), document_id: z.number().nullable(), related_document_ids: z.array(z.number()), run_id: z.number().nullable(),
  supplier: z.string().nullable(),
  details: z.looseObject({ field: z.string().optional(), expected: z.string().optional(), observed: z.string().optional(), difference: z.string().optional(), evidence: z.string().optional(), sources: z.array(z.string()).optional() }),
  decision: z.object({ action: z.string(), actor: z.string().nullable(), reason: z.string().nullable(), at: z.string() }).nullable().optional(),
  status: z.string(), resolution: z.string().nullable(), assignee: z.string().nullable(), created_at: z.string(), updated_at: z.string(), closed_at: z.string().nullable(), version: z.number(),
});
export type AnomalyItem = z.infer<typeof AnomalyRecord>;
const Counts = z.record(z.string(), z.number());
export const AnomalyListSchema = z.object({
  items: z.array(AnomalyRecord), total: z.number(), page: z.number(), size: z.number(),
  stats: z.object({ open: z.number(), in_progress: z.number(), critical: z.number(), resolved: z.number(), rejected: z.number(), to_review: z.number(), duplicate_groups: z.number(), by_severity: Counts, by_category: Counts, by_origin: Counts }),
});
export const AnomalyDetailSchema = AnomalyRecord.extend({
  events: z.array(z.object({ action: z.string(), actor: z.string().nullable(), reason: z.string().nullable(), detail: z.record(z.string(), z.unknown()).nullable(), at: z.string() })),
});
export const AnomalyActionSchema = AnomalyRecord;
export const AssigneesSchema = z.object({ items: z.array(z.string()) });
export const AnomalyBulkSchema = z.object({ done: z.number(), refused: z.number(), results: z.array(z.object({ id: z.number(), ok: z.boolean(), message: z.string().nullable() })) });
