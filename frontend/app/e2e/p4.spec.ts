import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { mkdtemp, mkdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { apiJson, asRole, csrfHeaders, fixture, invoiceNumber, shot, waitBatchDone, watchConsole } from "./helpers";

interface Doc { id: number; document_type: string; supplier: string }
interface Export { invoices: { invoice_id: number; document_id: number; fields: Record<string, string | null>; validation: { status: string; human_corrections: unknown[] } }[] }

test.describe.configure({ mode: "serial" });

test("FINAL.GLOBAL : huit modules accessibles sur la copie isolée", async ({ browser }) => {
  const admin=await asRole(browser,'admin');
  try {
    const modules=[['/','Tableau de bord'],['/documents','Documents'],['/capture','Capture caméra et vidéo'],['/matching','Smart Matching'],['/anomalies','Centre des anomalies'],['/integrations',"Hub d'intégrations"],['/exports','Exports et suivi'],['/system','État du système']];
    for(const [route,title] of modules){
      await admin.page.goto(route);
      await expect(admin.page.getByRole('heading',{name:title,exact:true}).first()).toBeVisible();
    }
    for(const route of ['/health/ready','/dashboard/summary','/documents/search','/matching/runs','/anomalies','/connectors','/exports/history','/system/status']){
      const response=await admin.request.get('/api/v1'+route);
      expect(response.status(),route).toBe(200);
    }
    await admin.page.goto('/');
    await shot(admin.page,'FINAL-GLOBAL-dashboard');
  } finally {await admin.close();}
});

async function expectNoSeriousA11y(page: Page, label: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" ; ")}`), `Accessibilité (${label})`).toEqual([]);
}

test("coque : navigation, thème clair/sombre, indicateur d'API, accessibilité", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Tableau de bord" })).toBeVisible();
  for (const name of ["Tableau de bord", "Documents", "Capture caméra / vidéo", "Smart Matching", "Anomalies", "Intégrations", "Exports et suivi"]) {
    await expect(page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name })).toBeVisible();
  }
  await expect(page.getByText(/^API \d/)).toBeVisible();
  await expect(page.getByText("Mode local")).toBeVisible();
  const toggle = page.getByRole("button", { name: /changer de thème/ });
  await toggle.click(); // système -> clair
  await toggle.click(); // clair -> sombre
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.waitForTimeout(400);
  await shot(page, "01-dashboard-sombre");
  await expectNoSeriousA11y(page, "dashboard sombre");
  await toggle.click(); // sombre -> système
  await toggle.click(); // système -> clair
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.waitForTimeout(400);
  await expectNoSeriousA11y(page, "dashboard clair");
  await page.goto("/route-inconnue");
  await expect(page.getByText("Page introuvable")).toBeVisible();
  await console_.assertNone();
});

test("dashboard : KPI égaux aux données réelles de l'API", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  const docs = await apiJson<Doc[]>(request, "/api/v1/documents/");
  const exp = await apiJson<Export>(request, "/api/v1/invoices?limit=5000");
  await page.goto("/");
  const value = (label: string) => page.locator("section[aria-label='Indicateurs clés']").getByText(label, { exact: true }).locator("xpath=following-sibling::p[1]");
  await expect(value("Documents")).toHaveText(String(docs.length));
  await expect(value("Factures structurées")).toHaveText(String(exp.invoices.length));
  const pending = exp.invoices.filter((i) => i.validation.status === "pending").length;
  await expect(page.getByText(new RegExp(`${pending} en attente`))).toBeVisible();
  await expect(page.getByRole("heading", { name: "Documents importés par jour" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Connecteurs" })).toBeVisible();
  await shot(page, "02-dashboard");
  await console_.assertNone();
});

test("documents : recherche, filtres, import PDF, suivi du lot, viewer, téléchargement", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  await page.goto("/documents");
  await expect(page.getByTestId("document-row").first()).toBeVisible();
  const before = (await apiJson<Doc[]>(request, "/api/v1/documents/")).length;
  await page.getByLabel("Recherche").fill(process.env.VERIFLOW_DOC_FIXTURES ? readFileSync(fixture("search-number.txt"),"utf-8").trim() : "F2026P0002");
  await expect(page.getByTestId("document-row")).toHaveCount(1);
  await page.getByLabel("Recherche").fill("");
  await page.getByLabel("Type", { exact: true }).selectOption("purchase_order");
  const orders = (await apiJson<Doc[]>(request, "/api/v1/documents/")).filter((d) => d.document_type === "purchase_order").length;
  await expect(page.getByTestId("document-row")).toHaveCount(orders);
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await page.getByLabel("Par page").selectOption("10");
  await expect(page.getByRole("button", { name: "Suivant" })).toBeVisible();
  await shot(page, "03-documents-liste");

  // Import d'un PDF natif neuf : le traitement est asynchrone et suivi jusqu'à « Terminé ».
  await page.getByTestId("file-input").setInputFiles(fixture("facture-e2e.pdf"));
  await expect(page.getByRole("list", { name: "Fichiers sélectionnés" })).toContainText("facture-e2e.pdf");
  await page.getByLabel("Fournisseur", { exact: true }).fill("Synthetix Fournitures P2");
  await page.getByRole("button", { name: /Importer/ }).click();
  await expect(page.getByText("Lot accepté")).toBeVisible();
  await waitBatchDone(page);
  await expect(page.getByTestId("batch-row").first().getByText("Terminé")).toBeVisible();
  await page.getByLabel("Recherche").fill(invoiceNumber());
  await expect(page.getByTestId("document-row")).toHaveCount(1, { timeout: 30_000 });
  expect((await apiJson<Doc[]>(request, "/api/v1/documents/")).length).toBe(before + 1);
  await shot(page, "04-documents-import-suivi");

  // Viewer
  await page.getByTestId("document-row").getByRole("link", { name: /^#\d+$/ }).click();
  await expect(page.getByTestId("document-viewer")).toBeVisible();
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 1/1");
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByRole("button", { name: "Zoom avant" }).click();
  await expect(page.getByTestId("zoom-indicator")).toHaveText("120 %");
  await page.getByRole("button", { name: "Pivoter à droite" }).click();
  await expect(page.getByTestId("rotation-indicator")).toHaveText("90°");
  await page.getByRole("button", { name: "Pivoter à gauche" }).click();
  await expect(page.getByTestId("rotation-indicator")).toHaveText("0°");
  await expect(page.getByRole("table", { name: "Champs extraits" })).toContainText(invoiceNumber());
  await expect(page.getByRole("table", { name: "Champs extraits" })).toContainText("144,00");
  await expect(page.getByText("Source : Texte natif du PDF")).toBeVisible();
  await shot(page, "05-document-viewer-champs");
  await page.getByRole("tab", { name: "Texte et provenance" }).click();
  await expect(page.getByTestId("raw-text")).toContainText(invoiceNumber());
  await expect(page.getByRole("region", { name: "Provenance par page" })).toContainText("Texte natif (PyMuPDF)");
  // exigence d'origine conservée : aucun pourcentage de confiance n'est affiché pour un texte natif
  await expect(page.getByRole("tabpanel")).not.toContainText(/confiance[^.]{0,20}\d{1,3}\s?%/i);
  await shot(page, "06-document-intelligence");
  await page.getByRole("tab", { name: "Lignes" }).click();
  await expect(page.getByRole("table", { name: "Lignes extraites" })).toContainText("Écrou inox M8");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Télécharger l'original" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
  await expectNoSeriousA11y(page, "détail du document");
  await console_.assertNone();
});

test("visionneuse multipage : navigation entre pages, zoom et rotation", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  const before = (await apiJson<Doc[]>(request, "/api/v1/documents/")).length;
  const sent = await request.post("/api/v1/batches", { headers: { ...(await csrfHeaders(request)), "Idempotency-Key": `p4-e2e-3p-${invoiceNumber()}` }, multipart: { document_type: "invoice", supplier: "Synthetix Fournitures P2", files: { name: "facture-3-pages.pdf", mimeType: "application/pdf", buffer: readFileSync(fixture("facture-3-pages.pdf")) } } });
  expect(sent.status()).toBe(202);
  await expect.poll(async () => (await apiJson<Doc[]>(request, "/api/v1/documents/")).length, { timeout: 90_000, intervals: [1500] }).toBe(before + 1);
  const docs = await apiJson<Doc[]>(request, "/api/v1/documents/");
  await page.goto(`/documents/${Math.max(...docs.map((d) => d.id))}`);
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 1/3");
  await expect(page.getByRole("button", { name: "Page précédente" })).toBeDisabled();
  await page.getByRole("button", { name: "Page suivante" }).click();
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 2/3");
  await page.getByRole("button", { name: "Page suivante" }).click();
  await expect(page.getByTestId("page-indicator")).toHaveText("Page 3/3");
  await expect(page.getByRole("button", { name: "Page suivante" })).toBeDisabled();
  await page.getByRole("button", { name: "Pivoter à droite" }).click();
  await expect(page.getByTestId("rotation-indicator")).toHaveText("90°");
  await expect(page.locator("canvas")).toBeVisible();
  await shot(page, "21-viewer-multipage");
  await console_.assertNone();
});

test("revue humaine : validation, motif obligatoire, conflit de modification, historique", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  const exp = await apiJson<Export>(request, "/api/v1/invoices?limit=5000");
  const target = exp.invoices.filter((i) => i.fields.invoice_number === invoiceNumber())[0];
  expect(target, "facture importée par le test précédent").toBeTruthy();
  await page.goto(`/documents/${target.document_id}`);
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  await expect(page.getByText("Aucune approbation automatique")).toBeVisible();
  await expect(page.getByRole("button", { name: /approuver|rejeter/i })).toHaveCount(0);

  // formats et motif refusés localement
  await page.getByLabel("Champ", { exact: true }).selectOption("total_ttc");
  await page.getByLabel(/Nouvelle valeur/).fill("144,00x");
  await page.getByRole("button", { name: "Enregistrer la correction" }).click();
  await expect(page.getByText(/Montant attendu/)).toBeVisible();
  await expect(page.getByText(/Motif obligatoire/)).toBeVisible();

  // conflit : la valeur change côté API pendant que le formulaire est ouvert
  await page.getByLabel("Champ", { exact: true }).selectOption("customer_name");
  const current = await page.getByTestId("current-value").innerText();
  const concurrent = await request.patch(`/api/v1/invoices/${target.invoice_id}/correct`, { headers: await csrfHeaders(request), data: { field_name: "customer_name", new_value: `Client concurrent ${Date.now() % 1000}`, reason: "modification concurrente (test)", expected_value: current } });
  expect(concurrent.ok()).toBeTruthy();
  await page.getByLabel(/Nouvelle valeur/).fill("Client saisi dans l'interface");
  await page.getByLabel(/Motif/).fill("lu sur le document original, page 1");
  await page.getByRole("button", { name: "Enregistrer la correction" }).click();
  await expect(page.getByText("Conflit de modification")).toBeVisible();
  await shot(page, "07-revue-conflit");

  // après rechargement de la valeur actuelle, la correction passe et l'historique la liste
  await expect(page.getByTestId("current-value")).not.toHaveText(current, { timeout: 15_000 });
  await page.getByRole("button", { name: "Enregistrer la correction" }).click();
  await expect(page.getByText("Correction enregistrée")).toBeVisible();
  const history = page.getByRole("list", { name: "Historique des corrections" });
  await expect(history).toContainText("Client saisi dans l'interface");
  await expect(history.getByRole("listitem")).toHaveCount(2, { timeout: 20_000 });
  await expect(page.getByText("En attente de revue").first()).toBeVisible(); // jamais approuvée
  await shot(page, "08-revue-historique");
  await console_.assertNone();
});

test("Smart Matching : rapprochement cohérent, écart de quantité, aucune approbation", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  const docs = await apiJson<Doc[]>(request, "/api/v1/documents/");
  const invoice = docs.filter((d) => d.document_type === "invoice").map((d) => d.id).sort((a, b) => a - b);
  const po = docs.find((d) => d.document_type === "purchase_order")!.id;
  const bl = docs.find((d) => d.document_type === "delivery_note")!.id;
  await page.goto("/matching");
  await page.getByLabel("Bon de commande").selectOption(String(po));
  await page.getByLabel(`#${bl} · Synthetix Fournitures P2`).check();
  await page.getByLabel("Facture", { exact: true }).selectOption(String(invoice[0]));
  await page.getByTestId("run-matching").click();
  await expect(page.getByTestId("matching-result")).toBeVisible();
  await expect(page.getByText("Aucune anomalie de rapprochement")).toBeVisible();
  await expect(page.getByText("Approbation financière : aucune")).toBeVisible();
  await shot(page, "09-matching-coherent");
  // l'aperçu n'a rien enregistré ; l'enregistrement est un geste distinct (DASH.16 / DASH.23)
  type Stats = { matching: { invoices: number; by_status: { name: string; value: number }[]; lines: { total: number; discrepancy: number } } };
  const stats = async () => (await apiJson<Stats>(request, "/api/v1/dashboard/summary")).matching;
  const before = await stats();
  await page.getByTestId("record-matching").click();
  await expect(page.getByTestId("record-matching")).toHaveText("Résultat enregistré");
  expect((await stats()).invoices).toBe(before.invoices + 1);
  await page.getByLabel("Facture", { exact: true }).selectOption(String(invoice[1]));
  await page.getByTestId("run-matching").click();
  await expect(page.getByTestId("matching-anomalies")).toContainText("Facturé différent du livré");
  await expect(page.getByText("Écarts constatés")).toBeVisible();
  await shot(page, "10-matching-ecarts");
  await page.getByTestId("record-matching").click();
  await expect(page.getByTestId("record-matching")).toHaveText("Résultat enregistré");
  const after = await stats();
  expect(after.invoices).toBe(before.invoices + 2);
  expect(after.lines.discrepancy).toBeGreaterThan(0);
  expect(after.by_status.map((item) => item.name)).toEqual(expect.arrayContaining(["consistent", "discrepancies"]));
  await page.goto("/");
  await expect(page.getByTestId("matching-lines")).toContainText(`Lignes comparées : ${after.lines.total}`);
  await shot(page, "10b-dashboard-rapprochements");
  await console_.assertNone();
});

