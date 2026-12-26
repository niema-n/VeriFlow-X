// Fiche document : extraction structurée, lignes et leurs sources, données enregistrées, actions explicites.
import { api, ApiError } from "../api.js";
import {
  alert, badge, dateTime, decimal, errorBox, evidence, h, importedName, isoDate, kv, list, loading, money, pageHead,
  panel, quantity, sourceBlock, table, text, toast,
} from "../ui.js";
import {
  checkBadge, checkName, confidenceBadge, extractionBadge, reviewBadge, savedFieldsBadge, savedLinesBadge, typeLabel,
  validationBadge,
} from "../status.js";

const yesNo = (value) => (value === true ? "Oui" : value === false ? "Non" : "Non vérifiable");

// Zone autonome : chargement, erreur avec relance, rendu.
function section(loader, render) {
  const zone = h("div", {}, loading());
  const run = async () => {
    zone.replaceChildren(loading());
    try {
      zone.replaceChildren(render(await loader(), run));
    } catch (error) {
      zone.replaceChildren(errorBox(error, run));
    }
  };
  run();
  return { zone, run };
}

function warnings(items, title = "Avertissements de l'extraction") {
  return items && items.length ? alert("warn", title, list(items.map(String))) : null;
}

function issues(line) {
  return line.issues && line.issues.length ? list(line.issues.map(String)) : h("span", { class: "muted" }, "—");
}

function arithmetic(line) {
  const a = line.checks && line.checks.arithmetic;
  if (!a) return h("span", { class: "muted" }, "—");
  const status = typeof a === "string" ? a : a.status;
  return h("div", {}, checkBadge(status), a.difference && a.difference !== "0.00"
    ? h("div", { class: "small muted" }, `écart ${decimal(a.difference)}`) : null);
}

function extractionChecks(checks) {
  if (!checks || !checks.length) return null;
  return table([
    { label: "Contrôle", render: (c) => checkName(c.code) },
    { label: "Résultat", render: (c) => checkBadge(c.status) },
    { label: "Calculé", num: true, render: (c) => decimal(c.calculated) },
    { label: "Document", num: true, render: (c) => decimal(c.document) },
  ], checks);
}

function abstention(extraction) {
  if (extraction.status !== "abstained") return null;
  return alert("bad", "Extraction impossible", text(extraction.message || extraction.abstention_reason),
    h("div", { class: "small" }, "Le moteur s'abstient plutôt que de produire des lignes incertaines."));
}

// --- Facture -------------------------------------------------------------------------------------------------

// Valeur absente : abstention explicite (le moteur ne devine pas), jamais un simple tiret.
const read = (value) => (value === null || value === undefined || value === ""
  ? h("span", { class: "muted", title: "Le moteur s'est abstenu : valeur absente ou non fiable." }, "Non lu (abstention)")
  : String(value));

function fieldsPanel(data) {
  const f = data.fields || {};
  const x = data.extraction || {};
  const missing = ["invoice_number", "invoice_date", "supplier", "customer"].filter((k) => !f[k]);
  const byOcr = Number(x.ocr_pages) > 0;
  return h("div", { class: "stack" },
    byOcr ? alert("info", "Lecture par OCR (image ou scan)",
      missing.length
        ? "Les champs non fiables sont laissés vides (abstention) plutôt que devinés : enregistrez l'analyse puis corrigez-les."
        : "Tous les champs ont été lus ; relisez-les avec le document original.") : null,
    kv([
      ["Numéro de facture", read(f.invoice_number)],
      ["Date de facture", f.invoice_date ? isoDate(f.invoice_date) : read(null)],
      ["Fournisseur (lu)", read(f.supplier)],
      ["Client (lu)", read(f.customer)],
      ["Total HT", money(f.subtotal_ht, f.currency)],
      ["TVA", money(f.vat_amount, f.currency)],
      ["Total TTC", money(f.total_ttc, f.currency)],
      ["Devise", text(f.currency)],
      ["HT + TVA = TTC", yesNo(f.amounts_consistent)],
      ["Révision", reviewBadge(f.requires_review)],
      ["Mode de lecture", `${text(x.extraction_mode)} · ${text(x.page_count)} page(s) · ${text(x.ocr_pages)} page(s) OCR`],
    ]),
    warnings(f.warnings, "Champs non détectés ou douteux"),
    evidence("Texte lu dans le document (preuve)", ...(x.pages || []).map((p) =>
      h("div", { class: "source" }, h("span", { class: "tag" }, `page ${p.page_number} · ${p.method}`), p.text || ""))));
}

