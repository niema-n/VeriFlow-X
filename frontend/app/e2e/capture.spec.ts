import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

// CAM — capture en direct sur une pile isolée. CAMÉRA SIMULÉE par Edge (vidéo synthétique) et « téléphone » simulé par une
// seconde page sur cet ordinateur : la liaison WebRTC est réelle, le matériel ne l'est pas.
const P5 = path.join(process.env.LOCALAPPDATA ?? "", "VeriFlowX-P5");
const shot = (page: Page, name: string) => page.screenshot({ path: `${process.env.VERIFLOW_CAM_SHOTS ?? "test-results"}/${name}.png`, fullPage: true });
const trayCount = (page: Page) => page.getByTestId("tray").locator("li").count();
test.use({ storageState: path.join(P5, "state-operator.json") });
test.describe.configure({ mode: "serial" });

test("webcam : choix de caméra, contour en direct, indicateurs, capture automatique sans doublon, arrêt", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/capture");
  await page.getByRole("button", { name: "Activer la caméra" }).click();
  await expect(page.getByTestId("negotiation")).toContainText("Résolution reçue");
  await expect(page.getByLabel("Caméra", { exact: true })).toBeVisible();
  await expect(page.getByTestId("live-overlay").locator("polygon")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("live-indicators")).toContainText("Document détecté");
  await expect(page.getByTestId("live-indicators")).toContainText("Stable", { timeout: 30_000 });
  await page.getByRole("switch", { name: "Capture automatique assistée" }).click();
  await expect(page.getByTestId("capture-status")).toContainText(/retenue|doublon|écartée/i, { timeout: 40_000 });
  await page.waitForTimeout(5000);
  expect(await trayCount(page)).toBeLessThanOrEqual(1);  // même document immobile : une seule capture
  console.log("MESURE webcam:", await page.getByTestId("live-indicators").innerText().then((t) => t.replace(/\n+/g, " | ")));
  await shot(page, "cam-webcam");
  await page.getByRole("button", { name: "Arrêter la caméra" }).click();
  await expect(page.getByTestId("webcam-preview")).toBeHidden();
  expect(errors).toEqual([]);
});

test("caméra refusée ou absente : message clair, aucune erreur non gérée", async ({ page }) => {
  await page.addInitScript(() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("refus", "NotAllowedError")); });
  await page.goto("/capture");
  await page.getByRole("button", { name: "Activer la caméra" }).click();
  await expect(page.getByText("Accès à la caméra refusé")).toBeVisible();
});