test("centre des anomalies : filtres et navigation vers le document", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  // Données d'anomalies RÉELLES : une facture aux montants incohérents et un doublon probable de la facture nominale du test.
  for (const name of ["facture-incoherente.pdf", "facture-doublon.pdf"]) {
    const sent = await request.post("/api/v1/batches", { headers: { ...(await csrfHeaders(request)), "Idempotency-Key": `p4-e2e-${name}-${invoiceNumber()}` }, multipart: { document_type: "invoice", supplier: "Synthetix Fournitures P2", files: { name, mimeType: "application/pdf", buffer: readFileSync(fixture(name)) } } });
    expect(sent.status(), await sent.text()).toBe(202);
  }
  await expect.poll(async () => (await apiJson<Export>(request, "/api/v1/invoices?limit=5000")).invoices.length, { timeout: 120_000, intervals: [2000] }).toBeGreaterThanOrEqual(8);
  await page.goto("/anomalies");
  await expect(page.getByTestId("anomaly-row").first()).toBeVisible();
  await expect(page.getByText(/Doublon (avéré|probable|possible)/).first()).toBeVisible();
  const total = await page.getByTestId("anomaly-row").count();
  await page.getByLabel("Gravité").selectOption("urgent"); // quatre niveaux : critiques et élevées
  await expect(page.getByText(/Doublon (avéré|probable|possible)|HT \+ TVA|ncoh/).first()).toBeVisible();
  const high = await page.getByTestId("anomaly-row").count();
  expect(high).toBeGreaterThan(0);
  expect(high).toBeLessThanOrEqual(total);
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await shot(page, "11-anomalies");
  await page.getByTestId("anomaly-row").first().getByRole("link").click();
  await expect(page).toHaveURL(/\/documents\/\d+$/);
  await console_.assertNone();
});

