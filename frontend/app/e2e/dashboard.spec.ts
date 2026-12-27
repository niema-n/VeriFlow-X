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
  const supplier = docs.find((d) => d.supplier !== "Fournisseur à confirmer")!.supplier;  // un état, absent des choix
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
  expect(readFileSync(await download.path(), "utf-8")).toContain(`"Indicateurs";"Documents";"${docs.length}";""`);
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

test("agrégats côté serveur : aucune liste complète chargée, mêmes anomalies que le centre des anomalies", async ({ page }) => {
  await login(page);
  const calls: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/v1/")) calls.push(new URL(r.url()).pathname); });
  await page.reload();
  await expect(kpi(page, "Documents")).toBeVisible();
  const anomalies = Number(await kpi(page, "Anomalies actives").innerText());
  expect(calls).toContain("/api/v1/dashboard/summary");
  expect(calls.filter((c) => c === "/api/v1/invoices" || c === "/api/v1/documents/")).toEqual([]);
  await page.goto("/anomalies");
  await expect(page.getByText(`${anomalies} anomalie(s) affichée(s) sur ${anomalies}.`)).toBeVisible();
});

test("comparaison de périodes et graphiques interactifs, sans graphique vide après actualisation", async ({ page }) => {
  const errors = await login(page);
  const heights = () => page.locator(".chart-anim .recharts-bar-rectangle path").evaluateAll((bars) => bars.map((b) => b.getBoundingClientRect().height));
  await expect.poll(async () => (await heights()).filter((h) => h > 2).length).toBeGreaterThan(1);
  for (let i = 0; i < 3; i++) {
    await page.getByRole("button", { name: "Actualiser" }).click();
    await page.setViewportSize({ width: 1440 - i * 100, height: 900 });
  }
  await expect.poll(async () => (await heights()).filter((h) => h > 2).length).toBeGreaterThan(1);
  await expect(page.locator(".recharts-pie-sector path").first()).toBeVisible();

  // période bornée dont la précédente contient des documents (dates de la base, lues par l'API)
  const days = (await api<{ created_at: string }[]>(page, "/api/v1/documents/")).map((d) => d.created_at.slice(0, 10)).sort();
  const last = days.at(-1)!;
  const shift = (day: string, n: number) => new Date(Date.parse(`${day}T12:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
  const span = Math.round((Date.parse(last) - Date.parse(days[0]!)) / 86_400_000);
  if (span >= 1) {
    const length = Math.floor((span + 1) / 2);
    await page.goto(`/?period=custom&from=${shift(last, 1 - length)}&to=${last}`);
    await expect(page.locator("section[aria-label='Indicateurs clés']")).toContainText("vs période précédente");
    await expect(page.getByText(/vs période précédente/).first()).toBeVisible();
    await shot(page, "dash-comparaison");
  }

  await page.goto("/");
  await page.getByRole("img", { name: /^Montants / }).locator(".recharts-bar-rectangle path").last().click();
  await expect(page).toHaveURL(/period=custom&from=\d{4}-\d\d-\d\d&to=\d{4}-\d\d-\d\d/);
  await page.goto("/");
  const total = Number(await kpi(page, "Factures structurées").innerText());
  await page.getByLabel("Filtre source du texte").selectOption("ocr");
  await expect.poll(async () => Number(await kpi(page, "Factures structurées").innerText())).toBeLessThan(total);
  await page.goto("/");
  await page.getByRole("img", { name: /^Sources du texte/ }).locator(".recharts-pie-sector path").first().dispatchEvent("click"); // le centre du cadre tombe dans le trou de l'anneau
  await expect(page).toHaveURL(/source=(native|ocr)/);
  await expect(page.getByText("Les lots ne sont pas filtrables")).toBeVisible();
  await page.goto("/?currency=EUR&status=pending");
  await expect(page.locator("section[aria-label='Indicateurs clés']")).toContainText("Sans objet avec ce filtre");
  expect(errors).toEqual([]);
});

test("santé des services : détail pour l'administrateur et l'auditeur seulement", async ({ browser }) => {
  for (const [name, allowed] of [["demo.administrateur", true], ["demo.auditeur", true], ["demo.operateur", false], ["demo.validateur", false]] as const) {
    const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
    const page = await context.newPage();
    const calls: string[] = [];
    page.on("request", (r) => { if (r.url().includes("/api/v1/system/")) calls.push(r.url()); });
    await login(page, name);
    await expect(page.getByRole("heading", { name: "État des services" })).toBeVisible();
    for (const path of ["status", "info", "metrics"])
      expect((await context.request.get(`/api/v1/system/${path}`)).status(), `${name} ${path}`).toBe(allowed ? 200 : 403);
    if (allowed) await expect(page.getByText("Base de données")).toBeVisible();
    else {
      await expect(page.getByText("réservé aux rôles ayant accès à la page Système")).toBeVisible();
      await expect(page.getByText("Base de données")).toHaveCount(0);
      expect(calls, name).toEqual([]);
    }
    await context.close();
  }
  const anonymous = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  expect((await anonymous.request.get("/api/v1/system/status")).status()).toBe(401);
  await anonymous.close();
});

type Sum = { documents: number; needs_correction: number; awaiting_approval: number; anomalies: { total: number; by_kind: { value: number }[] };
  amounts: { billed: Record<string, number> }; timeline: { points: { documents: number }[] } };

test("export CSV complet, égal à l'API avec les filtres appliqués", async ({ page }) => {
  await login(page);
  for (const [address, parameters] of [["/", ""], ["/?currency=MAD&status=pending", "&currency=MAD&status=pending"]] as const) {
    await page.goto(address);
    const data = await api<Sum>(page, `/api/v1/dashboard/summary?offset_minutes=${await page.evaluate(() => new Date().getTimezoneOffset())}${parameters}`);
    await expect(kpi(page, "Documents")).toHaveText(String(data.documents));
    await expect(page.getByRole("heading", { name: "Performance des traitements" })).toBeVisible();
    await expect(page.getByText("Complétude", { exact: false }).first()).toBeVisible();
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Exporter (CSV)" }).click()]);
    const file = await download.path();
    if (process.env.VERIFLOW_DASH_SHOTS) await download.saveAs(`${process.env.VERIFLOW_DASH_SHOTS}/export${parameters ? "-filtre" : ""}.csv`);
    const text = readFileSync(file, "utf-8");
    expect(text.charCodeAt(0)).toBe(0xfeff);
    const rows = text.slice(1).split("\r\n").map((line) => line.slice(1, -1).split('";"'));
    expect(rows.every((row) => row.length === 4)).toBe(true);
    const value = (section: string, indicator: string) => rows.find((r) => r[0] === section && r[1] === indicator)?.[2];
    expect(value("Indicateurs", "Documents")).toBe(String(data.documents));
    expect(value("Indicateurs", "Factures à corriger")).toBe(String(data.needs_correction));
    expect(value("Indicateurs", "Factures à approuver")).toBe(String(data.awaiting_approval));
    expect(value("Anomalies", "Total actives")).toBe(String(data.anomalies.total));
    expect(rows.filter((r) => r[0] === "Anomalies par type").reduce((sum, r) => sum + Number(r[2]), 0)).toBe(data.anomalies.total);
    expect(rows.filter((r) => r[0] === "Par jour" && r[1]!.endsWith("documents")).reduce((sum, r) => sum + Number(r[2]), 0)).toBe(data.documents);
    for (const [currency, cents] of Object.entries(data.amounts.billed))
      expect(value("Montants TTC", `Facturé ${currency}`)).toBe((cents / 100).toFixed(2).replace(".", ","));
    if (parameters) expect(value("Filtres", "Devise")).toBe("MAD");
    for (const section of ["Filtres", "Statuts de validation", "Types de documents", "Source du texte", "Traitements", "Durées d'analyse", "Complétude", "Confiance OCR"])
      expect(rows.some((r) => r[0] === section), section).toBe(true);
  }
});

test("impression : thème clair, panneaux entiers, rien ne dépasse de la page", async ({ page }) => {
  await login(page);
  await page.evaluate(() => { document.documentElement.classList.add("dark"); window.print = () => { document.body.dataset.printed = "1"; }; });
  await expect(page.getByRole("heading", { name: "Performance des traitements" })).toBeVisible();
  await page.getByRole("button", { name: "Imprimer" }).click();
  await expect(page.locator("body[data-printed='1']")).toBeAttached();
  await page.emulateMedia({ media: "print" });
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe("rgb(246, 247, 251)");
  await expect(page.getByTestId("print-filters")).toBeVisible();
  const overflow = () => page.locator("main").evaluate((main) => {
    const limit = main.getBoundingClientRect().right + 1;
    return [...main.querySelectorAll(".recharts-wrapper, svg.recharts-surface, .recharts-legend-wrapper, .rise")].filter((e) => e.getBoundingClientRect().right > limit).length;
  });
  await expect.poll(overflow).toBe(0);
  // chaque graphique reste dessiné : largeur réelle de la surface principale et de ses formes
  const drawn = () => page.locator(".chart-anim").evaluateAll((charts) => charts.map((chart) =>
    Math.min(...[".recharts-wrapper > svg", ".recharts-bar-rectangle path, .recharts-pie-sector path"].map((selector) =>
      chart.querySelector(selector)?.getBoundingClientRect().width ?? 0))));
  await expect.poll(async () => (await drawn()).length).toBeGreaterThanOrEqual(5);
  await expect.poll(async () => Math.min(...(await drawn()))).toBeGreaterThan(5);
  if (process.env.VERIFLOW_DASH_SHOTS) await page.pdf({ path: `${process.env.VERIFLOW_DASH_SHOTS}/impression.pdf`, format: "A4", printBackground: false, preferCSSPageSize: true });
  await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
  expect(await page.evaluate(() => document.documentElement.classList.contains("printing"))).toBe(false);
});

test("DASH.35 : le graphique des anomalies ouvre la liste filtrée, avec le même nombre", async ({ page }) => {
  const errors = await login(page);
  type Summary = { anomalies: { total: number; by_kind: { name: string; value: number }[]; by_severity: { name: string; value: number }[] }; options: { suppliers: string[] } };
  const rows = page.getByTestId("anomaly-row");
  const panel = page.locator(".rise").filter({ has: page.getByRole("heading", { name: "Répartition des anomalies" }) });
  const everything = await api<Summary>(page, "/api/v1/dashboard/summary");
  const first = everything.anomalies.by_kind[0]!;

  await panel.locator(".recharts-pie-sector path").first().dispatchEvent("click");
  await expect(page).toHaveURL(new RegExp(`/anomalies\\?.*kind=${first.name}`));
  await expect(rows).toHaveCount(first.value);

  await page.goto("/");
  await panel.getByRole("link").first().click();
  await expect(page).toHaveURL(/severity=/);
  await expect(rows).toHaveCount(everything.anomalies.by_severity[0]!.value);

  // les filtres du tableau de bord suivent : même total qu'au tableau de bord, puis retrait
  for (const supplier of everything.options.suppliers.slice(0, 4)) {
    const scoped = await api<Summary>(page, `/api/v1/dashboard/summary?supplier=${encodeURIComponent(supplier)}`);
    await page.goto(`/anomalies?supplier=${encodeURIComponent(supplier)}`);
    await expect(page.getByTestId("anomaly-scope")).toContainText(supplier);
    await expect(rows).toHaveCount(scoped.anomalies.total);
  }
  await page.getByTestId("anomaly-scope").getByRole("button", { name: "Retirer" }).click();
  await expect(rows).toHaveCount(everything.anomalies.total);
  await shot(page, "dash-anomalies-filtrees");
  expect(errors).toEqual([]);
});
