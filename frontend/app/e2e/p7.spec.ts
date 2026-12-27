import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// P7.B32 — parcours « texte, preuves et provenance » sur une pile isolée préparée par scripts/p7/prepare_e2e.py :
//   VERIFLOW_P7=<sortie.json> npx playwright test --project=p7
interface Setup { base_url: string; accounts: Record<string, { username: string; password: string }>; documents: { scan: number; pages: number; lines: number; gap: number; historical?: number } }
const setup = (): Setup => JSON.parse(readFileSync(process.env.VERIFLOW_P7!, "utf-8")) as Setup;
const shot = (page: Page, name: string) => page.screenshot({ path: `${process.env.VERIFLOW_P7_SHOTS ?? "test-results"}/${name}.png` });

test.describe.configure({ mode: "serial" });

async function login(page: Page, role: "operator" | "validator" | "auditor") {
  const s = setup();
  await page.goto(`${s.base_url}/`);
  await page.getByLabel("Identifiant").fill(s.accounts[role]!.username);
  await page.getByLabel("Mot de passe").fill(s.accounts[role]!.password);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByTestId("whoami")).toBeVisible();
}
const open = (page: Page, id: number) => page.goto(`${setup().base_url}/documents/${id}`);
const textTab = (page: Page) => page.getByRole("tab", { name: "Texte et provenance" }).click();
const csrf = async (page: Page) => ({ "X-CSRF-Token": (await page.context().cookies()).find((c) => c.name === "vfx_csrf")?.value ?? "" });
const provenance = async (page: Page, id: number) => (await page.context().request.get(`${setup().base_url}/api/v1/documents/${id}/text-provenance`)).json();

/** Position du surlignage en proportions de la page affichée. */
async function highlightRatios(page: Page) {
  const canvas = (await page.getByRole("img", { name: /Aperçu du document/ }).boundingBox())!;
  const marks = await page.getByTestId("highlight").all();
  const box = (await marks[marks.length - 1]!.boundingBox())!;
  return [(box.x - canvas.x) / canvas.width, (box.y - canvas.y) / canvas.height, (box.x + box.width - canvas.x) / canvas.width, (box.y + box.height - canvas.y) / canvas.height];
}
const close = (a: number[], b: number[]) => a.forEach((v, i) => expect(Math.abs(v - b[i]!)).toBeLessThan(0.012));

test("onglet texte et provenance : contenu, métadonnées, durées, persistance, aucun nouvel OCR", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => { if (/\/(fields|extract|ocr|reextract|analyze-and-save)(\?|$)/.test(r.url())) calls.push(r.url()); });
  await login(page, "operator");
  const id = setup().documents.scan;
  await open(page, id);
  const before = await provenance(page, id);
  await textTab(page);
  await expect(page.getByTestId("raw-text")).toContainText("Total TTC");
  await expect(page.getByRole("region", { name: "Métadonnées d'extraction" })).toContainText("Empreinte du document");
  await expect(page.getByTestId("run-duration")).not.toHaveText("non mesurée");
  await expect(page.getByRole("region", { name: "Provenance par page" })).toContainText("tesseract");
  await expect(page.getByRole("region", { name: "Mots reconnus" })).toContainText("score min.");
  await shot(page, "p7-01-texte-provenance");
  await page.reload();
  await textTab(page);
  await expect(page.getByTestId("raw-text")).toContainText("Total TTC");
  expect((await provenance(page, id)).history).toEqual(before.history);
  expect(calls, "aucune route d'extraction appelée à la consultation").toEqual([]);
});

test("copie et export TXT UTF-8 du texte brut et normalisé", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: setup().base_url });
  await login(page, "operator");
  await open(page, setup().documents.scan);
  await textTab(page);
  await page.getByRole("button", { name: "Copier" }).click();
  await expect(page.getByText("Texte copié")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("Total TTC");
  for (const variant of ["raw", "normalized"]) {
    await page.getByLabel("Variante du texte").selectOption(variant);
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Exporter en TXT" }).click()]);
    expect(download.suggestedFilename()).toContain(`${variant}.txt`);
    const content = readFileSync(await download.path(), "utf-8");
    expect(content).toContain("Numéro de facture");
  }
});