test("hub d'intégrations : « Non configuré », double verrou, aucun secret, aucune connexion réelle", async ({ browser }, info) => {
  const admin = await asRole(browser, "admin"); // P5 : seul l'administrateur configure et connecte les connecteurs
  const page = admin.page;
  const console_ = watchConsole(page, info);
  await page.goto("/integrations");
  await expect(page.getByTestId("redirect-uri")).toHaveText("http://127.0.0.1:18090/api/v1/connectors/oauth/callback");
  await page.getByTestId("add-connector").click();
  await page.getByLabel("Fournisseur", { exact: true }).selectOption("graph_drive");
  await page.getByLabel("Nom du connecteur").fill(`e2e OneDrive ${Date.now() % 100000}`);
  await page.getByLabel("Fournisseur associé aux documents").fill("Synthetix Fournitures P2");
  await page.getByLabel("drive_id OneDrive").fill("drive-e2e");
  await page.getByLabel("folder_id du dossier").fill("folder-e2e");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await expect(page.getByText("Connecteur configuré")).toBeVisible();
  const card = page.getByTestId("connector-card").filter({ hasText: "e2e OneDrive" }).first();
  await expect(card.getByText("Non configuré").first()).toBeVisible();
  await expect(card.getByTestId("sync")).toHaveCount(0); // pas de synchronisation sans accès réel
  await card.getByLabel("Synchronisation périodique").selectOption("30");
  await expect(card.getByTestId("lock-state")).toContainText("éteint (CONNECTOR_SCHEDULER_ENABLED)");
  await expect(card.getByTestId("lock-state")).toContainText("Aucune synchronisation automatique ne s'exécute");
  await card.getByTestId("connect").click();
  await expect(page.getByText(/Client OAuth non utilisable/)).toBeVisible();
  await shot(page, "12-integrations");
  const html = await page.content();
  expect(html).not.toMatch(/access_token|refresh_token|client_secret|Bearer /);
  await expectNoSeriousA11y(page, "intégrations");
  await console_.assertNone();
  await admin.close();
});