const CORRECTABLE = [
  ["invoice_number", "Numéro de facture", "invoice_number", "ex. F2026P0001"],
  ["invoice_date", "Date de facture", "invoice_date", "AAAA-MM-JJ"],
  ["supplier_name", "Fournisseur", "supplier", "texte, 200 caractères maximum"],
  ["customer_name", "Client", "customer", "texte, 200 caractères maximum"],
  ["subtotal_ht", "Total HT", "subtotal_ht", "ex. 38.00 (point décimal, 2 décimales)"],
  ["vat_amount", "TVA", "vat_amount", "ex. 7.60"],
  ["total_ttc", "Total TTC", "total_ttc", "ex. 45.60"],
  ["currency", "Devise", "currency", "EUR ou MAD"],
];

// Correction humaine d'un champ enregistré. Ne décide rien : la facture reste « en attente ».
function correctionForm(saved, onDone) {
  const select = h("select", { id: "corr-field" }, CORRECTABLE.map(([value, label]) => h("option", { value }, label)));
  const value = h("input", { type: "text", id: "corr-value", maxlength: "200", autocomplete: "off" });
  const reason = h("input", { type: "text", id: "corr-reason", maxlength: "2000", autocomplete: "off",
                              placeholder: "ex. relu sur le document original" });
  const help = h("div", { class: "help" });
  const button = h("button", { type: "submit", class: "primary" }, "Enregistrer la correction");
  const sync = () => {
    const [, , key, hint] = CORRECTABLE.find((c) => c[0] === select.value);
    help.textContent = `Valeur actuelle : ${saved[key] ?? "(vide)"} · format : ${hint}`;
  };
  select.addEventListener("change", sync);
  sync();
  const form = h("form", { class: "stack", id: "correction-form", novalidate: true },
    h("div", { class: "field" }, h("label", { for: "corr-field" }, "Champ à corriger"), select, help),
    h("div", { class: "field" }, h("label", { for: "corr-value" }, "Nouvelle valeur"), value),
    h("div", { class: "field" }, h("label", { for: "corr-reason" }, "Motif (obligatoire, conservé dans l'historique)"), reason),
    h("div", { class: "actions" }, button));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const [field, label, key] = CORRECTABLE.find((c) => c[0] === select.value);
    if (!reason.value.trim()) { toast("warn", "Motif requis", "Indiquez pourquoi ce champ est corrigé."); reason.focus(); return; }
    if (!value.value.trim()) { toast("warn", "Valeur requise", "Saisissez la nouvelle valeur."); value.focus(); return; }
    const payload = { field_name: field, new_value: value.value.trim(), reason: reason.value.trim() };
    if (saved[key]) payload.expected_value = String(saved[key]);  // refuse l'écrasement d'une modification concurrente
    button.disabled = true;
    button.textContent = "Enregistrement…";
    try {
      const result = await api.correctInvoice(saved.invoice_id, payload);
      toast(result.changed ? "ok" : "info", result.changed ? "Correction enregistrée" : "Aucun changement",
        result.changed ? `${label} corrigé. La facture reste en attente : ce n'est pas une approbation.` : "La valeur était déjà celle-ci.");
      onDone();
    } catch (error) {
      toast("bad", `Correction refusée (HTTP ${error.status})`,
        error.status === 404 ? "Correction indisponible : l'API doit être lancée en mode local avec les corrections activées."
          : error.status === 409 ? "La valeur a changé entre-temps ou la facture est déjà décidée : rechargez la page."
            : error.message);
      button.disabled = false;
      button.textContent = "Enregistrer la correction";
    }
  });
  return h("details", { class: "evidence", open: Boolean(saved.requires_review) },
    h("summary", {}, "Corriger un champ (revue humaine)"), form);
}

