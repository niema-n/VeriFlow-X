// Importation : factures, bons de commande, bons de livraison. Contrôles côté client, l'API reste juge.
import { api } from "../api.js";
import { alert, badge, h, lastBatch, pageHead, panel, rememberBatch, rememberName, table, toast } from "../ui.js";
import { typeLabel } from "../status.js";

const MAX_SIZE = 10 * 1024 * 1024;
const EXTENSIONS = [".pdf", ".jpg", ".jpeg", ".png"];
const PAGE_SIZE = 10;
const BATCH_STATES = {
  queued: ["mute", "En attente"],
  running: ["info", "En cours"],
  succeeded: ["ok", "Terminé"],
  retry_scheduled: ["warn", "Relance prévue"],
  failed: ["bad", "Échec"],
};
const TYPES = [
  ["invoice", "Facture", "Champs financiers, lignes d'articles, enregistrement."],
  ["purchase_order", "Bon de commande", "Lignes commandées, prix et références."],
  ["delivery_note", "Bon de livraison", "Quantités livrées et reliquats."],
];

function precheck(file) {
  const name = file.name.toLowerCase();
  if (!EXTENSIONS.some((ext) => name.endsWith(ext))) return "Format refusé : PDF, JPG, JPEG ou PNG uniquement.";
  if (file.size === 0) return "Fichier vide.";
  if (file.size > MAX_SIZE) return "Fichier de plus de 10 Mo.";
  return null;
}

function progress(items) {
  return table([
    { label: "Fichier", render: (row) => row.name },
    { label: "État", render: (row) => badge(...(BATCH_STATES[row.status] || ["mute", row.status])) },
    { label: "Tentatives", render: (row) => String(row.attempts ?? 0) },
    { label: "Détail", render: (row) => row.error || (row.duplicate_of ? `Doublon du fichier ${row.duplicate_of}`
      : row.next_attempt_at ? `Relance à ${new Date(row.next_attempt_at).toLocaleString()}`
      : row.result?.requires_review ? "Résultat enregistré, revue requise"
      : row.result ? "Résultat enregistré" : "") },
    { label: "", render: (row) => row.document_id && /^[1-9]\d*$/.test(String(row.document_id))
      ? h("a", { class: "button", href: `#/documents/${row.document_id}` }, "Ouvrir") : "" },
  ], items);
}