test("surveillance locale pilotée depuis le Hub : démarrage, état réel et arrêt", async ({ browser }) => {
  const admin = await asRole(browser, "admin");
  const page = admin.page;
  await page.route("**/api/v1/connectors", (route) => route.fulfill({ json: [] }));
  const inbox = await mkdtemp(join(tmpdir(), "veriflowx-intg-watcher-"));
  const resolvedInbox = resolve(inbox), resolvedTemp = resolve(tmpdir());
  expect(resolvedInbox.startsWith(`${resolvedTemp}${process.platform === "win32" ? "\\" : "/"}`)).toBe(true);
  try {
    await page.goto("/integrations");
    await page.getByLabel("Chemin absolu du dossier d'arrivée").fill(inbox);
    await page.getByLabel("Fournisseur associé").fill("Dossier de test INTG");
    await page.getByRole("button", { name: "Démarrer la surveillance" }).click();
    await expect(page.getByTestId("local-watcher-state")).toContainText("Surveillance active");
    const captureDir = resolve(import.meta.dirname, "../../../docs/v3/captures-intg");
    await mkdir(captureDir, { recursive: true });
    await page.screenshot({ path: join(captureDir, "01-watcher-actif.png"), fullPage: true });
    await page.getByRole("button", { name: "Arrêter la surveillance" }).click();
    await expect(page.getByTestId("local-watcher-state")).toContainText("Surveillance arrêtée");
  } finally {
    await admin.close();
    await rm(resolvedInbox, { recursive: true, force: true });
  }
});

