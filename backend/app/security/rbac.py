"""Matrice de rôles et classification de TOUTES les routes (fermée par défaut : une route non classée est refusée)."""

import re

PERMISSIONS = {
    "admin": {"invoices:read", "connectors:read", "connectors:sync", "connectors:manage", "users:manage", "audit:read", "system:read",
              "documents:read", "exports:read"},
    "operator": {"invoices:read", "documents:read", "documents:write", "documents:ocr", "invoices:correct", "matching:use", "captures:use", "anomalies:manage",
                 "connectors:read", "connectors:sync"},
    "validator": {"invoices:read", "documents:read", "invoices:correct", "invoices:decide", "anomalies:accept", "lines:validate", "exports:read", "matching:use", "matching:decide", "anomalies:manage", "connectors:read"},
    "auditor": {"invoices:read", "documents:read", "exports:read", "connectors:read", "audit:read", "system:read"},
}
ROLES = tuple(PERMISSIONS)
PUBLIC, SESSION, SESSION_OPTIONAL = "public", "session", "session_optional"

# (méthode, gabarit relatif au préfixe d'API) -> permission | PUBLIC | SESSION | SESSION_OPTIONAL
RULES = {
    ("GET", "/health"): PUBLIC, ("GET", "/health/ready"): PUBLIC,
    ("POST", "/auth/login"): PUBLIC,
    ("POST", "/auth/logout"): SESSION, ("GET", "/auth/me"): SESSION, ("POST", "/auth/password"): SESSION,
    ("GET", "/connectors/oauth/callback"): SESSION_OPTIONAL,  # le navigateur revient du fournisseur : liaison à la session vérifiée dans la route
    ("GET", "/system/info"): "system:read", ("GET", "/system/status"): "system:read", ("GET", "/system/metrics"): "system:read",
    ("GET", "/audit/events"): "audit:read", ("GET", "/audit/verify"): "audit:read",
    ("GET", "/users"): "users:manage", ("POST", "/users"): "users:manage", ("PATCH", "/users/{user_id}"): "users:manage",
    ("POST", "/users/{user_id}/reset-password"): "users:manage", ("POST", "/users/{user_id}/revoke-sessions"): "users:manage",
    ("GET", "/documents/"): "documents:read", ("GET", "/documents/{document_id}"): "documents:read",
    ("POST", "/documents/"): "documents:write", ("POST", "/documents/upload"): "documents:write",
    ("GET", "/documents/search"): "documents:read",
    ("GET", "/dashboard/processing"): "documents:read", ("GET", "/dashboard/summary"): "invoices:read",
    ("POST", "/batches"): "documents:write", ("GET", "/batches"): "documents:read",
    ("POST", "/batches/inspect"): "documents:write", ("POST", "/batches/{batch_id}/retry"): "documents:write", ("GET", "/batches/{batch_id}"): "documents:read",
    ("GET", "/batches/{batch_id}/items"): "documents:read", ("GET", "/stream/recent"): "documents:read",
    ("GET", "/stream/watcher"): "connectors:read", ("POST", "/stream/watcher/start"): "connectors:manage",
    ("POST", "/stream/watcher/stop"): "connectors:manage",
    ("GET", "/documents/{document_id}/download"): "documents:read", ("GET", "/documents/{document_id}/extract"): "documents:read",
    ("GET", "/documents/{document_id}/fields"): "documents:read", ("GET", "/documents/{document_id}/text"): "documents:read",
    ("GET", "/documents/{document_id}/saved-fields"): "documents:read", ("GET", "/documents/{document_id}/line-items"): "documents:read",
    ("GET", "/documents/{document_id}/line-items/saved"): "documents:read", ("GET", "/documents/{document_id}/procurement-lines"): "documents:read",
    ("GET", "/documents/{document_id}/text-provenance"): "documents:read",
    ("GET", "/documents/{document_id}/text-provenance/export"): "documents:read",
    ("POST", "/documents/{document_id}/reextract"): "documents:ocr",
    ("POST", "/documents/{document_id}/capture-original"): "documents:write",
    ("GET", "/documents/{document_id}/capture-original"): "documents:read",
    ("GET", "/documents/{document_id}/capture-provenance"): "documents:read",
    ("GET", "/documents/{document_id}/line-review"): "documents:read",
    ("POST", "/documents/{document_id}/line-review"): "invoices:correct",
    ("PATCH", "/documents/{document_id}/line-review/lines/{line_number}"): "invoices:correct",
    ("POST", "/documents/{document_id}/line-review/lines"): "invoices:correct",
    ("POST", "/documents/{document_id}/line-review/validate"): "lines:validate",
    ("POST", "/documents/{document_id}/line-review/reopen"): "lines:validate",
    ("GET", "/documents/{document_id}/ocr"): "documents:ocr", ("POST", "/documents/{document_id}/analyze-and-save"): "documents:write",
    ("POST", "/documents/{document_id}/line-items/save"): "documents:write",
    ("GET", "/invoices"): "invoices:read", ("PATCH", "/invoices/{invoice_id}/correct"): "invoices:correct",
    ("POST", "/invoices/{invoice_id}/supplier-resolution"): "invoices:correct",
    ("PATCH", "/invoices/{invoice_id}/corrections"): "invoices:correct",
    ("POST", "/invoices/{invoice_id}/anomalies/accept"): "anomalies:accept",
    ("POST", "/invoices/{invoice_id}/approve"): "invoices:decide", ("POST", "/invoices/{invoice_id}/reject"): "invoices:decide",
    ("GET", "/exports/invoices.csv"): "exports:read", ("GET", "/exports/invoices.json"): "exports:read", ("GET", "/exports/invoices.xlsx"): "exports:read", ("GET", "/exports/documents"): "exports:read", ("GET", "/exports/history"): "exports:read",
    ("POST", "/matching/preview"): "matching:use",
    ("POST", "/matching/runs"): "matching:use",
    ("POST", "/matching/suggest"): "matching:use", ("POST", "/matching/batch"): "matching:use",
    ("GET", "/matching/runs"): "invoices:read", ("GET", "/matching/runs/{run_id}"): "invoices:read",
    ("GET", "/matching/anomalies"): "invoices:read",
    ("GET", "/anomalies"): "invoices:read", ("GET", "/anomalies/{anomaly_id}"): "invoices:read",
    ("GET", "/anomalies/assignees"): "anomalies:manage",
    ("POST", "/anomalies/{anomaly_id}/action"): "anomalies:manage", ("POST", "/anomalies/bulk"): "anomalies:manage",
    ("POST", "/matching/runs/{run_id}/decision"): "matching:decide",
    ("POST", "/captures/pairing"): "captures:use", ("GET", "/captures/pairing/{session_id}"): "captures:use",
    ("POST", "/captures/pairing/{session_id}/answer"): "captures:use", ("GET", "/captures/pairing/{session_id}/photo"): "captures:use", ("POST", "/captures/pairing/{session_id}/close"): "captures:use",
    ("POST", "/captures/preview"): "captures:use", ("POST", "/captures/analyze"): "captures:use", ("POST", "/captures/rectify"): "captures:use", ("POST", "/captures/video"): "captures:use",
    ("GET", "/connectors"): "connectors:read", ("POST", "/connectors"): "connectors:manage",
    ("GET", "/connectors/{connector_id}"): "connectors:read", ("GET", "/connectors/{connector_id}/runs"): "connectors:read",
    ("GET", "/connectors/{connector_id}/browse"): "connectors:read", ("PUT", "/connectors/{connector_id}/scope"): "connectors:manage",
    ("GET", "/connectors/{connector_id}/stats"): "connectors:read",
    ("POST", "/connectors/{connector_id}/connect"): "connectors:manage", ("POST", "/connectors/{connector_id}/disconnect"): "connectors:manage",
    ("POST", "/connectors/{connector_id}/import"): "connectors:sync",
    ("PUT", "/connectors/{connector_id}/schedule"): "connectors:manage", ("POST", "/connectors/{connector_id}/sync"): "connectors:sync",
}


def _compile(template: str) -> re.Pattern:
    return re.compile("^" + re.sub(r"\{[a-z_]+\}", "[^/]+", re.escape(template).replace(r"\{", "{").replace(r"\}", "}")) + "$")


_COMPILED = [(method, _compile(path), path, rule) for (method, path), rule in RULES.items()]


def classify(method: str, relative_path: str):
    """Renvoie (gabarit, règle) ; les chemins littéraux l'emportent sur les gabarits (ex. /connectors/oauth/callback)."""
    matches = [(path, rule) for m, rx, path, rule in _COMPILED if m == method and rx.match(relative_path)]
    if not matches:
        return None, None
    matches.sort(key=lambda item: item[0].count("{"))
    return matches[0]


def allowed(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, ())