function savedFieldsPanel(saved, analyse, onCorrected) {
  if (!saved) {
    return h("div", { class: "stack" },
      alert("mute", "Aucune analyse enregistrée",
        "Les champs ci-contre sont une lecture : rien n'est encore enregistré pour cette facture."),
      h("div", { class: "actions" }, analyse),
      h("div", { class: "small muted" },
        "« Analyser et enregistrer » écrit les champs en base avec le statut de décision « en attente ». Ce n'est pas une approbation."));
  }
  return h("div", { class: "stack" },
    kv([
      ["Facture enregistrée", `n°${saved.invoice_id}`],
      ["Numéro de facture", read(saved.invoice_number)],
      ["Date de facture", saved.invoice_date ? isoDate(saved.invoice_date) : read(null)],
      ["Fournisseur", read(saved.supplier)],
      ["Client", read(saved.customer)],
      ["Total HT", money(saved.subtotal_ht, saved.currency)],
      ["TVA", money(saved.vat_amount, saved.currency)],
      ["Total TTC", money(saved.total_ttc, saved.currency)],
      ["Révision", reviewBadge(saved.requires_review)],
      ["Décision financière", validationBadge(saved.validation_status)],
    ]),
    saved.requires_review ? alert("warn", "Revue humaine requise",
      "Des champs sont manquants ou douteux : corrigez-les ci-dessous avant tout usage. Aucune décision financière n'est prise automatiquement.") : null,
    correctionForm(saved, onCorrected),
    h("div", { class: "small muted" }, "Valeurs enregistrées, éventuellement corrigées par un humain : elles priment sur toute nouvelle lecture."));
}

function invoiceLinesTable(lines, currency) {
  return table([
    { label: "N°", num: true, render: (l) => String(l.line_number) },
    { label: "Référence", mono: true, render: (l) => text(l.reference) },
    { label: "Désignation", render: (l) => text(l.description) },
    { label: "Qté", num: true, render: (l) => quantity(l.quantity) },
    { label: "Unité", render: (l) => text(l.unit) },
    { label: "PU HT", num: true, render: (l) => money(l.unit_price, l.currency || currency) },
    { label: "Remise", num: true, render: (l) => (l.discount_percent ? `${decimal(l.discount_percent)} %` : "—") },
    { label: "Montant HT", num: true, render: (l) => money(l.line_total, l.currency || currency) },
    { label: "Arithmétique", render: arithmetic },
    { label: "Confiance", render: (l) => confidenceBadge(l.confidence) },
    { label: "Signalements", render: issues },
    { label: "Source", render: (l) => evidence("Voir", sourceBlock(l.source)) },
  ], lines, { emptyText: "Aucune ligne extraite." });
}

function lineItemsPanel(data) {
  const x = data.extraction || {};
  const t = x.totals || {};
  return h("div", { class: "stack" },
    h("div", { class: "actions" }, extractionBadge(x.status), reviewBadge(x.requires_review),
      badge("outline", `Méthode ${text(x.method)} · ${text(x.version)}`),
      badge("outline", `Format ${text(x.number_format)} · devise ${text(x.currency)}`)),
    abstention(x),
    warnings(x.warnings),
    invoiceLinesTable(x.lines || [], x.currency),
    x.totals ? kv([
      ["Somme des lignes (calculée)", money(t.lines_subtotal_calculated, x.currency)],
      ["Total HT (document)", money(t.document_subtotal_ht, x.currency)],
      ["TVA (document)", money(t.document_vat_amount, x.currency)],
      ["Total TTC (document)", money(t.document_total_ttc, x.currency)],
      ["Ventilation TVA (document)", (t.vat_breakdown_document || []).length
        ? t.vat_breakdown_document.map((v) => `${decimal(v.rate)} % : ${money(v.amount, x.currency)}`).join(" · ") : "—"],
    ]) : null,
    extractionChecks(x.checks));
}