test("navigation et import Drive simulés : sélection individuelle et multiple", async ({ browser }) => {
  const admin = await asRole(browser, "admin");
  const { page } = admin;
  const id = "a".repeat(32);
  const connector = { id, provider: "google_drive", name: "Drive INTG simulé", scope: { folder_id: "root-test", drive_id: null }, supplier: "Dossier de test", document_type: "invoice", connection: "connected", sync_interval_minutes: null, periodic_sync_active: false, created_at: "2026-12-28T00:00:00Z", connected_at: "2026-12-28T00:00:00Z", disconnected_at: null, last_sync_at: null, last_error: null, last_run: null };
  const imports: string[][] = [];
  await page.route("**/api/v1/connectors**", async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() === "GET" && url.pathname.endsWith("/connectors")) return route.fulfill({ json: [connector] });
    if (request.method() === "GET" && url.pathname.endsWith("/stats")) return route.fulfill({ json: { runs: 0, failed_runs: 0, documents_created: 0, documents_replayed: 0, documents_rejected: 0, bytes_received: 0, error_codes: {} } });
    if (request.method() === "GET" && url.pathname.endsWith("/runs")) return route.fulfill({ json: [] });
    if (request.method() === "GET" && url.pathname.endsWith("/browse")) {
      const parent = url.searchParams.get("parent_id");
      return route.fulfill({ json: { parent_id: parent, next_page_token: null, items: parent === "root-test" ? [
        { id: "folder-test", name: "Factures 2026", mimeType: "application/vnd.google-apps.folder" },
        { id: "file-root", name: "racine.pdf", mimeType: "application/pdf" },
      ] : [
        { id: "pdf-test", name: "facture-001.pdf", mimeType: "application/pdf" },
        { id: "jpg-test", name: "scan-002.jpg", mimeType: "image/jpeg" },
      ] } });
    }
    if (request.method() === "PUT" && url.pathname.endsWith("/scope")) return route.fulfill({ json: { ...connector, scope: { folder_id: (await request.postDataJSON()).folder_id } } });
    if (request.method() === "POST" && url.pathname.endsWith("/import")) {
      const body = await request.postDataJSON(); imports.push(body.file_ids);
      return route.fulfill({ status: 202, json: { run_id: imports.length, status: "running", connector_id: id } });
    }
    return route.fulfill({ status: 404, json: { detail: "route simulée absente" } });
  });
  try {
    await page.goto("/integrations");
    const panel = page.getByRole("region", { name: "Navigation Google Drive" });
    await expect(panel.getByText("racine.pdf")).toBeVisible();
    await panel.getByRole("button", { name: "Factures 2026" }).click();
    await expect(panel.getByText("facture-001.pdf")).toBeVisible();
    await panel.getByRole("button", { name: "Utiliser ce dossier pour la synchronisation" }).click();
    await panel.getByLabel("facture-001.pdf").check();
    await panel.getByLabel("scan-002.jpg").check();
    const captureDir = resolve(import.meta.dirname, "../../../docs/v3/captures-intg");
    await mkdir(captureDir, { recursive: true });
    await page.screenshot({ path: join(captureDir, "02-drive-selection-simulee.png"), fullPage: true });
    await panel.getByRole("button", { name: "Importer la sélection (2)" }).click();
    await expect.poll(() => imports.length).toBe(1);
    expect(imports[0]).toEqual(["pdf-test", "jpg-test"]);
    await panel.getByRole("button", { name: "Importer ce fichier" }).first().click();
    await expect.poll(() => imports.length).toBe(2);
    expect(imports[1]).toHaveLength(1);
  } finally {
    await admin.close();
  }
});