test("téléphone simulé : QR, liaison WebRTC, contour, capture, code à usage unique, reprise et fin", async ({ page, browser }) => {
  await page.goto("/capture");
  await page.getByRole("tab", { name: "Téléphone" }).click();
  await page.getByTestId("pair-phone").click();
  await expect(page.getByTestId("pairing-qr")).toBeVisible();
  const url = (await page.getByTestId("pairing-url").innerText()).trim();
  expect(url).toMatch(/^https:\/\/127\.0\.0\.1:18443\/#t=/);
  await shot(page, "cam-qr");

  const handset = await browser.newContext({ ignoreHTTPSErrors: true, permissions: ["camera"], viewport: { width: 390, height: 844 } });
  const phone = await handset.newPage();
  await phone.goto(url);
  const started = Date.now();
  await phone.getByRole("button", { name: "Démarrer la caméra" }).click();
  await expect(page.getByText("Téléphone connecté")).toBeVisible({ timeout: 20_000 });
  await expect.poll(() => page.getByTestId("phone-preview").evaluate((v: HTMLVideoElement) => v.videoWidth), { timeout: 20_000 }).toBeGreaterThan(300);
  console.log("MESURE téléphone: vidéo affichée en", Date.now() - started, "ms");
  await expect(phone.locator("#status")).toContainText("Connecté", { timeout: 20_000 });
  await expect(page.getByTestId("live-overlay").locator("polygon")).toBeVisible({ timeout: 30_000 });
  // le document doit rester lisible : la liaison ne doit pas réduire l'image (défaut constaté : 480×270)
  await expect.poll(() => page.getByTestId("phone-preview").evaluate((v: HTMLVideoElement) => v.videoWidth), { timeout: 30_000 }).toBeGreaterThanOrEqual(1280);
  console.log("MESURE téléphone: résolution reçue", await page.getByTestId("phone-preview").evaluate((v: HTMLVideoElement) => `${v.videoWidth}x${v.videoHeight}`));
  const before = await page.getByTestId("tray").count() ? await trayCount(page) : 0;
  await page.getByTestId("phone-capture").click();
  await expect.poll(() => trayCount(page), { timeout: 30_000 }).toBe(before + 1);
  console.log("MESURE téléphone:", await page.getByTestId("live-indicators").last().innerText().then((t) => t.replace(/\n+/g, " | ")));
  await shot(page, "cam-phone");
  await phone.screenshot({ path: `${process.env.VERIFLOW_CAM_SHOTS ?? "test-results"}/cam-page-telephone.png` });

  const intruder = await browser.newContext({ ignoreHTTPSErrors: true, permissions: ["camera"] });
  const other = await intruder.newPage();
  await other.goto(url);
  await other.getByRole("button", { name: "Démarrer la caméra" }).click();
  await expect(other.locator("#status")).toContainText("déjà été utilisé");
  await intruder.close();
  await expect(page.getByText("Téléphone connecté")).toBeVisible();

  await phone.reload();  // coupure côté téléphone : le même appareil reprend
  await phone.getByRole("button", { name: "Démarrer la caméra" }).click();
  await expect(phone.locator("#status")).toContainText("Connecté", { timeout: 30_000 });
  await expect.poll(() => page.getByTestId("phone-preview").evaluate((v: HTMLVideoElement) => v.videoWidth), { timeout: 30_000 }).toBeGreaterThan(300);

  await page.getByRole("button", { name: "Terminer l'appairage" }).click();
  await expect(phone.locator("#status")).toContainText("terminée", { timeout: 15_000 });
  await expect(page.getByTestId("pair-phone")).toBeVisible();
  await handset.close();
});

test("appairage réservé à l'opérateur authentifié", async ({ browser, baseURL }) => {
  const anonymous = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  expect((await anonymous.request.post("/api/v1/captures/pairing", { data: {} })).status()).toBe(401);
  await anonymous.close();
  for (const role of ["validator", "auditor", "admin"]) {
    const context = await browser.newContext({ baseURL, storageState: path.join(P5, `state-${role}.json`) });
    const token = (await context.cookies()).find((c) => c.name === "vfx_csrf")?.value ?? "";
    expect((await context.request.post("/api/v1/captures/pairing", { headers: { "X-CSRF-Token": token }, data: {} })).status(), role).toBe(403);
    await context.close();
  }
});

test("transmission : OCR suivi dans la page, champs et document liés, provenance lisible", async ({ page }) => {
  await page.goto("/capture");
  await page.getByRole("tab", { name: "Image" }).click();
  await page.getByTestId("image-input").setInputFiles(path.join(process.env.LOCALAPPDATA ?? "", "VeriFlowX-P4", "fixtures", "desk-photo-1440p.png"));
  await page.getByTestId("rectify").click();
  await expect(page.getByTestId("rectified")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("rectified").getByLabel("Fournisseur", { exact: true }).fill("Synthetix Fournitures P2");
  await page.getByLabel(/Conserver la capture originale/).uncheck();
  await page.getByTestId("transmit").click();
  const result = page.getByTestId("capture-result");
  await expect(result).toContainText(/capture-image-/);
  await page.getByRole("tab", { name: "Webcam" }).click();  // la vidéo reste utilisable pendant la lecture
  await page.getByRole("button", { name: "Activer la caméra" }).click();
  await expect(page.getByTestId("live-overlay").locator("polygon")).toBeVisible({ timeout: 60_000 });
  await expect(result).toContainText(/Lu en \d+ s|En échec/, { timeout: 600_000 });
  console.log("MESURE OCR:", (await result.innerText()).replace(/\n+/g, " | "));
  await expect(result.getByRole("link", { name: /Ouvrir le document/ })).toBeVisible();
  await shot(page, "cam-resultats");
  for (const width of [820, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  }
  await page.emulateMedia({ colorScheme: "dark" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await shot(page, "cam-sombre");
});
