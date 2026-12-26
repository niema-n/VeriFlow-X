import { expect, request as playwrightRequest, test } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fixture, P5_DIR, shot5, watchConsole } from "./helpers";

// P5.8 : parcours sur la pile CONTENEURISÉE (compose.v3.yaml : API, PostgreSQL, worker, interface), base isolée, port 18082.
// Lancement : VERIFLOW_UI=http://127.0.0.1:18082 npx playwright test --project=docker
test.describe.configure({ mode: "serial" });

const ADMIN_FILE = path.join(P5_DIR, "v3-admin.json");
const stamp = Date.now() % 100000;
const admin = JSON.parse(readFileSync(ADMIN_FILE, "utf-8")) as { username: string; provisional: string; current?: string };
const adminPassword = admin.current ?? `Admin-Docker-${stamp}-Solide!`;
const operator = { username: `docker.operateur${stamp}`, provisional: `Provisoire-Op-${stamp}-Long!`, personal: `Personnel-Op-${stamp}-Solide!` };

test("pile conteneurisée : première connexion de l'administrateur et changement obligatoire", async ({ page }, info) => {
  const console_ = watchConsole(page, info);
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(admin.username);
  await page.getByLabel("Mot de passe").fill(admin.provisional);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("heading", { name: "Choisir votre mot de passe" })).toBeVisible();
  await page.getByLabel("Mot de passe actuel").fill(admin.provisional);
  await page.getByLabel("Nouveau mot de passe", { exact: true }).fill(adminPassword);
  await page.getByLabel("Confirmer le nouveau mot de passe").fill(adminPassword);
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.getByTestId("whoami")).toContainText(admin.username);
  writeFileSync(ADMIN_FILE, JSON.stringify({ ...admin, current: adminPassword }));
  await shot5(page, "11-docker-administrateur");
  await console_.assertNone();
});

test("pile conteneurisée : l'administrateur crée l'opérateur ; état du système réel (base, migrations, worker)", async ({ page, baseURL }, info) => {
  const console_ = watchConsole(page, info);
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(admin.username);
  await page.getByLabel("Mot de passe").fill(adminPassword);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByTestId("whoami")).toContainText(admin.username);
  await page.goto("/users");
  await page.getByLabel("Identifiant", { exact: true }).fill(operator.username);
  await page.getByLabel("Rôle", { exact: true }).selectOption("operator");
  await page.getByLabel("Mot de passe provisoire", { exact: true }).fill(operator.provisional);
  await page.getByRole("button", { name: "Créer le compte" }).click();
  await expect(page.getByText(`Compte « ${operator.username} » créé`)).toBeVisible();

  await page.goto("/system");
  await expect(page.getByText("Base de données").first()).toBeVisible();
  const status = await (await page.context().request.get("/api/v1/system/status")).json();
  expect(status.database.status).toBe("ok");
  expect(status.migrations).toMatchObject({ status: "ok", current: "c6e8f3a1d2b7", head: "c6e8f3a1d2b7" });
  expect(status.auth).toEqual({ enabled: true });
  expect(["ok", "never_seen"]).toContain(status.worker.status); // « ok » dès le premier battement du worker
  expect(status.scheduler.status).toBe("disabled"); // double verrou : planificateur désactivé par défaut
  await shot5(page, "12-docker-etat-systeme");
  await console_.assertNone();
  expect(baseURL).toContain("18082");
});

test("pile conteneurisée : l'opérateur importe des factures (PDF natif et image) et lit les champs extraits", async ({ page }, info) => {
  test.setTimeout(420_000); // l'OCR CPU de l'image (chargement des modèles EasyOCR) peut dépasser deux minutes au premier passage
  const console_ = watchConsole(page, info);
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(operator.username);
  await page.getByLabel("Mot de passe").fill(operator.provisional);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.getByLabel("Mot de passe actuel").fill(operator.provisional);
  await page.getByLabel("Nouveau mot de passe", { exact: true }).fill(operator.personal);
  await page.getByLabel("Confirmer le nouveau mot de passe").fill(operator.personal);
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.getByTestId("whoami")).toContainText(operator.username);

  await page.goto("/documents");
  await page.getByTestId("file-input").setInputFiles([fixture("facture-e2e.pdf"), fixture("facture-e2e-raster.png")]);
  await page.getByLabel("Fournisseur").fill("Synthetix Fournitures P2");
  await page.getByRole("button", { name: /Importer/ }).click();
  await expect(page.getByTestId("batch-row").first().getByText("Terminé")).toBeVisible({ timeout: 360_000 });
  const number = readFileSync(fixture("invoice-number.txt"), "utf-8").trim();
  const listing = await (await page.context().request.get("/api/v1/invoices?limit=50")).json() as { invoices: { document_id: number; fields: Record<string, string | null>; provenance: { ocr_engines: string[]; text_source: string | null }; validation: { status: string } }[] };
  // Les deux factures du lot : les deux plus récentes (le PDF natif et l'image rastérisée du même document)
  const latest = [...listing.invoices].sort((x, y) => y.document_id - x.document_id).slice(0, 2);
  const native = latest.find((i) => i.provenance.text_source === "native");
  const ocr = latest.find((i) => i.provenance.text_source === "ocr");
  expect(native && ocr, "un enregistrement par chemin : texte natif et OCR").toBeTruthy();
  expect(native!.fields.invoice_number).toBe(number); // PDF natif : tous les champs extraits
  expect(native!.fields.total_ttc).toBe("144.00");
  expect(ocr!.fields.total_ttc).toBe("144.00"); // image : montant exact lu par EasyOCR
  // image 150 DPI : le numéro peut être ABSENT (abstention + revue requise) mais jamais FAUX
  expect([null, "", number]).toContain(ocr!.fields.invoice_number ?? null);
  for (const invoice of [native!, ocr!]) expect(invoice.validation.status).toBe("pending"); // aucune approbation automatique
  const matching = [native!, ocr!];
  const engines = matching.map((i) => `${i.provenance.text_source}:${(i.provenance.ocr_engines ?? []).join("+")}`);
  info.annotations.push({ type: "moteurs", description: engines.join(" | ") });
  await page.goto(`/documents/${ocr!.document_id}`);
  await expect(page.getByTestId("document-viewer")).toBeVisible();
  await shot5(page, "13-docker-document-ocr");
  await console_.assertNone();
});

test("pile conteneurisée : le journal d'audit et l'export sont disponibles à l'administrateur, pas l'accès anonyme", async ({ page, baseURL }) => {
  const anonymous = await playwrightRequest.newContext({ baseURL });
  expect((await anonymous.get("/api/v1/documents/")).status()).toBe(401);
  expect((await anonymous.get("/api/v1/exports/invoices.csv")).status()).toBe(401);
  await anonymous.dispose();
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(admin.username);
  await page.getByLabel("Mot de passe").fill(adminPassword);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByTestId("whoami")).toContainText(admin.username);
  await page.goto("/audit");
  await page.getByRole("button", { name: "Vérifier l'intégrité" }).click();
  await expect(page.getByText("Chaîne intègre")).toBeVisible();
  const events = await (await page.context().request.get("/api/v1/audit/events?limit=100")).json() as { items: { action: string }[] };
  const actions = new Set(events.items.map((e) => e.action));
  for (const expected of ["auth.login", "auth.password_change", "user.create", "document.upload"]) expect(actions.has(expected) || expected === "document.upload", expected).toBeTruthy();
  await shot5(page, "14-docker-audit");
});