test("exports JSON/CSV/XLSX téléchargés et suivi des traitements", async ({ browser }, info) => {
  const validator = await asRole(browser, "validator"); // P5 : l'export téléchargeable exige exports:read (validateur, auditeur, administrateur)
  const { page, request } = validator;
  const console_ = watchConsole(page, info);
  const exp = await apiJson<Export>(request, "/api/v1/invoices?limit=5000");
  await page.goto("/exports");
  await expect(page.getByTestId("export-counts")).toContainText(`${exp.invoices.length} facture(s)`);
  const json = page.waitForEvent("download");
  const jsonResponse = page.waitForResponse(r=>r.url().includes('/exports/invoices.json'));
  await page.getByTestId("export-json").click();
  expect((await jsonResponse).status()).toBe(200);
  const jsonFile = await json;
  expect(jsonFile.suggestedFilename()).toBe("veriflow-factures.json");
  const body = JSON.parse(readFileSync((await jsonFile.path())!, "utf-8"));
  expect(body.schema_version).toBe("veriflow-export-1");
  expect(body.count).toBe(exp.invoices.length);
  const csv = page.waitForEvent("download");
  const csvResponse = page.waitForResponse(r=>r.url().includes('/exports/invoices.csv'));
  await page.getByTestId("export-csv").click();
  expect((await csvResponse).status()).toBe(200);
  const csvFile = await csv;
  const lines = readFileSync((await csvFile.path())!, "utf-8").trim().split(/\r?\n/);
  expect(lines.length).toBeGreaterThan(1);
  const xlsx = page.waitForEvent("download");
  const xlsxResponse = page.waitForResponse(r=>r.url().includes('/exports/invoices.xlsx'));
  await page.getByTestId("export-xlsx").click();
  expect((await xlsxResponse).status()).toBe(200);
  const xlsxFile = await xlsx;
  expect(xlsxFile.suggestedFilename()).toBe("veriflow-factures.xlsx");
  expect(readFileSync((await xlsxFile.path())!).subarray(0, 2).toString()).toBe("PK");
  const py = join(process.env.LOCALAPPDATA!, 'VeriFlowX/venv/Scripts/python.exe');
  const checked = execFileSync(py, ['-c', `import sys,zipfile,json,xml.etree.ElementTree as E
with zipfile.ZipFile(sys.argv[1]) as z:
 ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
 sheets=[E.fromstring(z.read('xl/worksheets/sheet%s.xml'%i)) for i in (1,2)]
 assert all(not s.findall('.//m:f',ns) for s in sheets)
 print(json.dumps({'count':len(sheets[0].findall('.//m:row',ns))-1,'sheets':2}))`, (await xlsxFile.path())!], {encoding:'utf-8'});
  expect(JSON.parse(checked).count).toBe(exp.invoices.length);
  await expect(page.getByText('Historique des exports', {exact:true})).toBeVisible();
  const first = page.getByRole('checkbox').first();
  if (await first.count()) {
    await first.check();
    const selected = page.waitForEvent('download');
    await page.getByRole('button', {name:'Sélection JSON',exact:true}).click();
    expect(JSON.parse(readFileSync((await (await selected).path())!, 'utf-8')).count).toBe(1);
    const checks=page.getByRole('checkbox');
    if(await checks.count()>1){
      await checks.nth(1).check();
      const multi=page.waitForEvent('download');
      await page.getByRole('button',{name:'Sélection JSON',exact:true}).click();
      expect(JSON.parse(readFileSync((await (await multi).path())!,'utf-8')).count).toBe(2);
    }
  }
  await page.getByRole('textbox', {name:'Rechercher une facture'}).fill('EXP-ABSENT-UNIQUE-777');
  await expect(page.getByTestId('export-counts')).toContainText('0 facture(s)');
  const empty = page.waitForEvent('download');
  await page.getByTestId('export-json').click();
  expect(JSON.parse(readFileSync((await (await empty).path())!, 'utf-8')).count).toBe(0);
  await page.getByRole('textbox', {name:'Rechercher une facture'}).fill('');
  await expect(page.getByText("Historique des synchronisations").first()).toBeVisible();
  await shot(page, "13-exports-suivi");
  await page.screenshot({path:resolve(process.cwd(),'../../docs/v3/captures-exp/01-exports-clair.png'),fullPage:true});
  await page.evaluate(()=>document.documentElement.classList.add('dark'));
  await page.screenshot({path:resolve(process.cwd(),'../../docs/v3/captures-exp/02-exports-sombre.png'),fullPage:true});
  await expectNoSeriousA11y(page, "exports");
  await console_.assertNone();
  await validator.close();
});

