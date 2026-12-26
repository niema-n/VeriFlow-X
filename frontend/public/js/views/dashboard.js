// Tableau de bord : documents importés et état réel de traitement des factures (API uniquement).
import { api } from "../api.js";
import {
  badge, dateTime, empty, errorBox, h, importedName, loading, money, pageHead, panel, pool, table, text,
} from "../ui.js";
import { DOCUMENT_TYPES, reviewBadge, savedFieldsBadge, savedLinesBadge, typeLabel, validationBadge } from "../status.js";

const FILTERS = [["all", "Tous"], ["invoice", "Factures"], ["purchase_order", "Bons de commande"],
  ["delivery_note", "Bons de livraison"]];

export async function dashboardView(ctx) {
  const kpis = h("div", { class: "kpis" });
  const listZone = h("div", {}, loading("Chargement des documents…"));
  ctx.main.append(
    pageHead("Tableau de bord", "Documents importés et état de leur traitement, tels que renvoyés par l'API.", {
      actions: [h("a", { class: "button", href: "#/import" }, "Importer des documents"),
        h("a", { class: "button primary", href: "#/rapprochement" }, "Constituer un dossier")],
    }),
    kpis, listZone);

  let documents;
  try {
    documents = await api.documents();
  } catch (error) {
    listZone.replaceChildren(errorBox(error, ctx.rerender));
    return;
  }
  if (!Array.isArray(documents) || !documents.length) {
    listZone.replaceChildren(panel("Documents", {}, empty("Aucun document importé.",
      h("div", {}, h("a", { href: "#/import" }, "Importer une facture, un bon de commande ou un bon de livraison")))));
    return;
  }
  documents.sort((a, b) => b.id - a.id);
  const invoices = documents.filter((d) => d.document_type === "invoice");
  const state = new Map();  // id -> { fields, lines } ; undefined = pas encore vérifié
  let filter = "all";
  let done = 0;
  const progress = h("span", { class: "muted small", role: "status" });

  function renderKpis() {
    const count = (type) => documents.filter((d) => d.document_type === type).length;
    const known = invoices.map((d) => state.get(d.id)).filter(Boolean);
    const checked = known.length === invoices.length;
    const value = (n) => (checked ? String(n) : "…");
    const kpi = (label, v, hint) => h("div", { class: "kpi" }, h("div", { class: "label" }, label),
      h("div", { class: "value" }, v), hint ? h("div", { class: "hint" }, hint) : null);
    kpis.replaceChildren(
      kpi("Documents importés", String(documents.length)),
      kpi(DOCUMENT_TYPES.invoice + "s", String(count("invoice"))),
      kpi("Bons de commande", String(count("purchase_order"))),
      kpi("Bons de livraison", String(count("delivery_note"))),
      kpi("Factures analysées", value(known.filter((s) => s.fields).length), "Analyse financière enregistrée"),
      kpi("Factures avec lignes enregistrées", value(known.filter((s) => s.lines).length)),
      kpi("Révision humaine requise", value(known.filter((s) => s.fields && s.fields.requires_review === true).length),
        "Parmi les factures analysées"),
      kpi("Décisions financières prises", value(known.filter((s) => s.fields
        && ["approved", "rejected"].includes(s.fields.validation_status)).length), "Approbations et rejets humains"),
    );
  }

  function invoiceCell(doc, render) {
    if (doc.document_type !== "invoice") return h("span", { class: "muted small" }, "Non applicable");
    const s = state.get(doc.id);
    if (!s) return h("span", { class: "muted" }, "…");
    if (s.error) return badge("bad", "Erreur de lecture", s.error.message);
    return render(s);
  }

  function renderTable() {
    const rows = documents.filter((d) => filter === "all" || d.document_type === filter);
    const tabs = h("div", { class: "tabs", role: "group", "aria-label": "Filtrer par type" },
      FILTERS.map(([key, label]) => h("button", { type: "button", "aria-pressed": String(filter === key),
        onclick: () => { filter = key; renderTable(); } }, label)));
    listZone.replaceChildren(panel("Documents", { sub: `${rows.length} affiché(s)`, actions: [progress, tabs], flush: true },
      table([
        { label: "N°", num: true, render: (d) => h("a", { href: `#/documents/${d.id}` }, String(d.id)) },
        { label: "Type", render: (d) => typeLabel(d.document_type) },
        { label: "Document", render: (d) => h("div", {}, importedName(d.id) || h("span", { class: "mono" }, d.filename),
          importedName(d.id) ? h("div", { class: "muted small" }, "nom saisi dans ce navigateur") : null) },
        { label: "Libellé fournisseur", render: (d) => text(d.supplier) },
        { label: "Importé le", render: (d) => dateTime(d.created_at) },
        { label: "Analyse financière", render: (d) => invoiceCell(d, (s) => h("div", {}, savedFieldsBadge(s.fields),
          s.fields?.invoice_number ? h("div", { class: "small muted" }, `N° ${s.fields.invoice_number}`) : null)) },
        { label: "Total TTC enregistré", num: true, render: (d) => invoiceCell(d, (s) => (s.fields
          ? money(s.fields.total_ttc, s.fields.currency) : "—")) },
        { label: "Lignes", render: (d) => invoiceCell(d, (s) => savedLinesBadge(s.lines)) },
        { label: "Révision", render: (d) => invoiceCell(d, (s) => (s.fields ? reviewBadge(s.fields.requires_review) : "—")) },
        { label: "Décision financière", render: (d) => invoiceCell(d, (s) => (s.fields
          ? validationBadge(s.fields.validation_status) : h("span", { class: "muted small" }, "—"))) },
        { label: "", render: (d) => h("a", { class: "button", href: `#/documents/${d.id}` }, "Ouvrir") },
      ], rows, { emptyText: "Aucun document de ce type." }),
      h("div", { class: "body small muted" },
        "L'état d'extraction n'est pas conservé par l'API : il est recalculé à l'ouverture d'un document. ",
        "Les montants affichés sont ceux enregistrés (éventuellement corrigés par un humain). ",
        "Aucun statut affiché ici ne constitue une approbation financière, sauf une décision humaine explicite.")));
  }

  renderKpis();
  renderTable();
  progress.textContent = invoices.length ? `Vérification des factures : 0/${invoices.length}` : "";
  await pool(invoices, 4, async (doc) => {
    try {
      const [fields, lines] = await Promise.all([api.savedFields(doc.id), api.savedLines(doc.id)]);
      state.set(doc.id, { fields, lines });
    } catch (error) {
      state.set(doc.id, { error });
    }
    done += 1;
    progress.textContent = `Vérification des factures : ${done}/${invoices.length}`;
  });
  if (!ctx.alive()) return;
  progress.textContent = invoices.length ? "État des factures à jour" : "";
  renderKpis();
  renderTable();
}
