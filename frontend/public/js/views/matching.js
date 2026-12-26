// Dossier de rapprochement : sélection facture / commande / livraisons, puis résultat du Smart Matching (lecture seule).
import { api } from "../api.js";
import {
  alert, badge, decimal, empty, errorBox, evidence, h, importedName, kv, list, loading, money, pageHead, panel,
  quantity, sourceBlock, table, text, toast,
} from "../ui.js";
import {
  anomalyKind, approvalText, checkBadge, checkName, confidenceBadge, consistencyBadge, DOSSIER, dossierBadge,
  extractionBadge, lineBadge, linkBadge, provenanceBadge, reviewBadge, validationBadge,
} from "../status.js";

const MAX_DELIVERY_NOTES = 10;
const ROLE = { invoice: "Facture", purchase_order: "Bon de commande", delivery_note: "Bon de livraison" };

const docLabel = (d) => `n°${d.id} · ${importedName(d.id) || d.filename} · ${d.supplier}`;
const ids = (value) => (value || "").split(",").map((v) => Number.parseInt(v, 10)).filter((n) => n > 0);

// --- Résultat ----------------------------------------------------------------------------------------------

function verdict(r) {
  const entry = DOSSIER[r.status];
  return h("section", { class: `panel verdict ${r.status}` },
    h("div", {},
      h("div", { class: "actions" }, dossierBadge(r.status), reviewBadge(r.requires_review),
        badge("outline", `Moteur ${text(r.version)}`)),
      h("div", { class: "title" }, entry ? entry[1] : `Statut renvoyé : ${text(r.status)}`),
      h("div", { class: "desc" }, entry ? entry[2] : ""),
      r.notice ? h("div", { class: "desc small" }, r.notice) : null),
    h("div", { class: "approval", role: "note", "aria-label": "Décision financière" },
      h("div", { class: "k" }, "Approbation financière"), h("div", { class: "v" }, approvalText(r.financial_approval)),
      h("div", { class: "k" }, "Décision automatique"),
      h("div", { class: "v" }, r.automatic_decision === null ? "Aucune (automatic_decision = null)" : text(r.automatic_decision)),
      h("div", { class: "k" }, "Écriture en base"),
      h("div", { class: "v" }, r.persisted === false ? "Aucune (prévisualisation)" : text(r.persisted))));
}

function counts(r) {
  const lines = r.lines || [];
  const by = (s) => lines.filter((l) => l.status === s).length;
  const kpi = (label, value) => h("div", { class: "kpi" }, h("div", { class: "label" }, label),
    h("div", { class: "value" }, String(value)));
  return h("div", { class: "kpis" },
    kpi("Lignes de facture", lines.length),
    kpi("Correspondances confirmées", by("matched")),
    kpi("Écarts démontrés", by("discrepancy")),
    kpi("Révisions requises", by("review")),
    kpi("Non confirmées", by("suggested") + by("ambiguous") + by("unmatched")),
    kpi("Anomalies", (r.anomalies || []).length),
    kpi("Contrôles impossibles", (r.impossible_checks || []).length));
}

function sourcePanel(s) {
  if (!s) return null;
  const current = s.current_extraction || {};
  return panel("Source des lignes de facture", { sub: "politique de source C1" }, h("div", { class: "stack" },
    h("div", { class: "actions" }, provenanceBadge(s.provenance),
      s.invoice_id ? validationBadge(s.validation_status) : badge("outline", "Facture non analysée"),
      s.snapshot && s.snapshot.stable === false ? badge("bad", "Instantané instable") : badge("ok", "Instantané stable"),
      s.files_unchanged === false ? badge("bad", "Fichier modifié pendant l'analyse") : badge("ok", "Fichiers inchangés")),
    s.blocking && s.blocking.length ? alert("bad", "Conditions bloquantes", list(s.blocking)) : null,
    s.review && s.review.length ? alert("warn", "Points à réviser", list(s.review)) : null,
    kv([
      ["Facture enregistrée", s.invoice_id ? `n°${s.invoice_id}` : "Aucune"],
      ["Lignes enregistrées", String(s.saved_line_count ?? 0)],
      ["Révision de la facture", reviewBadge(s.invoice_requires_review)],
      ["Comparaison avec l'extraction actuelle", h("span", {}, consistencyBadge(current.consistency), " ",
        extractionBadge(current.status))],
      ["Corrections humaines prises en compte", String((s.corrections || []).length)],
    ]),
    current.differences && current.differences.length
      ? alert("bad", "Différences avec l'extraction actuelle", list(current.differences.map((d) =>
        (typeof d === "string" ? d : JSON.stringify(d))))) : null,
    s.notes && s.notes.length ? alert("info", "Notes", list(s.notes)) : null));
}

