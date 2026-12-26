// Aides d'affichage. Tout texte passe par textContent ou des nœuds texte : aucune donnée n'est interprétée en HTML.

export function h(tag, attrs = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") element.className = value;
    else if (key.startsWith("on") && typeof value === "function") element.addEventListener(key.slice(2), value);
    else if (value === true) element.setAttribute(key, "");
    else element.setAttribute(key, String(value));
  }
  append(element, children);
  return element;
}

export function append(element, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

export const DASH = "—";

// Décimaux transmis en chaîne par l'API : mise en forme française sans conversion flottante.
export function decimal(value, { trimZeros = false } = {}) {
  if (value === null || value === undefined || value === "") return DASH;
  const text = String(value).trim();
  const match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(text);
  if (!match) return text;
  const [, sign, integer, fraction = ""] = match;
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const frac = trimZeros ? fraction.replace(/0+$/, "") : fraction;
  return (sign === "-" ? "−" : sign) + grouped + (frac ? "," + frac : "");
}

export const quantity = (value) => decimal(value, { trimZeros: true });

export function money(value, currency) {
  if (value === null || value === undefined || value === "") return DASH;
  return decimal(value) + (currency ? " " + currency : "");
}

export function isoDate(value) {
  if (!value) return DASH;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  return match ? `${match[3]}/${match[2]}/${match[1]}` : String(value);
}

export function dateTime(value) {
  if (!value) return DASH;
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(value));
  return match ? `${match[3]}/${match[2]}/${match[1]} ${match[4]}:${match[5]}` : String(value);
}

export const text = (value) => (value === null || value === undefined || value === "" ? DASH : String(value));

export function badge(kind, label, title) {
  return h("span", { class: `badge ${kind}`, title }, label);
}

export function alert(kind, title, ...body) {
  return h("div", { class: `alert ${kind}`, role: kind === "bad" ? "alert" : "note" }, title ? h("strong", {}, title) : null,
           ...body);
}

export function list(items) {
  return items && items.length ? h("ul", { class: "plain" }, items.map((item) => h("li", {}, item))) : null;
}

export function loading(message = "Chargement…") {
  return h("div", { class: "loading", role: "status" }, h("span", { class: "spinner", "aria-hidden": "true" }), message);
}

export function empty(title, detail) {
  return h("div", { class: "empty" }, h("strong", {}, title), detail || null);
}

export function errorBox(error, retry) {
  const status = error && typeof error.status === "number" ? error.status : null;
  const title = status === 0 || status === 502 ? "API indisponible"
    : status ? `Erreur HTTP ${status}` : "Erreur inattendue";
  return alert("bad", title, h("div", {}, error && error.message ? error.message : String(error)),
               retry ? h("div", { class: "actions" }, h("button", { onclick: retry, type: "button" }, "Réessayer")) : null);
}

export function panel(title, { sub, actions, flush = false, id } = {}, ...body) {
  return h("section", { class: "panel", id },
    h("header", {}, h("h2", {}, title, sub ? h("span", { class: "sub" }, sub) : null),
      actions ? h("div", { class: "actions" }, actions) : null),
    h("div", { class: flush ? "body flush" : "body" }, ...body));
}

export function pageHead(title, description, { actions, crumbs } = {}) {
  return h("div", { class: "pagehead" },
    h("div", {}, crumbs ? h("div", { class: "crumbs" }, crumbs) : null, h("h1", {}, title),
      description ? h("p", {}, description) : null),
    actions ? h("div", { class: "actions" }, actions) : null);
}

export function kv(pairs) {
  return h("dl", { class: "kv" }, pairs.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}

export function table(columns, rows, { emptyText = "Aucune donnée." } = {}) {
  if (!rows.length) return empty(emptyText);
  return h("div", { class: "tablewrap" }, h("table", {},
    h("thead", {}, h("tr", {}, columns.map((c) => h("th", { class: c.num ? "num" : null, scope: "col" }, c.label)))),
    h("tbody", {}, rows.map((row) => h("tr", {}, columns.map((c) =>
      h("td", { class: [c.num ? "num" : "", c.mono ? "mono" : ""].join(" ").trim() || null }, c.render(row))))))));
}

// Preuve documentaire : page et texte des rangées PDF d'où provient une ligne.
export function sourceBlock(source, label) {
  if (!source || !Array.isArray(source.rows) || !source.rows.length) {
    return h("div", { class: "source" }, h("span", { class: "tag" }, label || "Source"), "Aucune source fournie par l'API.");
  }
  return h("div", { class: "source" },
    h("span", { class: "tag" }, `${label ? label + " · " : ""}page ${text(source.page)}`),
    source.rows.map((row) => (row.text || "") + "\n"));
}

export function evidence(summaryText, ...content) {
  return h("details", { class: "evidence" }, h("summary", {}, summaryText), ...content);
}

export function toast(kind, title, message) {
  let zone = document.querySelector(".toast-zone");
  if (!zone) {
    zone = h("div", { class: "toast-zone", "aria-live": "assertive" });
    document.body.append(zone);
  }
  const box = alert(kind, title, message || null);
  zone.append(box);
  setTimeout(() => box.remove(), 7000);
}

// Nom de fichier saisi à l'import : mémorisé seulement dans ce navigateur (l'API stocke un nom aléatoire).
const NAMES_KEY = "veriflowx.noms-importes";
export function rememberName(documentId, name) {
  try {
    const names = JSON.parse(localStorage.getItem(NAMES_KEY) || "{}");
    names[String(documentId)] = String(name).slice(0, 255);
    localStorage.setItem(NAMES_KEY, JSON.stringify(names));
  } catch { /* stockage indisponible : sans conséquence */ }
}

const LAST_BATCH = "veriflow.lastBatch";
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export function rememberBatch(id) {
  if (typeof id !== "string" || !UUID.test(id)) return;
  try { localStorage.setItem(LAST_BATCH, id); } catch {}
}

export function lastBatch() {
  try {
    const id = localStorage.getItem(LAST_BATCH);
    return id && UUID.test(id) ? id : null;
  } catch {
    return null;
  }
}
export function importedName(documentId) {
  try {
    return JSON.parse(localStorage.getItem(NAMES_KEY) || "{}")[String(documentId)] || null;
  } catch {
    return null;
  }
}

// Exécute des tâches asynchrones avec un parallélisme borné (évite de saturer l'API locale).
export async function pool(items, limit, worker) {
  const results = new Array(items.length);
  let next = 0;
  async function run() {
    while (next < items.length) {
      const index = next++;
      try { results[index] = { ok: true, value: await worker(items[index]) }; }
      catch (error) { results[index] = { ok: false, error }; }
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, run));
  return results;
}
