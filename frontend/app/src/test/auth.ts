import type { AuthValue } from "@/lib/auth";

const PERMISSIONS: Record<string, string[]> = {
  admin: ["invoices:read", "connectors:read", "connectors:sync", "connectors:manage", "users:manage", "audit:read", "system:read", "documents:read", "exports:read"],
  operator: ["invoices:read", "documents:read", "documents:write", "documents:ocr", "invoices:correct", "matching:use", "captures:use", "anomalies:manage", "connectors:read", "connectors:sync"],
  validator: ["invoices:read", "documents:read", "invoices:correct", "invoices:decide", "exports:read", "matching:use", "matching:decide", "anomalies:manage", "connectors:read"],
  auditor: ["invoices:read", "documents:read", "exports:read", "connectors:read", "audit:read", "system:read"],
};

export function authAs(role: "admin" | "operator" | "validator" | "auditor", logout = () => {}): AuthValue {
  const permissions = PERMISSIONS[role];
  return {
    session: { authenticated: true, auth_enabled: true, username: `${role}-test`, role, permissions, must_change_password: false, idle_timeout_minutes: 30, session_expires_at: null },
    can: (permission) => permissions.includes(permission),
    logout,
  };
}
export const operatorAuth = authAs("operator");