function documentsPanel(r) {
  return panel("Documents du dossier", { flush: true }, table([
    { label: "Rôle", render: (d) => ROLE[d.role] || d.role },
    { label: "Document", render: (d) => h("a", { href: `#/documents/${d.document_id}` }, `n°${d.document_id}`) },
    { label: "Extraction", render: (d) => extractionBadge(d.extraction_status) },
    { label: "Numéro lu", render: (d) => text(d.document_number) },
    { label: "Commande référencée", render: (d) => (d.role === "purchase_order" ? "—" : text(d.order_reference)) },
    { label: "Lien", render: (d) => (d.link ? linkBadge(d.link) : h("span", { class: "muted" }, "Référence du dossier")) },
    { label: "Justification", render: (d) => text(d.link_reason) },
  ], r.documents || []));
}

function anomaliesPanel(r) {
  const anomalies = r.anomalies || [];
  const impossible = r.impossible_checks || [];
  return h("div", { class: "grid2" },
    panel("Anomalies", { sub: `${anomalies.length}`, flush: true }, anomalies.length ? table([
      { label: "Nature", render: (a) => anomalyKind(a.kind) },
      { label: "Ligne", num: true, render: (a) => text(a.invoice_line) },
      { label: "Message", render: (a) => text(a.message) },
      { label: "Code", mono: true, render: (a) => text(a.code) },
    ], anomalies) : empty("Aucune anomalie détectée.", "Cela ne vaut pas approbation.")),
    panel("Contrôles impossibles", { sub: `${impossible.length}`, flush: true }, impossible.length ? table([
      { label: "Ligne", num: true, render: (c) => text(c.invoice_line) },
      { label: "Contrôle", render: (c) => checkName(c.check) },
      { label: "Raison", render: (c) => text(c.reason) },
    ], impossible) : empty("Tous les contrôles ont pu être effectués.")));
}

function checksTable(checks) {
  const rows = Object.entries(checks || {});
  return table([
    { label: "Contrôle", render: ([name]) => checkName(name) },
    { label: "Résultat", render: ([, c]) => checkBadge(typeof c === "string" ? c : c.status) },
    { label: "Détail", render: ([, c]) => {
      if (typeof c !== "object" || c === null) return "—";
      const values = Object.entries(c).filter(([k]) => !["status", "reason"].includes(k))
        .map(([k, v]) => `${k} : ${Array.isArray(v) ? v.join(", ") || "—" : v === null ? "—" : v}`);
      return h("div", {}, c.reason ? h("div", {}, c.reason) : null,
        values.length ? h("div", { class: "small muted mono" }, values.join(" · ")) : null);
    } },
  ], rows);
}

