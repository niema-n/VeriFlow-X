import { z } from "zod";

/** Seul accès réseau de l'application : même origine (/api/v1), jamais de jeton, jamais de secret. */
export const API_PREFIX = "/api/v1";

export class ApiError extends Error {
  status: number;
  body: unknown;
  /** 0 = serveur local injoignable (réseau), pas une réponse HTTP. */
  constructor(status: number, message: string, body: unknown = null) {
    super(message);
    this.status = status;
    this.body = body;
  }
  get isNetwork() {
    return this.status === 0 || this.status === 502;
  }
  get isConflict() {
    return this.status === 409;
  }
}

const DEFAULT_MESSAGES: Record<number, string> = {
  0: "Serveur local injoignable.",
  401: "Session absente ou expirée : reconnectez-vous.",
  403: "Requête refusée (permission, origine ou accès local uniquement).",
  429: "Trop de tentatives. Réessayez plus tard.",
  404: "Ressource introuvable.",
  405: "Méthode non autorisée.",
  409: "Conflit : l'opération n'a pas été appliquée.",
  413: "Fichier trop volumineux.",
  415: "Format non pris en charge.",
  421: "Hôte non autorisé.",
  422: "Requête refusée par l'API.",
  500: "Erreur interne de l'API.",
  502: "API VeriFlow X injoignable.",
  503: "Service indisponible.",
};

export function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg).replace(/^Value error, /, "") : String(d)))
        .join(" ; ");
    }
  }
  if (typeof body === "string" && body.trim() && body.length < 300) return body.trim();
  return DEFAULT_MESSAGES[status] ?? `Erreur HTTP ${status}.`;
}

export interface RequestOptions {
  json?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

/** Appelé quand l'API répond 401 sur une requête métier (session expirée ou révoquée) : l'application revient à l'écran de connexion. */
let unauthorizedHandler: (() => void) | null = null;
export const setUnauthorizedHandler = (handler: (() => void) | null) => { unauthorizedHandler = handler; };

/** Jeton CSRF (double soumission) : cookie lisible posé à la connexion, renvoyé en en-tête sur toute requête qui modifie l'état. */
export function csrfToken(): string | null {
  const found = document.cookie.split("; ").find((c) => c.startsWith("vfx_csrf="));
  return found ? decodeURIComponent(found.slice("vfx_csrf=".length)) : null;
}

async function raw(method: string, path: string, options: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json, */*", ...options.headers };
  if (method !== "GET" && method !== "HEAD") {
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form;
  }
  let response: Response;
  try {
    response = await fetch(API_PREFIX + path, { method, headers, body, cache: "no-store", credentials: "same-origin", signal: options.signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, DEFAULT_MESSAGES[0]);
  }
  if (!response.ok) {
    const text = await response.text();
    let parsed: unknown = text;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      /* texte brut */
    }
    if (response.status === 401 && !path.startsWith("/auth/")) unauthorizedHandler?.();
    throw new ApiError(response.status, errorMessage(response.status, parsed), parsed);
  }
  return response;
}

/** Requête JSON validée par un schéma zod : une réponse inattendue devient une erreur explicite, jamais une donnée inventée. */
export async function request<T>(method: string, path: string, schema: z.ZodType<T>, options?: RequestOptions): Promise<T> {
  const response = await raw(method, path, options);
  const data: unknown = await response.json();
  const parsed = schema.safeParse(data);
  if (!parsed.success) {
    throw new ApiError(response.status, `Réponse inattendue de l'API (${path}) : ${parsed.error.issues[0]?.path.join(".") || "forme"}.`, data);
  }
  return parsed.data;
}

export async function requestBlob(method: string, path: string, options?: RequestOptions): Promise<{ blob: Blob; headers: Headers }> {
  const response = await raw(method, path, options);
  return { blob: await response.blob(), headers: response.headers };
}

export async function requestText(path: string): Promise<string> {
  return (await raw("GET", path)).text();
}

/** 404 attendu (aucune donnée enregistrée) : null, pas une erreur. */
export async function optional<T>(promise: Promise<T>): Promise<T | null> {
  try {
    return await promise;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