test("états de chargement, de traitement et d'erreur : un échec n'est pas une extraction vide", async ({ page }) => {
  await login(page, "operator");
  const url = /text-provenance(\?|$)/;
  await page.route(url, async (route) => { await new Promise((r) => setTimeout(r, 6000)); await route.continue(); });
  await open(page, setup().documents.scan);
  await textTab(page);
  await expect(page.getByTestId("provenance-loading")).toBeVisible();
  await expect(page.getByTestId("raw-text")).toBeVisible();
  await page.unroute(url);
  await page.route(url, (route) => route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"panne simulée"}' }));
  await page.reload();
  await textTab(page);
  await expect(page.getByText("Texte et provenance indisponibles")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("raw-text")).toHaveCount(0);
  await shot(page, "p7-02-erreur");
  await page.unroute(url);
  // états renvoyés par l'API, simulés pour être observables
  for (const [state, title] of [["processing", "Traitement en cours"], ["failed", "Échec de l'extraction"], ["empty", "Aucun texte"]] as const) {
    await page.route(url, (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ document_id: setup().documents.scan, state, message: `état ${state}`, history: [], fields: [], run: null }) }));
    await page.reload();
    await textTab(page);
    await expect(page.getByText(title, { exact: true })).toBeVisible();
    await page.unroute(url);
  }
});

