# Modèle de données PostgreSQL

Généré par `scripts/p6_gen_er.py` depuis les 15 tables déclarées par les modèles SQLAlchemy (migrations Alembic jusqu'à `c6e8f3a1d2b7`). Tables : `audit_events`, `auth_sessions`, `connector_configs`, `connector_sync_runs`, `documents`, `extraction_results`, `ingestion_batches`, `ingestion_jobs`, `ingestion_sources`, `invoice_corrections`, `invoice_items`, `invoice_validation_events`, `invoices`, `service_heartbeats`, `users`.

```mermaid
erDiagram
    audit_events {
        BIGINT id PK
        DATETIME occurred_at
        VARCHAR correlation_id
        BIGINT actor_user_id
        VARCHAR actor_username
        VARCHAR actor_role
        VARCHAR action
        VARCHAR resource_type
        VARCHAR resource_id
        VARCHAR outcome
        TEXT detail
        VARCHAR client_ip
        VARCHAR prev_hash
        VARCHAR event_hash UK
    }
    auth_sessions {
        BIGINT id PK
        BIGINT user_id FK
        VARCHAR token_hash UK
        VARCHAR csrf_hash
        DATETIME created_at
        DATETIME last_seen_at
        DATETIME expires_at
        DATETIME revoked_at
        VARCHAR revoked_reason
        VARCHAR client_ip
    }
    connector_configs {
        VARCHAR id PK
        VARCHAR provider
        VARCHAR name
        JSON scope
        VARCHAR supplier
        VARCHAR document_type
        DATETIME created_at
        DATETIME connected_at
        DATETIME disconnected_at
        DATETIME last_sync_at
        VARCHAR last_error
        INTEGER sync_interval_minutes
    }
    connector_sync_runs {
        BIGINT id PK
        VARCHAR connector_id FK
        VARCHAR status
        DATETIME started_at
        DATETIME finished_at
        INTEGER pages
        INTEGER created
        INTEGER replayed
        INTEGER rejected
        INTEGER ignored
        BIGINT bytes_received
        BOOLEAN more
        VARCHAR error_code
        VARCHAR trigger
    }
    documents {
        INTEGER id PK
        VARCHAR filename
        VARCHAR document_type
        VARCHAR supplier
        VARCHAR status
        DATETIME created_at
    }
    extraction_results {
        BIGINT id PK
        INTEGER document_id FK
        VARCHAR extraction_method
        TEXT extracted_text
        JSON extracted_fields
        JSON warnings
        DATETIME created_at
    }
    ingestion_batches {
        CHAR id PK
        VARCHAR idempotency_key
        VARCHAR request_sha256
        DATETIME created_at
        JSON manifest
    }
    ingestion_jobs {
        BIGINT id PK
        VARCHAR idempotency_key
        VARCHAR source
        VARCHAR document_type
        INTEGER document_id FK
        VARCHAR object_ref
        VARCHAR content_sha256
        CHAR batch_id FK
        INTEGER batch_position
        VARCHAR status
        INTEGER attempts
        INTEGER max_attempts
        DATETIME created_at
        DATETIME updated_at
        DATETIME next_attempt_at
        VARCHAR worker_id
        CHAR lease_token
        DATETIME lease_expires_at
        JSON result
        VARCHAR error
    }
    ingestion_sources {
        VARCHAR key PK
        VARCHAR provider
        TEXT cursor
        BIGINT generation
        DATETIME last_success_at
        VARCHAR last_error
    }
    invoice_corrections {
        BIGINT id PK
        BIGINT invoice_id FK
        VARCHAR field_name
        TEXT old_value
        TEXT new_value
        TEXT reason
        VARCHAR corrected_by
        DATETIME corrected_at
    }
    invoice_items {
        BIGINT id PK
        BIGINT invoice_id FK
        INTEGER line_number
        VARCHAR description
        NUMERIC quantity
        NUMERIC unit_price
        NUMERIC line_total
        VARCHAR reference
        VARCHAR unit
        NUMERIC discount_percent
        NUMERIC vat_rate
        NUMERIC vat_amount
        VARCHAR confidence
        JSON source
        VARCHAR extraction_version
    }
    invoice_validation_events {
        BIGINT id PK
        BIGINT invoice_id FK
        VARCHAR previous_status
        VARCHAR new_status
        TEXT decision_reason
        VARCHAR decided_by
        DATETIME decided_at
    }
    invoices {
        BIGINT id PK
        INTEGER document_id FK,UK
        VARCHAR invoice_number
        DATE invoice_date
        VARCHAR supplier_name
        VARCHAR customer_name
        NUMERIC subtotal_ht
        NUMERIC vat_amount
        NUMERIC total_ttc
        VARCHAR currency
        BOOLEAN requires_review
        VARCHAR validation_status
    }
    service_heartbeats {
        VARCHAR service PK
        VARCHAR instance_id PK
        DATETIME last_seen_at
    }
    users {
        BIGINT id PK
        VARCHAR username UK
        VARCHAR password_hash
        VARCHAR role
        BOOLEAN is_active
        BOOLEAN must_change_password
        INTEGER failed_attempts
        DATETIME locked_until
        DATETIME created_at
        DATETIME password_changed_at
        DATETIME last_login_at
    }
    connector_configs ||--o{ connector_sync_runs : "connector_id"
    documents ||--o{ extraction_results : "document_id"
    documents ||--o{ ingestion_jobs : "document_id"
    documents ||--o{ invoices : "document_id"
    ingestion_batches ||--o{ ingestion_jobs : "batch_id"
    invoices ||--o{ invoice_corrections : "invoice_id"
    invoices ||--o{ invoice_items : "invoice_id"
    invoices ||--o{ invoice_validation_events : "invoice_id"
    users ||--o{ auth_sessions : "user_id"
```

Particularités non visibles sur le schéma : `audit_events` est en ajout seul (déclencheurs PostgreSQL contre `UPDATE`, `DELETE` et `TRUNCATE`) et chaîné par hachage ; `connector_sync_runs` porte un index unique partiel (une seule exécution `running` par connecteur) ; les jetons OAuth ne sont **pas** en base (fichiers chiffrés hors base).