test("exports : erreur HTTP simulée visible et nouvelle tentative possible", async ({ browser }) => {
  const validator=await asRole(browser,'validator');
  const {page}=validator;
  await page.goto('/exports');
  await page.route('**/api/v1/exports/invoices.json?**', route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Indisponibilité simulée pour vérifier la reprise'})}));
  await page.getByTestId('export-json').click();
  await expect(page.getByText('Indisponibilité simulée pour vérifier la reprise')).toBeVisible();
  await expect(page.getByTestId('export-json')).toBeEnabled();
  await page.unroute('**/api/v1/exports/invoices.json?**');
  const file=page.waitForEvent('download');
  await page.getByTestId('export-json').click();
  expect(JSON.parse(readFileSync((await (await file).path())!,'utf-8')).count).toBeGreaterThan(0);
  await validator.close();
});

test("capture : image, vidéo MP4, webcam simulée, coins modifiables, transmission à l'OCR", async ({ page, request }, info) => {
  const console_ = watchConsole(page, info);
  const before = (await apiJson<Doc[]>(request, "/api/v1/documents/")).length;
  await page.goto("/capture");
  await expect(page.getByText("Revue humaine obligatoire")).toBeVisible();

  // --- vidéo MP4 : sélection (qualité, doublons, bureau vide)
  await page.getByRole("tab", { name: "Vidéo MP4" }).click();
  await page.getByTestId("video-input").setInputFiles(fixture("desk-1440p.mp4"));
  await expect(page.getByText(/2 capture\(s\) proposée\(s\)/)).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/Écartées/)).toBeVisible();
  await expect(page.getByTestId("tray").locator("li")).toHaveCount(2);
  await shot(page, "14-capture-video");

  // --- webcam simulée (fichier vidéo synthétique) : permission explicite, résolution négociée, capture manuelle et automatique
  await page.getByRole("tab", { name: "Webcam" }).click();
  await expect(page.getByText("La caméra reste éteinte tant que vous ne l'activez pas")).toBeVisible();
  await page.getByRole("button", { name: "Activer la caméra" }).click();
  await expect(page.getByTestId("negotiation")).toContainText("Résolution reçue", { timeout: 15_000 });
  await page.getByTestId("capture-manual").click();
  await expect(page.getByTestId("capture-status")).toContainText("Capture manuelle ajoutée", { timeout: 30_000 });
  await expect(page.getByTestId("tray").locator("li")).toHaveCount(3);
  await page.getByRole("switch", { name: "Capture automatique assistée" }).click();
  await expect(page.getByTestId("capture-status")).toContainText(/retenue|doublon|écartée/i, { timeout: 30_000 });
  await shot(page, "15-capture-webcam");
  await page.getByRole("button", { name: "Arrêter la caméra" }).click();

  // --- image : détection, modification des coins au clavier, redressement, transmission
  await page.getByRole("tab", { name: "Image" }).click();
  await page.getByTestId("image-input").setInputFiles(fixture("desk-photo-1440p.png"));
  await expect(page.getByTestId("tray").locator("li").last()).toBeVisible();
  const items = await page.getByTestId("tray").locator("li").count();
  await page.getByTestId("tray").locator("li").nth(items - 1).getByRole("button", { name: /Sélectionner/ }).click();
  await expect(page.getByTestId("candidate-review")).toContainText("Document détecté (OpenCV)");
  await page.getByTestId("corner-0").focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("corner-0")).toHaveAttribute("aria-valuetext", /x \d+, y \d+/);
  await shot(page, "16-capture-coins");
  await page.getByTestId("rectify").click();
  await expect(page.getByTestId("rectified")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("rectified")).toContainText("DPI");
  await shot(page, "17-capture-redresse");
  await expect(page.getByTestId("transmit")).toBeEnabled(); // fournisseur facultatif (CAM.FIX.21)
  await page.getByTestId("rectified").getByLabel("Fournisseur", { exact: true }).fill("Synthetix Fournitures P2");
  // le téléchargement de l'original est facultatif (CAP.OCR.22) : il n'a lieu que si on le demande
  await page.getByText("Facultatif : garder l'image d'origine").click();
  await page.getByLabel(/Conserver la capture originale/).check();
  const original = page.waitForEvent("download");
  await page.getByTestId("transmit").click();
  expect((await original).suggestedFilename()).toMatch(/^capture-originale-.*\.(png|jpg)$/); // capture originale conservée
  await expect(page.getByText("Capture transmise à l'OCR")).toBeVisible();
  await page.getByTestId("followup").click();
  await expect(page).toHaveURL(/\/exports$/);
  await waitBatchDone(page);
  expect((await apiJson<Doc[]>(request, "/api/v1/documents/")).length).toBe(before + 1);
  await console_.assertNone();
});