test("surlignage : bonne page, précis après zoom, rotation et redimensionnement ; visualiseur ajusté", async ({ page }) => {
  await login(page, "operator");
  const id = setup().documents.scan;
  await open(page, id);
  const total = (await provenance(page, id)).fields.find((f: { name: string }) => f.name === "total_ttc");
  const expected: number[] = total.evidence.value_area;
  await page.getByRole("button", { name: "Voir Total TTC sur le document" }).click();
  await expect(page.getByTestId("highlight")).toHaveCount(2);
  close(await highlightRatios(page), expected);
  await shot(page, "p7-03-surlignage");
  await page.getByRole("button", { name: "Zoom avant" }).click();
  await page.getByRole("button", { name: "Zoom avant" }).click();
  await expect(page.getByTestId("zoom-indicator")).toHaveText("140 %");
  close(await highlightRatios(page), expected);
  await page.getByRole("button", { name: /réinitialiser le zoom/ }).click();
  await page.getByRole("button", { name: "Pivoter à droite" }).click();
  const [x0, y0, x1, y1] = expected as [number, number, number, number];
  await expect.poll(async () => Math.abs((await highlightRatios(page))[0]! - (1 - y1))).toBeLessThan(0.012);
  close(await highlightRatios(page), [1 - y1, x0, 1 - y0, x1]);
  await shot(page, "p7-04-rotation");
  await page.getByRole("button", { name: "Pivoter à gauche" }).click();
  for (const width of [1600, 1024, 700]) {
    await page.setViewportSize({ width, height: 900 });
    const zone = page.getByRole("region", { name: /Zone d'aperçu/ });
    await expect.poll(async () => {
      const [canvas, area] = [await page.getByRole("img", { name: /Aperçu du document/ }).boundingBox(), await zone.boundingBox()];
      return area!.width - canvas!.width;
    }, { message: `ajusté à la largeur (${width}px)` }).toBeLessThan(60);
    expect((await page.getByRole("img", { name: /Aperçu du document/ }).boundingBox())!.width).toBeLessThanOrEqual((await zone.boundingBox())!.width);
    close(await highlightRatios(page), expected);
  }
  await shot(page, "p7-05-etroit");
});

test("surlignage multipage : la visionneuse change de page", async ({ page }) => {
  await login(page, "operator");
  const id = setup().documents.pages;
  await open(page, id);
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 1/2");
  await page.getByRole("button", { name: "Voir Total TTC sur le document" }).click();
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 2/2");
  const total = (await provenance(page, id)).fields.find((f: { name: string }) => f.name === "total_ttc");
  await expect(page.getByTestId("highlight")).toHaveCount(2);
  close(await highlightRatios(page), total.evidence.value_area);
  await shot(page, "p7-06-page-2");
  await page.getByRole("button", { name: "Page précédente" }).click();
  await expect(page.getByTestId("highlight")).toHaveCount(0);
  await page.getByRole("button", { name: "Voir N° de facture sur le document" }).click();
  await expect(page.getByTestId("highlight")).toHaveCount(2);
});

test("réextraction avec moteur alternatif : la correction humaine et la facture sont protégées", async ({ page }) => {
  test.setTimeout(600_000);
  await login(page, "operator");
  const s = setup();
  const id = s.documents.scan;
  const api = page.context().request;
  const invoice = async () => ((await (await api.get(`${s.base_url}/api/v1/invoices?limit=5000`)).json()).invoices as { invoice_id: number; document_id: number; fields: Record<string, string> }[]).find((i) => i.document_id === id)!;
  const current = await invoice();
  const patch = await api.patch(`${s.base_url}/api/v1/invoices/${current.invoice_id}/correct`, { headers: await csrf(page), data: { field_name: "customer_name", new_value: "Client relu au parcours", reason: "parcours P7", expected_value: current.fields.customer } });
  expect(patch.status()).toBe(200);
  await open(page, id);
  await expect(page.getByTestId("field-customer")).toContainText("Corrigé manuellement");
  await shot(page, "p7-07-corrige");
  await textTab(page);
  const reference = await provenance(page, id);
  await page.getByRole("button", { name: "EasyOCR", exact: true }).click();
  await expect(page.getByText("Réextraction (essai, facture inchangée)")).toBeVisible({ timeout: 540_000 });
  await expect(page.getByRole("region", { name: "Provenance par page" })).toContainText("easyocr", { timeout: 540_000 });
  await shot(page, "p7-08-reextraction");
  const after = await provenance(page, id);
  expect(after.run.id).toBe(reference.run.id);
  expect(after.history).toHaveLength(reference.history.length + 1);
  expect((await invoice()).fields.customer).toBe("Client relu au parcours");
  const again = await api.post(`${s.base_url}/api/v1/documents/${id}/analyze-and-save`, { headers: await csrf(page) });
  expect(again.status()).toBe(409);
});

test("permissions : l'auditeur lit et exporte sans réextraire ; l'anonyme est refusé", async ({ page, playwright }) => {
  const s = setup();
  await login(page, "auditor");
  await open(page, s.documents.scan);
  await textTab(page);
  await expect(page.getByTestId("raw-text")).toContainText("Total TTC");
  await expect(page.getByRole("region", { name: "Réextraction" })).toHaveCount(0);
  const api = page.context().request;
  const base = `${s.base_url}/api/v1/documents/${s.documents.scan}`;
  expect((await api.get(`${base}/text-provenance/export`)).status()).toBe(200);
  expect((await api.post(`${base}/reextract?engine=tesseract`, { headers: await csrf(page) })).status()).toBe(403);
  const anonymous = await playwright.request.newContext();
  for (const path of ["/text-provenance", "/text-provenance/export"]) expect((await anonymous.get(base + path)).status()).toBe(401);
  await anonymous.dispose();
});

test("extraction historique : texte conservé, métadonnées et zones déclarées indisponibles", async ({ page }) => {
  test.skip(!setup().documents.historical, "aucun document antérieur à la migration");
  await login(page, "operator");
  await open(page, setup().documents.historical!);
  await expect(page.getByTestId("field-total_ttc")).toContainText("Zone de preuve indisponible");
  await textTab(page);
  await expect(page.getByText("Extraction antérieure à l'enregistrement des métadonnées")).toBeVisible();
  await expect(page.getByTestId("raw-text")).not.toHaveText("(aucun texte)");
  await expect(page.getByTestId("run-duration")).toHaveText("non mesurée");
  await shot(page, "p7-09-historique");
});

test("revue des lignes : correction motivée, contrôles, validation par un autre rôle, historique", async ({ page, browser }) => {
  const id = setup().documents.lines;
  await login(page, "operator");
  await open(page, id);
  await page.getByRole("tab", { name: "Lignes" }).click();
  await page.getByRole("button", { name: "Ouvrir la revue des lignes" }).click();
  const review = page.getByRole("region", { name: "Revue des lignes" });
  await expect(review.getByText("Rapprochement : bloqué")).toBeVisible();
  await page.getByLabel("Motif de la modification").fill("relu sur la pièce");
  await page.getByLabel("Qté ligne 1").fill("12");
  await page.getByTestId("review-line-1").getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByTestId("review-line-1")).toContainText("lu : 10");
  await expect(review).toContainText("quantité × prix");
  await page.getByLabel("Qté ligne 1").fill("10");
  await page.getByTestId("review-line-1").getByRole("button", { name: "Enregistrer" }).click();
  await page.getByLabel("Désignation ligne 2").fill("Ecrou inox M8");
  await page.getByTestId("review-line-2").getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByTestId("review-line-2")).toContainText("lu : Ecrou M8");
  await expect(page.getByRole("button", { name: "Valider les lignes" })).toHaveCount(0);
  await page.getByRole("button", { name: "Voir la ligne 1 sur le document" }).click();
  await expect(page.getByTestId("highlight").first()).toBeVisible();
  await shot(page, "p7-10-revue-operateur");
  const other = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: "fr-FR" });
  await login(other, "validator");
  await open(other, id);
  await other.getByRole("tab", { name: "Lignes" }).click();
  await other.getByRole("button", { name: "Valider les lignes" }).click();
  await expect(other.getByRole("region", { name: "Revue des lignes" }).getByText("Rapprochement : admissible")).toBeVisible();
  await other.getByText(/^Historique/).click();
  await expect(other.getByTestId("review-history")).toContainText("validation");
  await shot(other, "p7-11-revue-validee");
  await other.close();
});

