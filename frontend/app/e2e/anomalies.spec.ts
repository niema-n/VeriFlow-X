/**
 * Centre des anomalies dans le navigateur, sur une pile isolée (API + proxy + PostgreSQL jetable).
 * Variables : VERIFLOW_UI, VERIFLOW_ANOMALIES_E2E (PDF synthétiques et mot de passe aléatoire pw.txt).
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { csrfHeaders, watchConsole } from "./helpers";

const DIR = process.env.VERIFLOW_ANOMALIES_E2E ?? "";
const password = () => readFileSync(path.join(DIR, "pw.txt"), "utf-8").trim();
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(DIR, `${name}.png`), fullPage: false });
test.describe.configure({ mode: "serial" });

async function login(page: Page, role: "operator" | "validator" | "auditor") {
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(`e2e_${role}`);
  await page.getByLabel("Mot de passe").fill(password());
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("button", { name: "Se déconnecter" })).toBeVisible();
}

async function accessible(page: Page, label: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" ; ")}`), `Accessibilité (${label})`).toEqual([]);
}

test("opérateur : détection après analyse, indicateurs, filtres, détail, prise en charge", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "operator");
  const upload = async (file: string, type: string) => {
    const response = await page.request.post("/api/v1/documents/upload", { headers: await csrfHeaders(page.request), multipart: { document_type: type, supplier: "Atelier Essai", file: { name: `${file}.pdf`, mimeType: "application/pdf", buffer: readFileSync(path.join(DIR, `${file}.pdf`)) } } });
    expect(response.status(), await response.text()).toBe(201);
    return ((await response.json()) as { id: number }).id;
  };
  for (const file of ["saine", "doublon-a", "doublon-b", "incoherente"]) {
    const id = await upload(file, "invoice");
    const analysed = await page.request.post(`/api/v1/documents/${id}/analyze-and-save`, { headers: await csrfHeaders(page.request) });
    expect(analysed.ok(), await analysed.text()).toBeTruthy();
  }
  await page.goto("/anomalies");
  await expect(page.getByTestId("anomaly-row").first()).toBeVisible();
  await expect(page.getByTestId("anomaly-indicators")).toContainText("Groupes de doublons1");
  await expect(page.getByText(/Doublon avéré/).first()).toBeVisible();
  await page.getByLabel("Catégorie").selectOption("duplicate");
  await expect(page.getByTestId("anomaly-row")).toHaveCount(1);
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await page.getByLabel("Catégorie").selectOption("financial");
  await expect(page.getByTestId("anomaly-row")).toHaveCount(1);
  await page.getByRole("button", { name: /^Détail :/ }).click();
  const detail = page.getByTestId("anomaly-detail");
  await expect(detail).toContainText("Attendu");
  await expect(detail).toContainText("144,00");
  await expect(detail).toContainText("200,00");
  await expect(detail).not.toContainText(/total_ttc|subtotal_ht|vat_amount/);
  await expect(page.getByTestId("resolve-anomaly")).toBeDisabled();
  await page.getByTestId("start-anomaly").click();
  await expect(detail).toContainText("En cours");
  await expect(detail).toContainText("Prise en charge par e2e_operator");
  await detail.getByLabel("Justification").fill("Demande envoyée au fournisseur ce jour");
  await expect(page.getByTestId("resolve-anomaly")).toBeDisabled(); // sensible : validateur seulement
  await accessible(page, "détail");
  await shot(page, "2-detail");
  await page.getByRole("button", { name: "Fermer" }).click();
  await page.getByRole("button", { name: "Réinitialiser" }).click();
  await accessible(page, "liste");
  await shot(page, "1-liste");
  await console_.assertNone();
});

test("validateur : résolution justifiée, historique, tableau de bord et redirection filtrée", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "validator");
  await page.goto("/anomalies?kind=financial");
  await page.getByRole("button", { name: /^Détail :/ }).click();
  const detail = page.getByTestId("anomaly-detail");
  await detail.getByLabel("Justification").fill("Autre taxe confirmée par le contrat fournisseur");
  await page.getByTestId("resolve-anomaly").click();
  await expect(detail.getByRole("list", { name: "Historique de l'anomalie" })).toContainText("Résolue par e2e_validator");
  await page.getByRole("button", { name: "Fermer" }).click();
  await expect(page.getByTestId("anomaly-row")).toHaveCount(0);
  await page.getByLabel("Statut").selectOption("resolved");
  await expect(page.getByTestId("anomaly-row")).toHaveCount(1);
  // ANO.FIN.02 / 05 : la fiche du document montre le même statut, le responsable et la justification.
  await page.getByTestId("anomaly-row").getByRole("link").first().click();
  const panel = page.getByTestId("document-anomalies");
  await expect(panel).toContainText("1 fermée(s)");
  await expect(panel).toContainText("Autre taxe confirmée par le contrat fournisseur");
  await expect(panel).toContainText("Responsable : e2e_operator");
  await expect(panel).toContainText("Résolue par e2e_validator");
  const exported = (await (await page.request.get("/api/v1/exports/invoices.json")).json()) as { invoices: { register: { status: string; decision: { reason: string } | null }[] }[] };
  expect(exported.invoices.flatMap((i) => i.register).some((a) => a.status === "resolved" && a.decision?.reason.startsWith("Autre taxe"))).toBe(true);
  await shot(page, "7-fiche");
  const listed = (await (await page.request.get("/api/v1/anomalies")).json()) as { total: number };
  await page.goto("/");
  const kpi = page.getByRole("link", { name: /Anomalies actives/ });
  await expect(kpi).toContainText(String(listed.total));
  await kpi.click();
  await expect(page).toHaveURL(/\/anomalies/);
  await expect(page.getByTestId("anomaly-row")).toHaveCount(listed.total);
  await page.goto("/anomalies?supplier=Atelier%20Essai&kind=duplicate");
  await expect(page.getByTestId("anomaly-scope")).toContainText("Atelier Essai");
  await expect(page.getByTestId("anomaly-row")).toHaveCount(1);
  await page.getByTestId("anomaly-row").getByRole("link").first().click();
  await expect(page).toHaveURL(/\/documents\/\d+$/);
  await console_.assertNone();
});

test("résolution groupée, puis auditeur en lecture seule", async ({ page, browser }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "validator");
  await page.goto("/anomalies");
  await page.getByLabel("Tout sélectionner sur la page").check();
  await page.locator("#bulk-reason").fill("Revue groupée de fin de journée effectuée");
  await page.getByTestId("bulk-resolve").click();
  await expect(page.getByText(/traitée\(s\), \d+ refusée\(s\)/)).toBeVisible();
  await expect(page.getByText("Une anomalie critique se traite une par une.").first()).toBeVisible();
  await shot(page, "3-lot");
  const context = await browser.newContext({ locale: "fr-FR" });
  const audit = await context.newPage();
  await login(audit, "auditor");
  await audit.goto("/anomalies?state=all");
  await expect(audit.getByTestId("anomaly-row").first()).toBeVisible();
  await expect(audit.getByLabel("Tout sélectionner sur la page")).toHaveCount(0);
  await audit.getByRole("button", { name: /^Détail :/ }).first().click();
  await expect(audit.getByTestId("anomaly-detail")).toBeVisible();
  await expect(audit.getByTestId("start-anomaly")).toHaveCount(0);
  await context.close();
  await console_.assertNone();
});

for (const [name, size, scheme] of [["4-sombre", { width: 1440, height: 900 }, "dark"], ["5-mobile", { width: 390, height: 844 }, "light"], ["6-tablette-sombre", { width: 820, height: 1180 }, "dark"]] as const) {
  test(`affichage ${name} : lisible, accessible, sans débordement`, async ({ browser }, info) => {
    const context = await browser.newContext({ viewport: size, colorScheme: scheme, locale: "fr-FR" });
    const page = await context.newPage();
    const console_ = watchConsole(page, info);
    await login(page, "validator");
    await page.goto("/anomalies?state=all");
    await expect(page.getByTestId("anomaly-row").first()).toBeVisible();
    if (scheme === "dark") await expect(page.locator("html")).toHaveClass(/dark/);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "débordement horizontal de la page").toBeLessThanOrEqual(1);
    await accessible(page, name);
    await shot(page, name);
    await console_.assertNone();
    await context.close();
  });
}
