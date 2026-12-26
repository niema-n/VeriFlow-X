import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Tableau de bord, en LECTURE SEULE sur une pile réelle :
//   VERIFLOW_DASH=<demo-accounts.json> VERIFLOW_UI=http://127.0.0.1:18091 npx playwright test --project=dashboard
type Accounts = { accounts: Record<string, { password: string }> };
const password = (name: string) => (JSON.parse(readFileSync(process.env.VERIFLOW_DASH!, "utf-8").replace(/^\uFEFF/, "")) as Accounts).accounts[name]!.password;
const shot = (page: Page, name: string) => page.screenshot({ path: `${process.env.VERIFLOW_DASH_SHOTS ?? "test-results"}/${name}.png` });

async function login(page: Page, name = "demo.operateur") {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(name);
  await page.getByLabel("Mot de passe").fill(password(name));
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("heading", { name: "Tableau de bord" })).toBeVisible();
  return errors;
}
const kpi = (page: Page, label: string) => page.locator("section[aria-label='Indicateurs clés']").getByText(label, { exact: true }).locator("xpath=following-sibling::p[1]");
type Inv = { document_id: number; validation: { status: string; requires_review: boolean } };
type Doc = { id: number; supplier: string; document_type: string };
const api = async <T>(page: Page, url: string) => (await (await page.context().request.get(url)).json()) as T;

test("compteurs égaux à l'API, graphiques tracés, aucune erreur JavaScript", async ({ page }) => {
  const errors = await login(page);
  const docs = await api<Doc[]>(page, "/api/v1/documents/");
  const { invoices } = await api<{ invoices: Inv[] }>(page, "/api/v1/invoices?limit=5000");
  const pending = invoices.filter((i) => i.validation.status === "pending");
  await expect(kpi(page, "Documents")).toHaveText(String(docs.length));
  await expect(kpi(page, "Factures structurées")).toHaveText(String(invoices.length));
  await expect(kpi(page, "À corriger")).toHaveText(String(pending.filter((i) => i.validation.requires_review).length));
  await expect(kpi(page, "À approuver")).toHaveText(String(pending.filter((i) => !i.validation.requires_review).length));
  for (const title of ["Documents importés par jour", "Statuts de validation", "Types de documents", "Répartition des anomalies", "Montants par période et devise", "Source du texte", "Tesseract et EasyOCR", "Connecteurs"]) {
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
  }
  await expect.poll(() => page.locator(".recharts-bar-rectangle path").count()).toBeGreaterThan(1);
  await expect.poll(() => page.locator(".recharts-pie-sector path").count()).toBeGreaterThan(4);
  await expect(page.getByTestId("updated-at")).toContainText("Dernière actualisation");
  expect(errors).toEqual([]);
  await shot(page, "dash-ensemble");
});

test("filtres globaux, périodes, actualisation et export", async ({ page }) => {
  const errors = await login(page);
  const docs = await api<Doc[]>(page, "/api/v1/documents/");
  const supplier = docs[0]!.supplier;
  await page.getByLabel("Filtre fournisseur").selectOption(supplier);
  await expect(kpi(page, "Documents")).toHaveText(String(docs.filter((d) => d.supplier === supplier).length));
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await page.getByLabel("Filtre type").selectOption("purchase_order");
  await expect(kpi(page, "Documents")).toHaveText(String(docs.filter((d) => d.document_type === "purchase_order").length));
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await page.getByLabel("Période").selectOption("custom");
  await page.getByLabel("Date de début").fill("2020-01-01");
  await page.getByLabel("Date de fin").fill("2020-01-31");
  await expect(kpi(page, "Documents")).toHaveText("0");
  await expect(page.getByText("Aucun document sur cette sélection")).toBeVisible();
  await page.getByLabel("Date de début").fill("2030-01-01");
  await expect(page.getByText("Période invalide")).toBeVisible();
  for (const period of ["today", "7", "30", "90"]) {
    await page.getByLabel("Période").selectOption(period);
    await expect(page).toHaveURL(new RegExp(`period=${period}`));
  }
  await page.getByLabel("Période").selectOption("all");
  const refreshed = page.waitForResponse((r) => r.url().includes("/dashboard/processing"));
  await page.getByRole("button", { name: "Actualiser" }).click();
  expect((await refreshed).status()).toBe(200);
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Exporter (CSV)" }).click()]);
  expect(readFileSync(await download.path(), "utf-8")).toContain(`"documents";"${docs.length}"`);
  expect(errors).toEqual([]);
});

test("cartes, graphiques, événements et raccourcis mènent aux bonnes vues", async ({ page }) => {
  await login(page);
  const docs = await api<Doc[]>(page, "/api/v1/documents/");
  await page.locator("section[aria-label='Indicateurs clés']").getByRole("link", { name: /À corriger/ }).click();
  await expect(page).toHaveURL(/\/documents\?status=pending&review=1/);
  await page.goto("/");
  await page.getByRole("img", { name: /^Documents importés :/ }).locator(".recharts-bar-rectangle path").last().click();
  await expect(page).toHaveURL(/period=custom&from=\d{4}-\d\d-\d\d&to=/);
  await page.goto("/");
  await page.getByRole("link", { name: new RegExp(`document #${Math.max(...docs.map((d) => d.id))}`) }).first().click();
  await expect(page.getByTestId("document-viewer")).toBeVisible();
  await page.goto("/");
  await page.getByRole("navigation", { name: "Raccourcis" }).getByRole("link", { name: "Capturer" }).click();
  await expect(page).toHaveURL(/\/capture$/);
});

test("erreur API, rôle auditeur et largeurs d'écran", async ({ page }) => {
  await page.route(/dashboard\/processing/, (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"panne simulée"}' }));
  await login(page, "demo.auditeur");
  await expect(page.getByText("Statistiques de traitement indisponibles")).toBeVisible({ timeout: 30_000 });
  await expect(kpi(page, "Documents")).not.toHaveText("");
  await page.unroute(/dashboard\/processing/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "État des services" })).toBeVisible();
  await expect(page.getByText("Base de données")).toBeVisible();
  for (const [width, height] of [[1440, 900], [820, 1180], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(2);
  }
});
