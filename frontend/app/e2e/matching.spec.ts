/**
 * Smart Matching dans le navigateur, sur une pile isolée (API + proxy + PostgreSQL jetable).
 * Variables : VERIFLOW_UI, VERIFLOW_MATCHING_E2E (dossier des PDF synthétiques et du mot de passe aléatoire pw.txt).
 */
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { csrfHeaders, watchConsole } from "./helpers";

const DIR = process.env.VERIFLOW_MATCHING_E2E ?? "";
const password = () => readFileSync(path.join(DIR, "pw.txt"), "utf-8").trim();
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(DIR, `${name}.png`), fullPage: true });
test.describe.configure({ mode: "serial" });

async function login(page: Page, role: "operator" | "validator" | "auditor") {
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(`e2e_${role}`);
  await page.getByLabel("Mot de passe").fill(password());
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("button", { name: "Se déconnecter" })).toBeVisible();
}

const ids: Record<string, number> = {};

test("opérateur : import, sélection automatique, rapprochement cohérent et enregistrement", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "operator");
  for (const prefix of ["ok", "ecart"]) {
    for (const [kind, type] of [["facture", "invoice"], ["commande", "purchase_order"], ["livraison", "delivery_note"]] as const) {
      const response = await page.request.post("/api/v1/documents/upload", {
        headers: await csrfHeaders(page.request),
        multipart: { document_type: type, supplier: `Essai ${prefix} ${kind}`, file: { name: `${prefix}-${kind}.pdf`, mimeType: "application/pdf", buffer: readFileSync(path.join(DIR, `${prefix}-${kind}.pdf`)) } },
      });
      expect(response.status(), await response.text()).toBe(201);
      ids[`${prefix}-${kind}`] = ((await response.json()) as { id: number }).id;
    }
  }
  await page.goto("/matching");
  await page.getByLabel("Facture", { exact: true }).selectOption(String(ids["ok-facture"]));
  await page.getByTestId("suggest-matching").click();
  await expect(page.getByText("Documents sélectionnés")).toBeVisible();
  await expect(page.getByLabel("Bon de commande")).toHaveValue(String(ids["ok-commande"]));
  await expect(page.getByLabel(`#${ids["ok-livraison"]} · Essai ok livraison`)).toBeChecked();
  await page.getByTestId("run-matching").click();
  await expect(page.getByTestId("matching-result")).toBeVisible();
  await expect(page.getByText("Aucune anomalie de rapprochement")).toBeVisible();
  await expect(page.getByText("Approbation financière : aucune")).toBeVisible();
  await expect(page.getByTestId("matching-line")).toHaveCount(2);
  await page.getByRole("button", { name: "Explication de la ligne 1" }).click();
  await expect(page.getByText(/Référence prouvée/)).toBeVisible();
  await shot(page, "1-coherent");
  await page.getByTestId("record-matching").click();
  await expect(page.getByTestId("record-matching")).toHaveText("Résultat enregistré");
  await console_.assertNone();
});

test("opérateur : lot automatique, écarts expliqués, anomalies, pas de décision", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "operator");
  await page.goto("/matching");
  await page.getByRole("tab", { name: "Traitement par lots" }).click();
  await page.getByTestId("batch-matching").click();
  await expect(page.getByTestId("batch-row")).toHaveCount(1);
  await expect(page.getByTestId("batch-row")).toContainText("Écarts constatés");
  await shot(page, "2-lot");
  await page.getByTestId("batch-row").getByRole("button", { name: "Consulter" }).click();
  await expect(page.getByTestId("matching-detail")).toBeVisible();
  await expect(page.getByTestId("matching-anomalies")).toContainText("Écart de prix unitaire");
  await expect(page.getByTestId("matching-anomalies")).toContainText("Facturé différent du livré");
  await expect(page.getByText(/réservés au rôle « validateur »/)).toBeVisible();
  await expect(page.getByTestId("approve-matching")).toHaveCount(0);
  await page.goto("/anomalies?kind=matching");
  await expect(page.getByTestId("anomaly-row").first()).toBeVisible();
  await shot(page, "3-anomalies");
  await console_.assertNone();
});

test("validateur : recherche, dérogation justifiée, traçabilité ; le tableau de bord suit", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "validator");
  await page.goto("/matching");
  await page.getByRole("tab", { name: "Historique" }).click();
  await expect(page.getByTestId("matching-run-row")).toHaveCount(2);
  await page.getByLabel("Résultat").selectOption("discrepancies");
  await expect(page.getByTestId("matching-run-row")).toHaveCount(1);
  await page.getByLabel("Recherche").fill(`#${ids["ok-facture"]}`);
  await expect(page.getByText("Aucun rapprochement enregistré ne correspond.")).toBeVisible();
  await page.getByLabel("Recherche").fill("");
  await page.getByRole("button", { name: `Consulter le rapprochement de la facture ${ids["ecart-facture"]}` }).click();
  const approve = page.getByTestId("approve-matching");
  await expect(approve).toHaveText("Valider par dérogation");
  await expect(approve).toBeDisabled();
  await page.getByLabel("Justification").fill("Accord écrit du fournisseur sur le nouveau tarif");
  await approve.click();
  await expect(page.getByRole("list", { name: "Historique des décisions" })).toContainText("Validé par e2e_validator (dérogation)");
  await shot(page, "4-derogation");
  await page.goto("/anomalies");
  await expect(page.getByRole("heading", { name: "Centre des anomalies" })).toBeVisible();
  await page.goto("/anomalies?kind=matching");
  await expect(page.getByTestId("anomaly-row")).toHaveCount(0);
  await page.goto("/");
  await expect(page.getByTestId("matching-lines")).toContainText("Lignes comparées : 4");
  await console_.assertNone();
});

test("auditeur : consultation seule", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await login(page, "auditor");
  const listing = await page.request.get("/api/v1/matching/runs");
  expect(listing.status()).toBe(200);
  expect((await page.request.post("/api/v1/matching/batch", { headers: await csrfHeaders(page.request), data: {} })).status()).toBe(403);
  await console_.assertNone();
});

for (const [name, size, scheme] of [["5-sombre", { width: 1440, height: 900 }, "dark"], ["6-mobile", { width: 390, height: 844 }, "light"], ["7-tablette-sombre", { width: 820, height: 1180 }, "dark"]] as const) {
  test(`affichage ${name} : lisible, sans débordement horizontal`, async ({ browser }, info) => {
    const context = await browser.newContext({ viewport: size, colorScheme: scheme, locale: "fr-FR" });
    const page = await context.newPage();
    const console_ = watchConsole(page, info);
    await login(page, "validator");
    await page.goto("/matching");
    await page.getByRole("tab", { name: "Historique" }).click();
    await page.getByRole("button", { name: `Consulter le rapprochement de la facture ${ids["ecart-facture"]}` }).click();
    await expect(page.getByTestId("matching-result")).toBeVisible();
    if (scheme === "dark") await expect(page.locator("html")).toHaveClass(/dark/);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "débordement horizontal de la page").toBeLessThanOrEqual(1);
    await shot(page, name);
    await console_.assertNone();
    await context.close();
  });
}