test("import multifournisseur : un fournisseur par fichier et progression d'ensemble", async ({ page }) => {
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  const file = (name: string) => ({ name, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.4\n${name}\n%%EOF`) });
  await page.getByTestId("file-input").setInputFiles([file(`multi-a-${stamp}.pdf`), file(`multi-b-${stamp}.pdf`)]);
  await page.getByLabel(`Émetteur propre à multi-a-${stamp}.pdf`).fill("Fournisseur Alpha");
  await page.getByLabel(`Émetteur propre à multi-b-${stamp}.pdf`).fill("Fournisseur Beta");
  await page.getByRole("button", { name: /Importer/ }).last().click();
  await expect(page.getByTestId("import-progress")).toContainText("sur 2 lot(s)", { timeout: 60_000 });
  await shot(page, "p7-12-multifournisseur");
});

test("lot mixte, mention d'extraction par fichier et tri de la liste", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  // Deux PDF natifs minimaux et distincts : une facture incomplète (à revoir) et un bon de commande.
  const pdf = (text: string) => {
    const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
      "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
      `<< /Length ${text.length + 40} >>\nstream\nBT /F1 12 Tf 60 780 Td (${text}) Tj ET\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
    let body = "%PDF-1.4\n";
    const offsets = objects.map((o, i) => { const at = body.length; body += `${i + 1} 0 obj\n${o}\nendobj\n`; return at; });
    const xref = body.length;
    body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
    return Buffer.from(body, "latin1");
  };
  const invoice = `mixte-facture-${stamp}.pdf`;
  const order = `mixte-commande-${stamp}.pdf`;
  await page.getByTestId("file-input").setInputFiles([
    { name: invoice, mimeType: "application/pdf", buffer: pdf(`Facture incomplete reference interne ${stamp} sans montant ni date`) },
    { name: order, mimeType: "application/pdf", buffer: pdf(`BON DE COMMANDE BC-${stamp} document de parcours pour un lot mixte`) },
  ]);
  await page.getByLabel("Fournisseur", { exact: true }).fill("Zulu Parcours");
  await page.getByLabel(`Nature de ${order}`).selectOption("purchase_order");
  await page.getByRole("button", { name: /Importer 2/ }).click();
  await expect(page.getByTestId("import-progress")).toContainText("2/2 fichier(s) traité(s) sur 2 lot(s)", { timeout: 90_000 });
  await page.goto(`${setup().base_url}/exports`);
  await page.getByRole("button", { name: "Afficher le détail du lot" }).nth(1).click();
  await page.getByRole("button", { name: "Afficher le détail du lot" }).first().click();
  await expect(page.getByText("Extraction à revoir").first()).toBeVisible();
  await page.goto(`${setup().base_url}/documents?sort=supplier`);
  const suppliers = await page.getByTestId("document-row").locator("td:nth-child(3)").allInnerTexts();
  expect(suppliers).toEqual([...suppliers].sort((a, b) => a.localeCompare(b, "fr")));
  await page.getByLabel("Tri").selectOption("oldest");
  const ids = (await page.getByTestId("document-row").locator("td:nth-child(1)").allInnerTexts()).map((t) => Number(t.slice(1)));
  expect(ids).toEqual([...ids].sort((a, b) => a - b));
  await shot(page, "p7-14-tri");
});

/** PDF natif minimal, contenu au choix (une ligne par entrée). */
function textPdf(rows: string[]) {
  const stream = rows.map((row, i) => `BT /F1 12 Tf 60 ${780 - 22 * i} Td (${row}) Tj ET`).join("\n");
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  let body = "%PDF-1.4\n";
  const offsets = objects.map((o, i) => { const at = body.length; body += `${i + 1} 0 obj\n${o}\nendobj\n`; return at; });
  const xref = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return Buffer.from(body, "latin1");
}

test("import : type et fournisseur proposés, doublon signalé, saisie de l'opérateur prioritaire", async ({ page }) => {
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  const file = { name: `propose-${stamp}.pdf`, mimeType: "application/pdf", buffer: textPdf(["BON DE COMMANDE", "Fournisseur : Depot Propose", `Reference BC-${stamp}`]) };
  await page.getByTestId("file-input").setInputFiles([file]);
  const hints = page.getByTestId("import-hints");
  await expect(hints).toContainText("type proposé : Bon de commande");
  await expect(hints).toContainText("fournisseur proposé : Depot Propose");
  await expect(page.getByRole("button", { name: /Importer 1/ })).toBeEnabled();
  await shot(page, "p7-15-propositions");
  await page.getByRole("button", { name: /Importer 1/ }).click();
  await expect(page.getByTestId("import-progress")).toContainText("1/1", { timeout: 90_000 });
  await page.getByTestId("file-input").setInputFiles([{ ...file, name: `copie-${stamp}.pdf` }]);
  await expect(page.getByTestId("import-hints")).toContainText("déjà importé (document #");
  await page.getByLabel("Fournisseur", { exact: true }).fill("Fournisseur Saisi");
  await expect(page.getByLabel(`Émetteur propre à copie-${stamp}.pdf`)).toHaveAttribute("placeholder", "Fournisseur Saisi");
});

test("fournisseur divergent, opérations groupées et correction de plusieurs champs", async ({ page }) => {
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  await page.getByTestId("file-input").setInputFiles([{ name: `ecart-${stamp}.pdf`, mimeType: "application/pdf", buffer: textPdf(["FACTURE", "Fournisseur : Comptoir Lu", `Numero de facture : EC-${stamp}`, "Date de facture : 14/03/2026", "Total HT : 120.00 EUR", "TVA (20 %) : 24.00 EUR", "Total TTC : 150.00 EUR"]) }]);
  await page.getByLabel("Fournisseur", { exact: true }).fill("Tout Autre Nom");
  await page.getByRole("button", { name: /Importer 1/ }).click();
  await expect(page.getByTestId("import-progress")).toContainText("1/1", { timeout: 90_000 });
  await page.goto(`${setup().base_url}/documents?q=EC-${stamp}`);
  const row = page.getByTestId("document-row");
  await expect(row).toContainText("Lu : Comptoir Lu");
  await row.getByRole("checkbox").check();
  await expect(page.getByTestId("bulk-bar")).toContainText("1 sélectionné");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Exporter la sélection (CSV)" }).click()]);
  expect(readFileSync(await download.path(), "utf-8")).toContain(`EC-${stamp}`);
  await shot(page, "p7-16-groupe");
  await row.getByRole("link", { name: "Ouvrir" }).click();
  await expect(page.getByText("Fournisseur saisi différent du fournisseur lu")).toBeVisible();
  await page.getByRole("tab", { name: "Texte et provenance" }).click();
  await expect(page.getByRole("heading", { name: /Texte extrait \(PDF natif\)/ })).toBeVisible();
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  await page.getByRole("button", { name: "Corriger plusieurs champs en une fois" }).click();
  await page.getByLabel("Groupé : Total TTC").fill("144.00");
  await page.getByLabel("Groupé : Client").fill("Atelier Corrigé");
  await page.getByLabel("Justification commune").fill("relu sur la pièce");
  await page.getByRole("button", { name: "Enregistrer 2 champ(s)" }).click();
  await expect(page.getByRole("list", { name: "Historique des corrections" })).toContainText("Atelier Corrigé");
  await expect(page.getByRole("list", { name: "Historique des corrections" })).toContainText("144.00");
  await shot(page, "p7-17-correction-groupee");
  await page.goto(`${setup().base_url}/documents?q=EC-${stamp}`);
  await page.getByTestId("document-row").getByRole("checkbox").check();
  await page.getByRole("button", { name: /Relancer l'analyse \(1\)/ }).click();
  await expect(page.getByTestId("bulk-report")).toContainText("refusée");
});

test("tableau des lignes en pleine largeur, sans champ tronqué", async ({ page }) => {
  await login(page, "operator");
  await open(page, setup().documents.lines);
  await page.getByRole("tab", { name: "Lignes" }).click();
  const table = page.getByRole("table", { name: "Lignes en revue" });
  await expect(table).toBeVisible();
  const overflow = await table.evaluate((t) => t.parentElement!.scrollWidth - t.parentElement!.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await expect(table).toBeInViewport();
  await shot(page, "p7-18-lignes-larges");
});

test("lots du serveur et relance des échecs (échec simulé dans le navigateur)", async ({ page }) => {
  await login(page, "operator");
  const id = "0f0f0f0f-1111-2222-3333-444444444444";
  const sent: string[] = [];
  await page.route(/\/api\/v1\/batches\?limit=/, (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ batches: [{ id, created_at: new Date().toISOString(), total: 1, label: "echec.pdf" }] }) }));
  await page.route(new RegExp(`/api/v1/batches/${id}$`), (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ id, status: "failed", total: 1, job_count: 1, created_at: new Date().toISOString(), counts: { queued: 0, running: 0, succeeded: 0, retry_scheduled: 0, failed: 1 } }) }));
  await page.route(new RegExp(`/api/v1/batches/${id}/retry`), (r) => { sent.push(r.request().postData() ?? ""); return r.fulfill({ contentType: "application/json", body: JSON.stringify({ requeued: [1] }) }); });
  await page.goto(`${setup().base_url}/exports`);
  await page.getByRole("button", { name: "Relancer les échecs du lot" }).click();
  await page.getByRole("button", { name: /Relancer tous les échecs/ }).click();
  await expect.poll(() => sent.length).toBe(2);
  await shot(page, "p7-19-relance");
});

