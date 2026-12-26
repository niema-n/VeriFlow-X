# Diagramme de classes métier

Classes tirées de `backend/app/models/` (entités persistées) et des services qui les manipulent. Les noms de champs sont ceux des colonnes ; la liste est volontairement réduite à l'essentiel (le schéma complet est dans `05-modele-de-donnees.md`).

```mermaid
classDiagram
    direction LR

    class Document {
        +id
        +filename
        +document_type
        +supplier
        +status
        +created_at
    }
    class ExtractionResult {
        +extraction_method
        +extracted_text
        +extracted_fields (provenance, vérification)
        +warnings
    }
    class Invoice {
        +invoice_number
        +invoice_date
        +supplier_name
        +customer_name
        +subtotal_ht / vat_amount / total_ttc
        +currency
        +requires_review
        +validation_status  «pending|approved|rejected»
    }
    class InvoiceItem {
        +line_number
        +description
        +quantity / unit_price / line_total
    }
    class InvoiceCorrection {
        +field_name
        +old_value / new_value
        +reason
        +corrected_by
        +corrected_at
    }
    class InvoiceValidationEvent {
        +previous_status «pending»
        +new_status «approved|rejected»
        +decision_reason
        +decided_by
        +decided_at
    }
    class IngestionBatch {
        +idempotency_key
        +request_sha256
        +manifest
    }
    class IngestionJob {
        +status «pending|running|succeeded|failed»
        +attempts
        +lease
    }
    class ConnectorConfig {
        +provider «google_drive|graph_drive|graph_mail»
        +scope
        +sync_interval_minutes
    }
    class ConnectorSyncRun {
        +status «running|succeeded|failed»
        +pages / created / replayed / rejected
        +error_code
    }
    class User {
        +username
        +role «admin|operator|validator|auditor»
        +is_active
        +must_change_password
        +failed_attempts / locked_until
    }
    class AuthSession {
        +token_hash
        +csrf_hash
        +expires_at / last_seen_at
        +revoked_at
    }
    class AuditEvent {
        +actor_username / actor_role
        +action / outcome
        +correlation_id
        +prev_hash / event_hash
    }

    Document "1" --> "0..1" Invoice : produit
    Document "1" --> "0..*" ExtractionResult
    Invoice "1" --> "0..*" InvoiceItem
    Invoice "1" --> "0..*" InvoiceCorrection : historique
    Invoice "1" --> "0..1" InvoiceValidationEvent : décision unique
    IngestionBatch "1" --> "1..*" IngestionJob
    IngestionJob ..> Document : crée
    ConnectorConfig "1" --> "0..*" ConnectorSyncRun
    ConnectorSyncRun ..> IngestionBatch : alimente
    User "1" --> "0..*" AuthSession
    User "1" ..> "0..*" AuditEvent : actor (par nom)

    class OcrEngineService {
        +choose_engine(category)
        «scanned_pdf_page → Tesseract»
        «image → EasyOCR»
    }
    class HybridExtractionService {
        +extract_hybrid_pdf()
        +extract_hybrid_document()
    }
    class FieldVerificationService
    class InvoiceCorrectionService {
        +correct_invoice(db, id, correction, actor)
    }
    class InvoiceValidationService {
        +decide_invoice(db, id, decision, request, actor, four_eyes)
    }
    class CaptureService {
        +analyze_image()
        +analyze_video()
        +rectify_image()
    }
    class OAuthService {
        +SecretStore (jetons chiffrés)
        +PendingAuthorizations (state ↔ session)
        +TokenSupplier
    }
    class ConnectorControlService {
        +begin_run() «verrou de ligne»
        +execute_run()
        +run_due()
    }
    class Rbac {
        +PERMISSIONS
        +RULES
        +classify(method, path)
    }

    HybridExtractionService --> OcrEngineService
    HybridExtractionService --> FieldVerificationService
    InvoiceCorrectionService --> InvoiceCorrection
    InvoiceValidationService --> InvoiceValidationEvent
    ConnectorControlService --> OAuthService
    ConnectorControlService --> ConnectorSyncRun
```