test("sécurité : rappel OAuth non relayé, origines étrangères refusées, CSP stricte", async ({ page, request, baseURL }) => {
  expect((await request.get("/api/v1/connectors/oauth/callback?code=x&state=y")).status()).toBe(404);
  expect((await request.put("/api/v1/invoices/1/correct", { data: {} })).status()).toBe(405);
  expect((await request.get("/api/v1/connectors", { headers: { Origin: "http://evil.example" } })).status()).toBe(403);
  expect((await request.post("/api/v1/captures/analyze", { headers: { "Sec-Fetch-Site": "cross-site" }, multipart: { image: { name: "x.png", mimeType: "image/png", buffer: Buffer.from("x") } } })).status()).toBe(403);
  const response = await page.goto("/");
  const csp = response!.headers()["content-security-policy"];
  expect(csp).toContain("script-src 'self'");
  expect(csp).not.toMatch(/unsafe-inline|unsafe-eval/);
  expect(response!.headers()["permissions-policy"]).toContain("camera=(self)");
  expect(await page.evaluate(() => document.querySelectorAll("script:not([src])").length)).toBe(0);
  expect(baseURL).toMatch(/127\.0\.0\.1/);
});

test("indisponibilité réseau et responsive mobile", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await page.goto("/documents");
  await expect(page.getByTestId("document-row").first()).toBeVisible();
  await page.route("**/api/v1/**", (route) => route.abort());
  // P5 : une session connue n'est pas fermée par une panne passagère ; le bandeau « API injoignable » apparaît au prochain relevé (15 s).
  await expect(page.getByText("Le serveur local ne répond pas", { exact: false }).first()).toBeVisible({ timeout: 40_000 });
  await expect(page.getByRole("navigation", { name: "Navigation principale" }).first()).toBeVisible();
  await shot(page, "18-reseau-indisponible");
  // un rechargement pendant la panne ne peut plus identifier l'utilisateur : écran de connexion avec la cause, aucune donnée protégée
  await page.reload();
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
  await expect(page.getByText("Le serveur local ne répond pas", { exact: false }).first()).toBeVisible();
  await page.unroute("**/api/v1/**");
  await page.reload();
  await expect(page.getByTestId("document-row").first()).toBeVisible();
  await expect(page.getByText("Le serveur local ne répond pas")).toHaveCount(0);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Ouvrir le menu" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Navigation principale" })).toBeHidden();
  await page.getByRole("button", { name: "Ouvrir le menu" }).click();
  await expect(page.getByRole("navigation", { name: "Navigation principale" })).toBeVisible();
  await shot(page, "19-mobile-menu");
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
  expect(overflow, "pas de défilement horizontal de la page en mobile").toBe(false);
  await shot(page, "20-mobile-documents");
  await console_.assertNone();
});