function savedLinesPanel(saved, analysed, saveButton, currency) {
  if (!saved) {
    return h("div", { class: "stack" },
      alert("mute", "Aucune ligne enregistrée",
        analysed ? "Les lignes extraites peuvent être enregistrées après contrôle automatique (somme = total HT enregistré)."
          : "Enregistrez d'abord l'analyse financière de la facture : les lignes sont contrôlées contre son total HT."),
      h("div", { class: "actions" }, saveButton));
  }
  return h("div", { class: "stack" },
    h("div", { class: "actions" }, savedLinesBadge(saved), validationBadge(saved.validation_status),
      reviewBadge(saved.invoice_requires_review),
      badge(saved.invoice_subtotal_check === "ok" ? "ok" : "warn",
        `Somme des lignes ${money(saved.lines_subtotal, currency)} / total HT ${money(saved.invoice_subtotal_ht, currency)}`)),
    saved.notice ? alert("info", null, saved.notice) : null,
    table([
      { label: "N°", num: true, render: (l) => String(l.line_number) },
      { label: "Référence", mono: true, render: (l) => text(l.reference) },
      { label: "Désignation", render: (l) => text(l.description) },
      { label: "Qté", num: true, render: (l) => quantity(l.quantity) },
      { label: "Unité", render: (l) => text(l.unit) },
      { label: "PU HT", num: true, render: (l) => money(l.unit_price, currency) },
      { label: "Montant HT", num: true, render: (l) => money(l.line_total, currency) },
      { label: "Confiance", render: (l) => confidenceBadge(l.confidence) },
      { label: "Version", render: (l) => text(l.extraction_version) },
      { label: "Source", render: (l) => evidence("Voir", sourceBlock(l.source)) },
    ], saved.lines || []));
}

function stepsPanel(state) {
  const step = (k, value, note) => h("div", { class: "step" }, h("div", { class: "k" }, k), value,
    note ? h("div", { class: "note" }, note) : null);
  const pending = h("span", { class: "muted small" }, "…");
  return h("div", { class: "steps" },
    step("1 · Document", badge("ok", "Importé")),
    step("2 · Extraction des lignes", state.extraction === undefined ? pending : extractionBadge(state.extraction),
      "Recalculée à chaque ouverture"),
    step("3 · Analyse financière", state.fields === undefined ? pending : savedFieldsBadge(state.fields)),
    step("4 · Lignes enregistrées", state.lines === undefined ? pending : savedLinesBadge(state.lines)),
    step("5 · Décision financière", state.fields === undefined ? pending
      : state.fields ? validationBadge(state.fields.validation_status) : badge("outline", "Sans objet avant analyse"),
    "Uniquement par décision humaine"));
}