export async function importView(ctx) {
  const results = [];
  const resultZone = h("div");
  const fileInput = h("input", { type: "file", id: "fichiers", multiple: true, accept: EXTENSIONS.join(","),
    class: "visually-hidden" });
  const chosen = h("div", { class: "small muted" }, "Aucun fichier sélectionné.");
  const supplier = h("input", { type: "text", id: "fournisseur", maxlength: "200", required: true,
    autocomplete: "off", placeholder: "ex. Synthetix Fournitures" });
  const submit = h("button", { type: "submit", class: "primary" }, "Importer");
  const queue = h("button", { type: "submit" }, "Mettre en file par lot");
  const batchZone = h("div", { "aria-live": "polite" });
  const streamZone = h("div");
  const previous = h("button", { type: "button", disabled: true }, "Précédent");
  const next = h("button", { type: "button", disabled: true }, "Suivant");
  const refresh = h("button", { type: "button" }, "Actualiser");
  let batchId = lastBatch();
  let offset = 0;
  let viewVersion = 0;
  let refreshing = false;
  let active = true;
  let files = [];

  async function refreshBatch() {
    const version = ++viewVersion;
    const current = () => ctx.alive() && version === viewVersion;
    if (!batchId) {
      batchZone.replaceChildren("Aucun lot sélectionné.");
      return;
    }
    try {
      const [summary, page] = await Promise.all([api.batch(batchId), api.batchItems(batchId, offset, PAGE_SIZE)]);
      if (!current()) return;
      previous.disabled = !offset;
      next.disabled = offset + PAGE_SIZE >= page.total;
      active = ["queued", "running", "retry_scheduled"].includes(summary.status);
      batchZone.replaceChildren(
        h("p", {}, `Lot ${batchId} · ${summary.job_count} traitement(s) pour ${summary.total} fichier(s)`),
        h("p", {}, Object.entries(BATCH_STATES).map(([state, [tone, label]]) =>
          h("span", {}, badge(tone, `${label} ${summary.counts[state] ?? 0}`), " "))),
        h("p", {}, `Fichiers ${offset + 1}–${offset + page.items.length} sur ${page.total}`),
        progress(page.items));
    } catch (error) {
      if (current()) batchZone.replaceChildren(alert("warn", "Suivi du lot indisponible", error.message));
    }
  }

  async function refreshProgress({ force = false } = {}) {
    if (!ctx.alive() || refreshing) return;
    refreshing = true;
    try {
      await Promise.all([
        force || active ? refreshBatch() : Promise.resolve(),
        api.recentStream().then((activity) => {
          if (ctx.alive()) streamZone.replaceChildren(
            h("p", { class: "muted" }, "État du connecteur non observable. Dernières réceptions enregistrées ci-dessous."),
            activity.items.length ? progress(activity.items) : h("p", {}, "Aucune réception enregistrée."));
        }).catch((error) => {
          if (ctx.alive()) streamZone.replaceChildren(alert("warn", "Réceptions indisponibles", error.message));
        }),
      ]);
    } finally {
      refreshing = false;
    }
  }

  previous.addEventListener("click", () => { offset = Math.max(0, offset - PAGE_SIZE); void refreshBatch(); });
  next.addEventListener("click", () => { offset += PAGE_SIZE; void refreshBatch(); });
  refresh.addEventListener("click", () => { void refreshProgress({ force: true }); });

  function setFiles(list) {
    files = Array.from(list || []);
    chosen.replaceChildren(files.length
      ? h("ul", { class: "plain" }, files.map((f) => h("li", {}, `${f.name} — ${(f.size / 1024).toFixed(0)} Ko`,
        precheck(f) ? h("span", {}, " ", badge("bad", precheck(f))) : null)))
      : "Aucun fichier sélectionné.");
  }
  fileInput.addEventListener("change", () => setFiles(fileInput.files));

  const drop = h("div", { class: "drop" },
    h("div", {}, "Déposez les fichiers ici ou "),
    h("label", { for: "fichiers", class: "button" }, "Choisir des fichiers"), fileInput,
    h("div", { class: "small muted" }, "PDF, JPG, JPEG ou PNG · 10 Mo maximum par fichier"));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); setFiles(e.dataTransfer.files); });

  function renderResults() {
    resultZone.replaceChildren(results.length ? panel("Résultats de l'import", { flush: true }, table([
      { label: "Fichier", render: (r) => r.name },
      { label: "Type", render: (r) => typeLabel(r.type) },
      { label: "Résultat", render: (r) => (r.status === "pending" ? badge("mute", "En cours…")
        : r.document ? badge("ok", "Importé") : badge("bad", "Refusé")) },
      { label: "Détail", render: (r) => (r.document
        ? h("span", {}, `Document n°${r.document.id} enregistré — aucune analyse effectuée à ce stade.`)
        : r.error || "") },
      { label: "", render: (r) => (r.document ? h("a", { class: "button", href: `#/documents/${r.document.id}` },
        "Ouvrir") : "") },
    ], results)) : null);
  }

  const form = h("form", { novalidate: true },
    h("div", { class: "field" }, h("label", {}, "Type de document"),
      h("div", { class: "choice", role: "radiogroup" }, TYPES.map(([value, label, desc], i) =>
        h("label", {}, h("input", { type: "radio", name: "type", value, checked: i === 0 }), label,
          h("span", { class: "d" }, desc))))),
    h("div", { class: "field" }, h("label", { for: "fournisseur" }, "Libellé fournisseur"), supplier,
      h("div", { class: "help" }, "Saisi par vous et conservé tel quel : ce n'est pas le fournisseur extrait du document.")),
    h("div", { class: "field" }, h("label", { for: "fichiers" }, "Fichiers"), drop, chosen),
    h("div", { class: "actions" }, submit, queue));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const type = form.querySelector("input[name=type]:checked").value;
    const label = supplier.value.trim();
    if (!label) { toast("warn", "Libellé fournisseur requis."); supplier.focus(); return; }
    if (!files.length) { toast("warn", "Aucun fichier sélectionné."); return; }
    submit.disabled = queue.disabled = true;
    if (event.submitter === queue) {
      try {
        const batch = await api.submitBatch(files, type, label);
        batchId = batch.id;
        rememberBatch(batchId);
        offset = 0;
        active = true;
        await refreshBatch();
        setFiles([]);
        fileInput.value = "";
      } catch (error) {
        toast("warn", error.message);
      } finally {
        submit.disabled = queue.disabled = false;
      }
      return;
    }
    for (const file of files) {
      const row = { name: file.name, type, status: "pending" };
      results.unshift(row);
      renderResults();
      const refused = precheck(file);
      if (refused) {
        Object.assign(row, { status: "done", error: refused });
      } else {
        try {
          row.document = await api.upload(file, type, label);
          rememberName(row.document.id, file.name);
        } catch (error) {
          row.error = error.message;
        }
        row.status = "done";
      }
      renderResults();
    }
    submit.disabled = queue.disabled = false;
    setFiles([]);
    fileInput.value = "";
  });

  ctx.main.append(
    pageHead("Importer des documents", "L’import simple enregistre les fichiers. La mise en lot les confie au worker."),
    h("div", { class: "grid2" },
      panel("Nouveau document", {}, form),
      panel("À savoir", {}, h("div", { class: "stack" },
        alert("info", "PDF à texte natif recommandé",
          "Les lignes d'articles et le rapprochement exigent un PDF à texte natif. Les images (JPG, PNG) ne permettent que la lecture OCR des champs de facture."),
        alert("mute", "Aucune décision automatique",
          "Importer, analyser ou rapprocher un document ne vaut jamais approbation financière."),
        alert("warn", "Données de démonstration",
          "Utilisez des documents synthétiques : l'environnement local n'a ni authentification ni contrôle d'accès.")))),
    resultZone,
    panel("Suivi du dernier lot", {}, h("div", { class: "actions" }, previous, next, refresh), batchZone),
    panel("Réceptions du dossier surveillé", {}, streamZone));
  async function poll() {
    if (!ctx.alive()) return;
    if (!document.hidden) await refreshProgress();
    if (ctx.alive()) setTimeout(poll, 4000);
  }
  await refreshProgress({ force: true });
  if (ctx.alive()) setTimeout(poll, 4000);
}
