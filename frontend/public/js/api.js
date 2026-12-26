// Accès à l'API VeriFlow X via le serveur local (même origine). Aucune donnée n'est inventée ni mise en cache.

export class ApiError extends Error {
  constructor(status, message, body = null) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

const PREFIX = "/api/v1";

function detailOf(status, body) {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = body.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail.map((d) => (d && d.msg ? String(d.msg).replace(/^Value error, /, "") : String(d))).join(" ; ");
    }
    if (detail && typeof detail === "object" && detail.message) return String(detail.message);
  }
  if (typeof body === "string" && body.trim()) return body.trim();
  return {
    0: "Serveur local injoignable.",
    404: "Ressource introuvable.",
    409: "Conflit : l'opération n'a pas été appliquée.",
    413: "Fichier trop volumineux.",
    415: "Format de document non pris en charge pour cette opération.",
    422: "Requête refusée par l'API.",
    500: "Erreur interne de l'API.",
    502: "API VeriFlow X injoignable.",
  }[status] || `Erreur HTTP ${status}.`;
}

async function request(method, path, { json, form, blob = false } = {}) {
  const options = { method, headers: { Accept: blob ? "*/*" : "application/json" }, cache: "no-store",
                    credentials: "same-origin" };
  if (method !== "GET" && method !== "HEAD") {  // P5 : jeton CSRF (double soumission) pour toute requête qui modifie l'état
    const csrf = document.cookie.split("; ").find((c) => c.startsWith("vfx_csrf="));
    if (csrf) options.headers["X-CSRF-Token"] = decodeURIComponent(csrf.slice("vfx_csrf=".length));
  }
  if (json !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(json);
  }
  if (form !== undefined) options.body = form;
  let response;
  try {
    response = await fetch(PREFIX + path, options);
  } catch {
    throw new ApiError(0, detailOf(0, null));
  }
  if (blob && response.ok) return { status: response.status, body: await response.blob() };
  const text = await response.text();
  let body = null;
  if (text) {
    try { body = JSON.parse(text); } catch { body = text; }
  }
  if (response.status === 401) throw new ApiError(401, "Session absente ou expirée : ouvrez une session depuis l'application principale (/), puis revenez ici.", body);
  if (response.status === 403) throw new ApiError(403, "Permission insuffisante pour cette action.", body);
  if (!response.ok) throw new ApiError(response.status, detailOf(response.status, body), body);
  return { status: response.status, body };
}

// 404 attendu (ex. « aucune analyse enregistrée ») : null, pas une erreur.
async function optional(promise) {
  try {
    return (await promise).body;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

const id = (value) => encodeURIComponent(String(value));

export const api = {
  health: () => request("GET", "/health").then((r) => r.body),
  documents: () => request("GET", "/documents/").then((r) => r.body),
  document: (doc) => request("GET", `/documents/${id(doc)}`).then((r) => r.body),
  fields: (doc) => request("GET", `/documents/${id(doc)}/fields`).then((r) => r.body),
  lineItems: (doc) => request("GET", `/documents/${id(doc)}/line-items`).then((r) => r.body),
  procurementLines: (doc) => request("GET", `/documents/${id(doc)}/procurement-lines`).then((r) => r.body),
  savedFields: (doc) => optional(request("GET", `/documents/${id(doc)}/saved-fields`)),
  savedLines: (doc) => optional(request("GET", `/documents/${id(doc)}/line-items/saved`)),
  download: (doc) => request("GET", `/documents/${id(doc)}/download`, { blob: true }).then((r) => r.body),
  upload(file, documentType, supplier) {
    const form = new FormData();
    form.append("document_type", documentType);
    form.append("supplier", supplier);
    form.append("file", file, file.name);
    return request("POST", "/documents/upload", { form }).then((r) => r.body);
  },
  async submitBatch(files, documentType, supplier) {
    const form = new FormData();
    form.append("document_type", documentType);
    form.append("supplier", supplier);
    for (const file of files) form.append("files", file, file.name);
    try {
      return (await request("POST", "/batches", { form })).body;
    } catch (error) {
      // An all-rejected upload still has a persisted report and a real batch ID.
      if (error.status === 422 && error.body?.id && error.body.job_count === 0) return error.body;
      throw error;
    }
  },
  batch: (batch) => request("GET", `/batches/${id(batch)}`).then((r) => r.body),
  batchItems: (batch, offset, limit) =>
    request("GET", `/batches/${id(batch)}/items?${new URLSearchParams({ offset, limit })}`).then((r) => r.body),
  recentStream: () => request("GET", "/stream/recent").then((r) => r.body),
  analyzeAndSave: (doc) => request("POST", `/documents/${id(doc)}/analyze-and-save`).then((r) => r.body),
  saveLines: (doc) => request("POST", `/documents/${id(doc)}/line-items/save`),  // 201 saved / 200 already_saved
  // Correction humaine d'un champ : aucune approbation, la facture reste « en attente ».
  correctInvoice: (invoiceId, correction) =>
    request("PATCH", `/invoices/${id(invoiceId)}/correct`, { json: correction }).then((r) => r.body),
  matchingPreview: (selection) => request("POST", "/matching/preview", { json: selection }).then((r) => r.body),
};