test("écart financier : valeurs lues et rejetées, TTC calculé, preuve réelle, une seule alerte", async ({ page }) => {
  await login(page, "operator");
  await open(page, setup().documents.gap);
  const check = page.getByTestId("totals-check");
  for (const text of ["HT lu", "120,00", "TVA lue", "24,00", "TTC imprimé", "154,00", "TTC attendu", "144,00", "+10,00"])
    await expect(check).toContainText(text);
  const total = page.getByTestId("field-total_ttc");
  await expect(total).toContainText("Détecté mais invalide");
  await expect(total).toContainText("Non retenu");
  await expect(total).toContainText("Lu sur le document");
  await total.getByRole("button", { name: "Voir Total TTC sur le document" }).click();
  await expect(page.getByTestId("highlight")).toHaveCount(1);
  const data = await provenance(page, setup().documents.gap);
  expect(data.checks).toMatchObject({ total_ttc: "154.00", expected_total_ttc: "144.00", gap: "10.00" });
  await expect(page.getByText("Anomalies ouvertes").locator("xpath=..").getByRole("listitem").filter({ hasText: "Champ ambigu" })).toHaveCount(0);
  await shot(page, "doc-ecart");
});

test("fournisseur : saisi, lu et retenu distincts ; décision motivée, historisée et conservée", async ({ page }) => {
  await login(page, "operator");
  await open(page, setup().documents.gap);
  const panel = page.getByRole("region", { name: "Fournisseur de la facture" });
  await expect(panel).toContainText("Autre Fournisseur SA");
  await expect(panel).toContainText("Comptoir Parcours");
  await expect(panel.getByRole("button", { name: "Enregistrer la décision" })).toBeDisabled();
  await panel.getByRole("radio", { name: /Retenir la valeur lue/ }).check();
  await panel.getByLabel("Motif du choix du fournisseur").fill("Nom imprimé en tête du document");
  await panel.getByRole("button", { name: "Enregistrer la décision" }).click();
  await expect(panel).toContainText("Fournisseur confirmé par une personne");
  await page.reload();
  await expect(panel).toContainText("Fournisseur confirmé par une personne");
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  const history = page.getByRole("list", { name: "Historique des corrections" });
  await expect(history).toContainText("valeur confirmée");
  await expect(history).toContainText("Nom imprimé en tête du document");

  // effacer demande une confirmation : un refus ne change rien
  const form = page.getByRole("form", { name: "Corriger un champ" });
  await form.getByLabel("Champ").selectOption("invoice_number");
  const before = await form.getByTestId("current-value").innerText();
  await form.getByRole("checkbox").check();
  await form.getByLabel("Motif de la correction (obligatoire)").fill("essai d'effacement");
  let asked = "";
  page.once("dialog", (dialog) => { asked = dialog.message(); void dialog.dismiss(); });
  await form.getByRole("button", { name: "Enregistrer la correction" }).click();
  expect(asked).toContain("Effacer la valeur");
  await page.reload();
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  await expect(form.getByTestId("current-value")).toHaveText(before);
});