function invoiceSections(ctx, doc) {
  const state = {};
  const stepsZone = h("div", {}, stepsPanel(state));
  const refreshSteps = () => stepsZone.replaceChildren(stepsPanel(state));

  const fields = section(() => api.fields(doc.id), fieldsPanel);
  const linesLoader = async () => {
    try {
      return await api.lineItems(doc.id);
    } catch (error) {
      if (error instanceof ApiError && error.status === 415) return { unsupported: error.message };
      throw error;
    }
  };
  const lineItems = section(linesLoader, (data) => {
    if (data.unsupported) {
      state.extraction = "abstained";
      state.unsupported = true;
      refreshSteps();
      if (savedLines && state.lines === null) savedLines.run();
      return alert("info", "Lignes non extraites pour ce format",
        "L'extraction des lignes ne traite que les PDF à texte natif. Pour une image ou un scan, seuls les champs de la facture sont lus ; les lignes ne sont pas devinées.");
    }
    state.extraction = data.extraction && data.extraction.status;
    refreshSteps();
    return lineItemsPanel(data);
  });

  let savedLines;
  const analyse = () => {
    const button = h("button", { type: "button", class: "primary" }, "Analyser et enregistrer les champs");
    button.addEventListener("click", async () => {
      button.disabled = true;
      button.textContent = "Analyse en cours… (une image peut prendre jusqu'à une minute)";
      try {
        const result = await api.analyzeAndSave(doc.id);
        toast("ok", "Analyse enregistrée", `Facture n°${result.invoice_id} · décision : en attente.`);
        savedFields.run();
        savedLines.run();
      } catch (error) {
        toast("bad", "Analyse refusée", error.message);
        button.disabled = false;
        button.textContent = "Analyser et enregistrer les champs";
      }
    });
    return button;
  };
  const savedFields = section(() => api.savedFields(doc.id), (saved) => {
    const changed = state.fields !== undefined && Boolean(state.fields) !== Boolean(saved);
    state.fields = saved;
    refreshSteps();
    // Le bouton d'enregistrement des lignes dépend de l'analyse : on le recalcule si elle vient d'arriver.
    if (savedLines && state.lines === null && (changed || saved)) savedLines.run();
    return savedFieldsPanel(saved, analyse(), () => { savedFields.run(); savedLines && savedLines.run(); });
  });

  const saveButton = () => {
    const button = h("button", { type: "button", class: "primary", disabled: !state.fields || state.unsupported,
                                 title: state.unsupported ? "Lignes non extraites pour une image ou un scan." : null },
      "Enregistrer les lignes extraites");
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const result = await api.saveLines(doc.id);
        if (result.body.status === "already_saved") toast("info", "Déjà enregistrées", "Aucune ligne ajoutée (opération idempotente).");
        else toast("ok", "Lignes enregistrées", `${result.body.line_count} ligne(s) · ce n'est pas une approbation.`);
        savedLines.run();
      } catch (error) {
        const reasons = error instanceof ApiError && error.body && error.body.detail && error.body.detail.reasons;
        toast("bad", `Enregistrement refusé (HTTP ${error.status})`,
          reasons && reasons.length ? `${error.message} ${reasons.join(" ; ")}` : error.message);
        button.disabled = false;
      }
    });
    return button;
  };
  savedLines = section(() => api.savedLines(doc.id), (saved) => {
    state.lines = saved;
    refreshSteps();
    return savedLinesPanel(saved, Boolean(state.fields), saveButton(), state.fields && state.fields.currency);
  });

  return [
    panel("Parcours de la facture", { flush: true }, stepsZone),
    h("div", { class: "grid2" },
      panel("Champs lus dans le document", { sub: "lecture, non enregistrée" }, fields.zone),
      panel("Données financières enregistrées", {}, savedFields.zone)),
    panel("Lignes d'articles extraites", { sub: "prévisualisation A1, non enregistrée" }, lineItems.zone),
    panel("Lignes enregistrées", { sub: "A2" }, savedLines.zone),
  ];
}

// --- Bon de commande / bon de livraison --------------------------------------------------------------------

function procurementPanel(data) {
  const x = data.extraction || {};
  const order = x.document_type === "purchase_order";
  const refs = x.related_references || {};
  const columns = order ? [
    { label: "N°", num: true, render: (l) => String(l.line_number) },
    { label: "Référence", mono: true, render: (l) => text(l.reference) },
    { label: "Désignation", render: (l) => text(l.description) },
    { label: "Qté commandée", num: true, render: (l) => quantity(l.ordered_quantity) },
    { label: "Unité", render: (l) => text(l.unit) },
    { label: "PU HT", num: true, render: (l) => money(l.unit_price, x.currency) },
    { label: "Remise", num: true, render: (l) => (l.discount_percent ? `${decimal(l.discount_percent)} %` : "—") },
    { label: "Montant HT", num: true, render: (l) => money(l.line_total, x.currency) },
    { label: "Arithmétique", render: arithmetic },
  ] : [
    { label: "N°", num: true, render: (l) => String(l.line_number) },
    { label: "Référence", mono: true, render: (l) => text(l.reference) },
    { label: "Désignation", render: (l) => text(l.description) },
    { label: "Livrée", num: true, render: (l) => quantity(l.delivered_quantity) },
    { label: "Commandée", num: true, render: (l) => quantity(l.ordered_quantity) },
    { label: "Reliquat", num: true, render: (l) => quantity(l.backorder_quantity) },
    { label: "Unité", render: (l) => text(l.unit) },
    { label: "Reliquat déclaré", render: (l) => checkBadge(l.checks && l.checks.backorder) },
    { label: "Surlivraison", render: (l) => (l.checks && l.checks.over_delivery ? badge("warn", "Oui") : badge("outline", "Non")) },
  ];
  columns.push({ label: "Confiance", render: (l) => confidenceBadge(l.confidence) },
    { label: "Signalements", render: issues },
    { label: "Source", render: (l) => evidence("Voir", sourceBlock(l.source)) });
  const t = x.totals;
  return h("div", { class: "stack" },
    h("div", { class: "actions" }, extractionBadge(x.status), reviewBadge(x.requires_review),
      badge("outline", `Méthode ${text(x.method)} · ${text(x.version)}`)),
    abstention(x),
    kv([
      [order ? "Numéro de commande" : "Numéro de livraison", text(x.document_number)],
      ["Date", isoDate(x.document_date)],
      order ? null : ["Commande référencée", text(x.purchase_order_reference)],
      ["Facture référencée", text(refs.invoice)],
      order ? ["Livraison référencée", text(refs.delivery_note)] : null,
      ["Devise", text(x.currency)],
      ["Langue · format", `${text(x.language)} · ${text(x.number_format)}`],
    ]),
    warnings(x.warnings),
    table(columns, x.lines || [], { emptyText: "Aucune ligne extraite." }),
    t ? kv([
      ["Somme des lignes (calculée)", money(t.lines_subtotal_calculated, x.currency)],
      ["Total HT (document)", money(t.document_subtotal_ht, x.currency)],
      ["Total TTC (document)", money(t.document_total_ttc, x.currency)],
    ]) : null,
    extractionChecks(x.checks));
}