function lineCard(line) {
  const inv = line.invoice_line || {};
  const q = line.quantities || {};
  const d = line.differences || {};
  const qty = (label, value) => h("div", {}, h("span", { class: "k" }, label), h("span", { class: "v" }, value));
  return h("article", { class: "linecard" },
    h("div", { class: "head" }, lineBadge(line.status), h("span", { class: "ref" }, `Ligne ${text(inv.line_number)} · ${text(inv.reference)}`),
      h("span", {}, text(inv.description)), line.requires_review ? badge("warn", "Révision requise") : null,
      badge("outline", `rattachement : ${text(line.match_method)}`), provenanceBadge(inv.provenance)),
    h("div", { class: "qtys" },
      qty("Facturé", quantity(q.invoiced)), qty("Commandé", quantity(q.ordered)), qty("Livré", quantity(q.delivered)),
      qty("Facturé − livré", decimal(d.invoiced_minus_delivered, { trimZeros: true })),
      qty("Facturé − commandé", decimal(d.invoiced_minus_ordered, { trimZeros: true })),
      qty("Écart prix unitaire", decimal(d.unit_price)), qty("Écart montant", decimal(d.amount)),
      qty("Montant facturé", money(inv.line_total))),
    line.justification && line.justification.length ? list(line.justification) : null,
    evidence("Contrôles détaillés", checksTable(line.checks)),
    evidence("Preuves documentaires", h("div", { class: "evidence-grid" },
      h("div", {}, sourceBlock(inv.source, `Facture · ligne ${text(inv.line_number)}`), confidenceBadge(inv.confidence)),
      h("div", {}, (line.order_lines || []).length ? line.order_lines.map((o) => sourceBlock(o.source,
        `Commande · ligne ${o.line_number}`)) : h("div", { class: "source" }, "Aucune ligne de commande rattachée."),
      (line.suggested_order_lines || []).length ? h("div", { class: "small muted" },
        `${line.suggested_order_lines.length} suggestion(s) non confirmée(s)`) : null),
      h("div", {}, (line.delivery_lines || []).length ? line.delivery_lines.map((l) => sourceBlock(l.source,
        `Livraison ${l.document_number || "n°" + l.document_id} · ligne ${l.line_number}`))
        : h("div", { class: "source" }, "Aucune ligne de livraison rattachée.")))));
}

function summaryPanel(s) {
  if (!s) return null;
  const pm = s.product_matching || {};
  const entries = (o) => Object.entries(o || {}).map(([k, v]) => `${k} : ${v}`).join(" · ") || "—";
  return panel("Synthèse des contrôles", {}, kv([
    ["Arithmétique facture", checkBadge(s.arithmetic && s.arithmetic.invoice)],
    ["Arithmétique commande", checkBadge(s.arithmetic && s.arithmetic.purchase_order)],
    ["Cohérence des quantités", checkBadge(s.quantity_consistency)],
    ["Cohérence des prix", checkBadge(s.price_consistency)],
    ["Qualité du lien documentaire", linkBadge(s.document_link && s.document_link.quality)],
    ["Méthodes de rattachement", entries(pm.by_method)],
    ["Lignes commandées non facturées", (pm.order_lines_not_invoiced || []).length
      ? pm.order_lines_not_invoiced.map((l) => (typeof l === "object" ? `${l.reference || ""} (ligne ${l.line_number})` : l)).join(", ") : "Aucune"],
    ["Lignes livrées non rattachées", (pm.delivery_lines_not_matched || []).length
      ? pm.delivery_lines_not_matched.map((l) => (typeof l === "object" ? `${l.reference || ""} (ligne ${l.line_number})` : l)).join(", ") : "Aucune"],
    ["Bons de livraison exclus", (s.document_link && s.document_link.excluded_delivery_notes || []).join(", ") || "Aucun"],
  ]));
}

function renderResult(r) {
  return h("div", {},
    verdict(r),
    r.status === "not_matchable" && r.reasons && r.reasons.length
      ? alert("warn", "Pourquoi le rapprochement est impossible", list(r.reasons.map(String))) : null,
    counts(r),
    sourcePanel(r.invoice_source),
    anomaliesPanel(r),
    panel("Lignes de la facture", { sub: "chaque statut est justifié par les documents", flush: true },
      (r.lines || []).length ? r.lines.map(lineCard) : empty("Aucune ligne rapprochée.")),
    h("div", { class: "grid2" }, summaryPanel(r.summary) || h("div"), documentsPanel(r)));
}

// --- Vue ---------------------------------------------------------------------------------------------------