test("liste : filtres combinés et filtres reçus du tableau de bord", async ({ page }) => {
  await login(page, "operator");
  const day = new Date().toLocaleDateString("sv-SE");
  await page.goto(`${setup().base_url}/documents?currency=EUR&from=${day}&to=${day}&source=ocr&anomalies=1&supplier=Autre%20Fournisseur%20SA`);
  await expect(page.getByLabel("Devise")).toHaveValue("EUR");
  await expect(page.getByLabel("Source du texte")).toHaveValue("ocr");
  await expect(page.getByTestId("document-row").first()).toContainText("Autre Fournisseur SA");
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await page.goto(`${setup().base_url}/?currency=EUR&period=today`);
  const card = page.locator("section[aria-label='Indicateurs clés']").getByRole("link", { name: /À corriger/ });
  const count = Number(await card.locator("p").nth(1).innerText());
  await card.click();
  await expect(page).toHaveURL(/\/documents\?.*currency=EUR/);
  await expect(page).toHaveURL(new RegExp(`from=${day}`));
  await expect(page.getByText(`${count} document(s) · page`)).toBeVisible();
});

test("panneau d'import : aperçu, état par fichier, refus de sécurité expliqué puis suivi", async ({ page }) => {
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  const good = `apercu-${stamp}.pdf`, bad = `corrompu-${stamp}.pdf`;
  await page.getByTestId("file-input").setInputFiles([
    { name: good, mimeType: "application/pdf", buffer: textPdf(["FACTURE", "Fournisseur : Apercu Parcours", `Reference AP-${stamp}`]) },
    { name: bad, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.7 corrompu ${stamp}`) },
  ]);
  const list = page.getByRole("list", { name: "Fichiers sélectionnés" });
  const card = (name: string) => list.getByRole("listitem").filter({ hasText: name });
  await expect(card(good)).toContainText("Prêt");
  await expect(card(bad)).toContainText("Sera refusé");
  await expect.poll(() => card(good).locator("canvas").evaluate((c: HTMLCanvasElement) => c.width)).toBeGreaterThan(50);
  await page.getByLabel("Fournisseur", { exact: true }).fill("Apercu Parcours");
  await shot(page, "p7-19-import-apercus");
  await page.getByRole("button", { name: /Importer 2/ }).click();
  await expect(page.getByText("Fichiers écartés ou refusés")).toBeVisible();
  await expect(page.getByTestId("import-progress")).toContainText("1 refusé(s)", { timeout: 90_000 });
  await page.goto(`${setup().base_url}/exports`);
  await page.getByRole("button", { name: "Afficher le détail du lot" }).first().click();
  await expect(page.getByText("Refusé à la réception (sécurité ou format)").first()).toBeVisible();
  await shot(page, "p7-20-refus");
});

test("TVA par taux : bases, TVA imprimée et calculée, écart signalé sans correction", async ({ page }) => {
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const stamp = Date.now();
  await page.getByTestId("file-input").setInputFiles([{ name: `tva-${stamp}.pdf`, mimeType: "application/pdf", buffer: textPdf([
    "FACTURE", "Fournisseur : Comptoir Taux", `Numero de facture : TV-${stamp}`, "Date de facture : 14/03/2026", "Total HT : 1 500.00 EUR",
    "Base HT 20 % : 1 000.00 EUR", "TVA 20 % : 200.00 EUR", "Base HT 10 % : 500.00 EUR", "TVA 10 % : 60.00 EUR", "Total TVA : 260.00 EUR", "Total TTC : 1 760.00 EUR"]) }]);
  await page.getByLabel("Fournisseur", { exact: true }).fill("Comptoir Taux");
  await page.getByRole("button", { name: /Importer 1/ }).click();
  await expect(page.getByTestId("import-progress")).toContainText("1/1", { timeout: 90_000 });
  await page.goto(`${setup().base_url}/documents?q=TV-${stamp}`);
  await page.getByTestId("document-row").getByRole("link", { name: "Ouvrir" }).click();
  const table = page.getByRole("region", { name: "Ventilation de la TVA" });
  await expect(table.getByRole("row").filter({ hasText: "10 %" })).toContainText("Écart");
  await expect(table.getByRole("row").filter({ hasText: "10 %" })).toContainText("60,00");
  await expect(table.getByRole("row").filter({ hasText: "10 %" })).toContainText("50,00");
  await expect(table.getByRole("row").filter({ hasText: "20 %" })).toContainText("Conforme");
  await expect(page.getByTestId("field-vat_amount")).toContainText("260,00");
  await shot(page, "p7-21-tva");
});

test("liste : pagination, recherche et tri exécutés par le serveur ; sélection conservée d'une page à l'autre", async ({ page }) => {
  await login(page, "operator");
  const calls: URL[] = [];
  page.on("request", (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api/v1/")) calls.push(u); });
  await page.goto(`${setup().base_url}/documents?size=10`);
  await expect(page.getByTestId("document-row")).toHaveCount(10);
  const first = await page.getByTestId("document-row").first().locator("td:nth-child(2)").innerText();
  await page.getByRole("checkbox", { name: /Sélectionner le document/ }).first().check();
  await page.getByRole("button", { name: "Suivant" }).click();
  await expect(page.getByTestId("document-row").first().locator("td:nth-child(2)")).not.toHaveText(first);
  await page.getByRole("checkbox", { name: /Sélectionner le document/ }).first().check();
  await expect(page.getByText("2 sélectionné(s)")).toBeVisible();
  expect(calls.some((u) => u.pathname === "/api/v1/documents/search" && u.searchParams.get("page") === "2")).toBe(true);
  expect(calls.filter((u) => u.pathname === "/api/v1/invoices" || u.pathname === "/api/v1/documents/")).toEqual([]);
});


test("finition Documents : aucun vide sous l'import, historique repliable, TTC imprimé non validé, deux thèmes", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page, "operator");
  await page.goto(`${setup().base_url}/documents`);
  const total = page.getByTestId("treatments-done");
  await expect(page.getByTestId("treatments-failed")).toContainText(/[1-9]/);
  await expect(total).toContainText(/[1-9]/);
  await expect(page.getByRole("region", { name: "Historique des traitements" })).toHaveCount(0);

  const gapBelowImport = async () => {
    const panel = (await page.locator("div.grid.items-start").first().locator(":scope > *").first().boundingBox())!;
    const list = (await page.getByRole("region", { name: "Liste des documents" }).boundingBox())!;
    return list.y - (panel.y + panel.height);
  };
  expect(await gapBelowImport()).toBeLessThan(40);

  await page.getByRole("button", { name: "Afficher l'historique" }).click();
  const history = page.getByRole("region", { name: "Historique des traitements" });
  // les compteurs montent pendant le chargement des lots : on compare les deux valeurs au même instant
  await expect.poll(async () => (await history.getByTestId("batch-row").count()) - Number(await total.locator("p").first().innerText())).toBe(0);
  await history.getByLabel("Filtrer l'historique par fichier").fill("aucun-fichier-de-ce-nom");
  await expect(history).toContainText("Aucun lot dans cette catégorie");
  await history.getByLabel("Filtrer l'historique par fichier").fill("");
  await history.getByRole("button", { name: /^En échec/ }).click();
  await expect(history.getByRole("button", { name: /Relancer tous les échecs/ })).toBeVisible();
  await page.getByRole("button", { name: "Masquer l'historique" }).click();

  await page.getByLabel("Recherche", { exact: true }).fill(String(setup().documents.gap));
  const row = page.getByTestId("document-row").filter({ has: page.getByRole("link", { name: `#${setup().documents.gap}`, exact: true }) });
  await expect(row.getByTestId("unvalidated-total")).toContainText("154,00");
  await expect(row.getByTestId("unvalidated-total")).toContainText("Imprimé, incohérent");
  await page.getByRole("button", { name: "Réinitialiser" }).click();

  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${process.env.VERIFLOW_P7_SHOTS ?? "test-results"}/docui-${scheme}.png`, fullPage: true });
  }
  for (const width of [820, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(400);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  }
  await page.screenshot({ path: `${process.env.VERIFLOW_P7_SHOTS ?? "test-results"}/docui-mobile.png`, fullPage: true });
});

test("anomalie conservée après une correction, puis acceptée avec justification par le validateur", async ({ page }) => {
  await login(page, "operator");
  await open(page, setup().documents.gap);
  const panel = page.getByText("Anomalies ouvertes").locator("xpath=..");
  await expect(panel.getByRole("listitem").filter({ hasText: "HT + TVA" })).toHaveCount(1);  // après les corrections des parcours précédents
  await expect(page.getByRole("button", { name: "Accepter avec justification" })).toHaveCount(0);  // réservé au validateur

  await page.context().clearCookies();
  await login(page, "validator");
  await open(page, setup().documents.gap);
  await panel.getByRole("listitem").filter({ hasText: "HT + TVA" }).getByRole("button", { name: "Accepter avec justification" }).click();
  await expect(page.getByRole("button", { name: "Confirmer l'acceptation" })).toBeDisabled();
  await page.getByLabel("Justification (obligatoire)").fill("Écart confirmé avec le fournisseur, avoir attendu");
  await page.getByRole("button", { name: "Confirmer l'acceptation" }).click();
  const accepted = page.getByTestId("accepted-anomalies");
  await expect(accepted).toContainText("HT + TVA");
  await expect(accepted).toContainText("avoir attendu");
  await page.reload();
  await expect(accepted).toContainText("HT + TVA");
  const invoices = (await (await page.context().request.get(`${setup().base_url}/api/v1/invoices?limit=5000`)).json()).invoices as { document_id: number; open_anomalies: string[]; fields: { total_ttc: string | null } }[];
  const mine = invoices.find((i) => i.document_id === setup().documents.gap)!;
  expect(mine.open_anomalies.filter((m) => m.includes("HT + TVA"))).toEqual([]);
  expect(mine.fields.total_ttc).toBeNull();  // aucune valeur modifiée
  await accepted.scrollIntoViewIfNeeded();
  await shot(page, "docfix-acceptee");
});