// --- Vue ---------------------------------------------------------------------------------------------------

export async function documentView(ctx, id) {
  const head = h("div", {}, loading("Chargement du document…"));
  ctx.main.append(head);
  let doc;
  try {
    doc = await api.document(id);
  } catch (error) {
    head.replaceChildren(error.status === 404
      ? alert("warn", "Document introuvable", `Aucun document n°${id}.`, h("div", {}, h("a", { href: "#/tableau" }, "Retour au tableau de bord")))
      : errorBox(error, ctx.rerender));
    return;
  }
  if (!ctx.alive()) return;

  const pdfZone = h("div");
  let objectUrl = null;
  const pdfButton = h("button", { type: "button" }, "Afficher le document");
  pdfButton.addEventListener("click", async () => {
    if (objectUrl) {  // masquer
      pdfZone.replaceChildren();
      URL.revokeObjectURL(objectUrl);
      objectUrl = null;
      pdfButton.textContent = "Afficher le document";
      return;
    }
    pdfZone.replaceChildren(loading("Téléchargement du document…"));
    try {
      const blob = await api.download(doc.id);
      objectUrl = URL.createObjectURL(blob);
      pdfZone.replaceChildren(panel("Document original", { sub: doc.filename },
        blob.type === "application/pdf"
          ? h("iframe", { class: "pdfview", src: objectUrl, title: "Document original" })
          : h("img", { src: objectUrl, alt: "Document original", class: "pdfview" })));
      pdfButton.textContent = "Masquer le document";
    } catch (error) {
      pdfZone.replaceChildren(errorBox(error));
    }
  });

  const isInvoice = doc.document_type === "invoice";
  head.replaceChildren(pageHead(`${typeLabel(doc.document_type)} — document n°${doc.id}`,
    importedName(doc.id) ? `Fichier importé : ${importedName(doc.id)}` : null, {
      crumbs: [h("a", { href: "#/tableau" }, "Tableau de bord"), " / ", `Document n°${doc.id}`],
      actions: [pdfButton, isInvoice ? h("a", { class: "button primary", href: `#/rapprochement?facture=${doc.id}` },
        "Constituer un dossier avec cette facture") : null],
    }),
  panel("Document", {}, kv([
    ["Type", typeLabel(doc.document_type)],
    ["Libellé fournisseur (saisi à l'import)", text(doc.supplier)],
    ["Importé le", dateTime(doc.created_at)],
    ["Statut d'import", doc.status === "registered" ? badge("ok", "Importé") : badge("mute", text(doc.status))],
    ["Fichier stocké", h("span", { class: "mono" }, doc.filename)],
  ])), pdfZone);

  if (isInvoice) {
    ctx.main.append(...invoiceSections(ctx, doc));
  } else if (doc.document_type === "purchase_order" || doc.document_type === "delivery_note") {
    const proc = section(() => api.procurementLines(doc.id), procurementPanel);
    ctx.main.append(panel("Extraction structurée", { sub: "prévisualisation B1, non enregistrée" }, proc.zone));
  } else {
    ctx.main.append(alert("warn", "Type de document non pris en charge par l'interface", text(doc.document_type)));
  }
}