export async function matchingView(ctx, query) {
  const params = new URLSearchParams(query || "");
  const builder = h("div", {}, loading("Chargement des documents…"));
  const result = h("div");
  ctx.main.append(
    pageHead("Rapprochement facture / commande / livraisons",
      "Prévisualisation en lecture seule : aucune écriture, aucune décision, aucune approbation."),
    builder, result);

  let documents;
  try {
    documents = await api.documents();
  } catch (error) {
    builder.replaceChildren(errorBox(error, ctx.rerender));
    return;
  }
  if (!ctx.alive()) return;
  const byType = (type) => documents.filter((d) => d.document_type === type).sort((a, b) => b.id - a.id);
  const invoices = byType("invoice");
  const orders = byType("purchase_order");
  const deliveries = byType("delivery_note");
  const missing = [[invoices, "facture"], [orders, "bon de commande"], [deliveries, "bon de livraison"]]
    .filter(([items]) => !items.length).map(([, label]) => label);
  if (missing.length) {
    builder.replaceChildren(alert("warn", "Dossier incomplet",
      `Importez au moins : ${missing.join(", ")}.`, h("div", {}, h("a", { href: "#/import" }, "Importer des documents"))));
    return;
  }

  const select = (id, items, chosen) => h("select", { id },
    items.map((d) => h("option", { value: String(d.id), selected: d.id === chosen }, docLabel(d))));
  const invoiceSelect = select("facture", invoices, ids(params.get("facture"))[0]);
  const orderSelect = select("bc", orders, ids(params.get("bc"))[0]);
  const wanted = new Set(ids(params.get("bl")));
  const boxes = deliveries.map((d) => h("input", { type: "checkbox", value: String(d.id), checked: wanted.has(d.id) }));
  const run = h("button", { type: "submit", class: "primary" }, "Lancer le rapprochement");

  const form = h("form", {},
    h("div", { class: "grid2" },
      h("div", {},
        h("div", { class: "field" }, h("label", { for: "facture" }, "Facture"), invoiceSelect,
          h("div", { class: "help" }, "Les lignes enregistrées (A2) sont utilisées en priorité ; sinon une extraction temporaire.")),
        h("div", { class: "field" }, h("label", { for: "bc" }, "Bon de commande"), orderSelect)),
      h("div", { class: "field" }, h("label", {}, `Bons de livraison (1 à ${MAX_DELIVERY_NOTES})`),
        h("div", { class: "checklist" }, deliveries.map((d, i) => h("label", {}, boxes[i], docLabel(d)))))),
    h("div", { class: "actions" }, run,
      h("span", { class: "small muted" }, "Rapprochement d'une seule facture : les autres factures de la même commande ne sont pas cumulées.")));

  async function launch() {
    const selection = {
      invoice_document_id: Number(invoiceSelect.value),
      purchase_order_document_id: Number(orderSelect.value),
      delivery_note_document_ids: boxes.filter((b) => b.checked).map((b) => Number(b.value)),
    };
    const count = selection.delivery_note_document_ids.length;
    if (count < 1 || count > MAX_DELIVERY_NOTES) {
      toast("warn", `Sélectionnez entre 1 et ${MAX_DELIVERY_NOTES} bon(s) de livraison.`);
      return;
    }
    history.replaceState(null, "", `#/rapprochement?facture=${selection.invoice_document_id}`
      + `&bc=${selection.purchase_order_document_id}&bl=${selection.delivery_note_document_ids.join(",")}`);
    run.disabled = true;
    result.replaceChildren(loading("Rapprochement en cours (extraction et contrôles)…"));
    try {
      const response = await api.matchingPreview(selection);
      if (!ctx.alive()) return;
      result.replaceChildren(renderResult(response));
      result.querySelector(".verdict")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (ctx.alive()) result.replaceChildren(errorBox(error, launch));
    } finally {
      run.disabled = false;
    }
  }
  form.addEventListener("submit", (event) => { event.preventDefault(); launch(); });
  builder.replaceChildren(panel("Constituer le dossier", {}, form));
  if (params.get("facture") && params.get("bc") && wanted.size) launch();
}
