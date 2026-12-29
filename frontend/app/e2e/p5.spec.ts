import AxeBuilder from "@axe-core/playwright";
import { expect, request as playwrightRequest, test, type Page } from "@playwright/test";
import { asRole, credentials, csrfHeaders, shot5, statePath, watchConsole, type Role } from "./helpers";

// Qualification de sécurité P5 sur l'application RÉELLE (proxy + API + PostgreSQL isolé) avec authentification activée.
test.describe.configure({ mode: "serial" });

interface Invoice { invoice_id: number; document_id: number; fields: Record<string, string | null>; validation: { status: string; requires_review?: boolean; human_corrections: unknown[] }; anomalies: unknown[] }
const stamp = Date.now() % 100000;
const provisional = `Provisoire-${stamp}-Long!`;
const personal = `Personnel-${stamp}-Solide!`;
const newUser = `e2e.nouveau${stamp}`;

async function login(page: Page, username: string, password: string) {
  await page.goto("/");
  await page.getByLabel("Identifiant").fill(username);
  await page.getByLabel("Mot de passe").fill(password);
  await page.getByRole("button", { name: "Se connecter" }).click();
}

async function noSeriousA11y(page: Page, label: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" ; ")}`), `Accessibilité (${label})`).toEqual([]);
}

test("anonyme : écran de connexion, aucune donnée, API fermée, cookies durcis", async ({ browser, baseURL }, info) => {
  const context = await browser.newContext({ baseURL: baseURL!, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const console_ = watchConsole(page, info);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Navigation principale" })).toHaveCount(0);
  await page.goto("/documents/1");
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
  expect(await page.locator("body").innerText()).not.toMatch(/F2026|Facture/);
  await shot5(page, "01-connexion");
  await noSeriousA11y(page, "connexion");

  const anonymous = await playwrightRequest.newContext({ baseURL });
  for (const url of ["/api/v1/documents/", "/api/v1/invoices", "/api/v1/exports/invoices.csv", "/api/v1/exports/invoices.json", "/api/v1/system/status", "/api/v1/audit/events", "/api/v1/users", "/api/v1/connectors", "/api/v1/stream/recent"]) {
    expect((await anonymous.get(url)).status(), url).toBe(401);
  }
  expect((await anonymous.get("/api/v1/health/ready")).status()).toBe(200);
  expect((await anonymous.get("/openapi.json")).status()).toBe(404);

  const login_ = await anonymous.post("/api/v1/auth/login", { data: credentials("auditor") });
  const cookies = login_.headersArray().filter((h) => h.name.toLowerCase() === "set-cookie").map((h) => h.value);
  const session = cookies.find((c) => c.startsWith("vfx_session="))!;
  expect(session).toMatch(/HttpOnly/i);
  expect(session).toMatch(/SameSite=Lax/i);
  expect(cookies.find((c) => c.startsWith("vfx_csrf="))).not.toMatch(/HttpOnly/i);
  expect(await login_.text()).not.toContain(session.split(";")[0].split("=")[1]); // le jeton n'est jamais dans le corps
  await anonymous.dispose();
  await console_.assertNone();
  await context.close();
});

test("connexion : échec générique, mot de passe vidé, succès et identité affichée", async ({ browser, baseURL }, info) => {
  const context = await browser.newContext({ baseURL: baseURL!, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const console_ = watchConsole(page, info);
  await login(page, "e2e.operator", "mot-de-passe-faux-123");
  await expect(page.getByText("Identifiant ou mot de passe incorrect.")).toBeVisible();
  await expect(page.getByLabel("Mot de passe")).toHaveValue("");
  await login(page, `inconnu.${stamp}`, "mot-de-passe-faux-123");
  await expect(page.getByText("Identifiant ou mot de passe incorrect.")).toBeVisible(); // même message : pas d'énumération
  const operator = credentials("operator");
  await login(page, operator.username, operator.password);
  await expect(page.getByTestId("whoami")).toContainText("e2e.operator");
  await expect(page.getByTestId("whoami")).toContainText("Opérateur");
  expect(await page.evaluate(() => document.cookie)).not.toContain("vfx_session"); // HttpOnly : invisible du JavaScript
  await shot5(page, "02-operateur-connecte");
  await page.getByRole("button", { name: "Se déconnecter" }).click();
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
  expect((await context.cookies()).some((c) => c.name === "vfx_session")).toBe(false); // cookie de session supprimé à la déconnexion
  await page.goto("/documents");
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible(); // une page protégée ne s'ouvre plus
  await console_.assertNone();
  await context.close();
});

const MENU: Record<Role, { visible: string[]; hidden: string[] }> = {
  admin: { visible: ["Intégrations", "État du système", "Journal d'audit", "Utilisateurs"], hidden: ["Capture caméra / vidéo", "Smart Matching"] },
  operator: { visible: ["Documents", "Capture caméra / vidéo", "Smart Matching", "Intégrations"], hidden: ["Utilisateurs", "Journal d'audit", "État du système"] },
  validator: { visible: ["Documents", "Smart Matching", "Anomalies"], hidden: ["Capture caméra / vidéo", "Utilisateurs", "Journal d'audit"] },
  auditor: { visible: ["Documents", "Journal d'audit", "État du système"], hidden: ["Capture caméra / vidéo", "Smart Matching", "Utilisateurs"] },
};

for (const role of ["admin", "operator", "validator", "auditor"] as const) {
  test(`rôle ${role} : menu et accès directs`, async ({ browser }, info) => {
    const session = await asRole(browser, role);
    const { page, request } = session;
    const console_ = watchConsole(page, info);
    await page.goto("/");
    const nav = page.getByRole("navigation", { name: "Navigation principale" });
    for (const label of MENU[role].visible) await expect(nav.getByRole("link", { name: label })).toBeVisible();
    for (const label of MENU[role].hidden) await expect(nav.getByRole("link", { name: label })).toHaveCount(0);
    await shot5(page, `03-menu-${role}`);
    // l'accès direct par URL à un écran réservé n'ouvre rien
    if (role !== "admin") {
      await page.goto("/users");
      await expect(page.getByRole("heading", { name: "Utilisateurs et rôles" })).toHaveCount(0);
    }
    // l'API refuse côté serveur, indépendamment de ce que l'interface affiche (CSRF fourni pour isoler le refus de permission)
    const csrf = await csrfHeaders(request);
    const status = async (method: "get" | "post" | "patch", url: string, data: unknown = {}) =>
      (await request[method](url, method === "get" ? undefined : { headers: csrf, data })).status();
    const expectations: Record<Role, [string, "get" | "post" | "patch", string, number][]> = {
      operator: [["utilisateurs", "get", "/api/v1/users", 403], ["audit", "get", "/api/v1/audit/events", 403], ["export", "get", "/api/v1/exports/invoices.json", 403], ["approbation", "post", "/api/v1/invoices/1/approve", 403], ["connecteur", "post", "/api/v1/connectors", 403], ["factures (lecture)", "get", "/api/v1/invoices", 200]],
      validator: [["import", "post", "/api/v1/batches", 403], ["système", "get", "/api/v1/system/status", 403], ["capture", "post", "/api/v1/captures/video", 403], ["export", "get", "/api/v1/exports/invoices.csv", 200]],
      auditor: [["connecteur", "post", "/api/v1/connectors", 403], ["correction", "patch", "/api/v1/invoices/1/correct", 403], ["approbation", "post", "/api/v1/invoices/1/reject", 403], ["audit", "get", "/api/v1/audit/events", 200], ["système", "get", "/api/v1/system/status", 200], ["export", "get", "/api/v1/exports/invoices.csv", 200]],
      admin: [["approbation", "post", "/api/v1/invoices/1/approve", 403], ["correction", "patch", "/api/v1/invoices/1/correct", 403], ["import", "post", "/api/v1/batches", 403], ["utilisateurs", "get", "/api/v1/users", 200], ["audit", "get", "/api/v1/audit/events", 200]],
    };
    for (const [label, method, url, expected] of expectations[role]) expect(await status(method, url), `${role} ${label}`).toBe(expected);
    await console_.assertNone();
    await session.close();
  });
}

test("CSRF et origine : requêtes qui modifient l'état refusées sans jeton ou d'une autre origine", async ({ browser }) => {
  const session = await asRole(browser, "operator");
  const { request } = session;
  expect((await request.post("/api/v1/matching/preview", { data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/matching/preview", { headers: { "X-CSRF-Token": "forge" }, data: {} })).status()).toBe(403);
  const token = (await csrfHeaders(request))["X-CSRF-Token"];
  expect((await request.post("/api/v1/matching/preview", { headers: { "X-CSRF-Token": token, Origin: "http://evil.example" }, data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/matching/preview", { headers: { "X-CSRF-Token": token, "Sec-Fetch-Site": "cross-site" }, data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/matching/preview", { headers: { "X-CSRF-Token": token }, data: {} })).status()).not.toBe(403);
  await session.close();
});

test("administrateur : créer un compte, mot de passe provisoire, changement obligatoire, révocation de sessions", async ({ browser, baseURL }, info) => {
  const admin = await asRole(browser, "admin");
  const console_ = watchConsole(admin.page, info);
  await admin.page.goto("/users");
  await expect(admin.page.getByRole("heading", { name: "Utilisateurs et rôles" })).toBeVisible();
  await admin.page.getByLabel("Identifiant", { exact: true }).fill(newUser);
  await admin.page.getByLabel("Rôle", { exact: true }).selectOption("operator");
  await admin.page.getByLabel("Mot de passe provisoire", { exact: true }).fill("court");
  await admin.page.getByRole("button", { name: "Créer le compte" }).click();
  await expect(admin.page.getByText("Création refusée")).toBeVisible(); // politique appliquée par le serveur
  await admin.page.getByLabel("Mot de passe provisoire", { exact: true }).fill(provisional);
  await admin.page.getByRole("button", { name: "Créer le compte" }).click();
  await expect(admin.page.getByText(`Compte « ${newUser} » créé`)).toBeVisible();
  await expect(admin.page.getByRole("row", { name: new RegExp(newUser) }).getByText("mot de passe provisoire")).toBeVisible();
  await admin.page.evaluate(() => window.scrollTo(0, 0));
  await admin.page.getByRole("heading", { name: "Utilisateurs et rôles" }).scrollIntoViewIfNeeded();
  await shot5(admin.page, "04-administration-utilisateurs");
  await noSeriousA11y(admin.page, "utilisateurs");

  // première connexion : changement obligatoire avant tout accès
  const context = await browser.newContext({ baseURL: baseURL!, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await login(page, newUser, provisional);
  await expect(page.getByRole("heading", { name: "Choisir votre mot de passe" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Navigation principale" })).toHaveCount(0);
  expect(((await page.context().request.get("/api/v1/documents/")).status())).toBe(403); // l'API bloque aussi, pas seulement l'écran
  await shot5(page, "05-changement-obligatoire");
  await page.getByLabel("Mot de passe actuel").fill(provisional);
  await page.getByLabel("Nouveau mot de passe", { exact: true }).fill("court");
  await page.getByLabel("Confirmer le nouveau mot de passe").fill("court");
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.getByText("12 caractères minimum.")).toBeVisible();
  await page.getByLabel("Nouveau mot de passe", { exact: true }).fill(personal);
  await page.getByLabel("Confirmer le nouveau mot de passe").fill(personal);
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.getByTestId("whoami")).toContainText(newUser);

  // révocation par l'administrateur : la session ouverte tombe, sans action de l'utilisateur
  await admin.page.getByRole("button", { name: `Fermer les sessions de ${newUser}` }).click();
  await expect(admin.page.getByText(/session\(s\) fermée\(s\)/)).toBeVisible();
  await page.goto("/documents");
  await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
  await shot5(page, "06-session-revoquee");
  // un compte désactivé ne peut plus ouvrir de session
  await admin.page.getByRole("row", { name: new RegExp(newUser) }).getByRole("button", { name: "Désactiver" }).click();
  await expect(admin.page.getByText("Compte désactivé")).toBeVisible();
  await login(page, newUser, personal);
  await expect(page.getByText("Identifiant ou mot de passe incorrect.")).toBeVisible();
  await console_.assertNone();
  await context.close();
  await admin.close();
});

test("verrouillage après échecs répétés, même avec le bon mot de passe", async ({ baseURL }) => {
  // compte jetable : les comptes de test e2e.* ne sont jamais verrouillés
  const api = await playwrightRequest.newContext({ baseURL });
  const target = `e2e.verrou${stamp}`;
  const adminApi = await playwrightRequest.newContext({ baseURL, storageState: statePath("admin") });
  const created = await adminApi.post("/api/v1/users", { headers: await csrfHeaders(adminApi), data: { username: target, role: "auditor", initial_password: provisional } });
  expect(created.status()).toBe(201);
  const codes: number[] = [];
  for (let i = 0; i < 6; i++) codes.push((await api.post("/api/v1/auth/login", { data: { username: target, password: `faux-${i}-mot-de-passe` } })).status());
  expect(codes.slice(0, 5)).toEqual([401, 401, 401, 401, 401]);
  expect(codes[5]).toBe(429);
  const locked = await api.post("/api/v1/auth/login", { data: { username: target, password: provisional } });
  expect(locked.status()).toBe(429);
  expect(Number(locked.headers()["retry-after"])).toBeGreaterThan(0);
  await adminApi.dispose();
  await api.dispose();
});

test("approbation humaine : validateur seul, motif obligatoire, séparation des tâches, trace d'audit", async ({ browser }, info) => {
  const operator = await asRole(browser, "operator");
  const list = await (await operator.request.get("/api/v1/invoices?limit=200")).json() as { invoices: Invoice[] };
  const eligible = list.invoices.filter((i) => i.validation.status === "pending" && !i.validation.requires_review && i.anomalies.length === 0 && i.validation.human_corrections.length === 0 && i.fields.invoice_number?.startsWith("F2026E"));
  expect(eligible.length, "factures cohérentes en attente (données de test)").toBeGreaterThanOrEqual(2);
  const [toApprove, toSelfApprove] = [eligible[eligible.length - 1], eligible[eligible.length - 2]];

  // un opérateur voit pourquoi il ne peut pas décider
  await operator.page.goto(`/documents/${toApprove.document_id}`);
  await operator.page.getByRole("tab", { name: "Revue humaine" }).click();
  await expect(operator.page.getByText("Décision réservée aux validateurs")).toBeVisible();
  await expect(operator.page.getByRole("button", { name: /^(Approuver|Rejeter)$/ })).toHaveCount(0);
  // Le refus doit être créé par ce parcours, pas hérité d'une ancienne campagne.
  const denied = await operator.request.post(`/api/v1/invoices/${toApprove.invoice_id}/approve`, {
    headers: await csrfHeaders(operator.request), data: { decision_reason: "Vérification du refus opérateur" },
  });
  expect(denied.status()).toBe(403);
  await operator.close();

  const validator = await asRole(browser, "validator");
  const console_ = watchConsole(validator.page, info);
  const { page } = validator;
  await page.goto(`/documents/${toApprove.document_id}`);
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  await page.getByRole("button", { name: "Approuver" }).click();
  await expect(page.getByText(/motif de décision est obligatoire/)).toBeVisible();
  await shot5(page, "07-decision-validateur");
  await page.getByLabel(/Motif de la décision/).fill("Facture vérifiée sur la pièce d'origine (test e2e P5)");
  await page.getByRole("button", { name: "Approuver" }).click();
  await expect(page.getByText("Facture approuvée").first()).toBeVisible();
  const approved = (await (await validator.request.get("/api/v1/invoices?limit=200")).json() as { invoices: Invoice[] }).invoices.find((i) => i.invoice_id === toApprove.invoice_id)!;
  expect(approved.validation.status).toBe("approved");

  // séparation des tâches : le validateur qui a corrigé ne peut pas approuver la même facture
  const correction = await validator.request.patch(`/api/v1/invoices/${toSelfApprove.invoice_id}/correct`, { headers: await csrfHeaders(validator.request), data: { field_name: "customer_name", new_value: `Client contrôlé ${stamp}`, reason: "correction de test (séparation des tâches)" } });
  expect(correction.ok()).toBeTruthy();
  await page.goto(`/documents/${toSelfApprove.document_id}`);
  await page.getByRole("tab", { name: "Revue humaine" }).click();
  await page.getByLabel(/Motif de la décision/).fill("Tentative d'auto-approbation");
  await page.getByRole("button", { name: "Approuver" }).click();
  await expect(page.getByText(/Séparation des tâches/)).toBeVisible();
  await shot5(page, "08-separation-des-taches");
  await console_.assertNone();
  await validator.close();

  // la décision et le refus figurent dans le journal d'audit, avec l'identité authentifiée
  const auditor = await asRole(browser, "auditor");
  const events = (await (await auditor.request.get("/api/v1/audit/events?limit=200")).json() as { items: { action: string; outcome: string; actor: string | null; correlation_id: string | null; detail: string | null }[] }).items;
  expect(events.some((e) => e.action === "invoice.approve" && e.outcome === "success" && e.actor === "e2e.validator")).toBeTruthy();
  expect(events.some((e) => e.action === "invoice.approve" && e.outcome === "blocked" && e.actor === "e2e.validator")).toBeTruthy();
  expect(events.some((e) => e.action === "access.denied" && e.outcome === "denied")).toBeTruthy();
  expect(events.every((e) => e.correlation_id)).toBeTruthy();
  const flat = JSON.stringify(events);
  expect(flat).not.toMatch(/scrypt|vfx_session|vfx_csrf|access_token|refresh_token|Bearer /i);
  for (const role of ["admin", "operator", "validator", "auditor"] as const) expect(flat).not.toContain(credentials(role).password); // aucune valeur de mot de passe
  expect(flat).not.toContain(provisional);
  expect(flat).not.toContain(personal);
  await auditor.close();
});

test("audit, état du système et export : écrans réels, intégrité de la chaîne", async ({ browser }, info) => {
  const auditor = await asRole(browser, "auditor");
  const console_ = watchConsole(auditor.page, info);
  const { page } = auditor;
  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Journal d'audit" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Événements d'audit" })).toBeVisible();
  await page.getByLabel("Action (exacte)").fill("invoice.approve");
  await expect(page.getByRole("table", { name: "Événements d'audit" }).getByText("invoice.approve").first()).toBeVisible();
  await page.getByRole("button", { name: "Vérifier l'intégrité" }).click();
  await expect(page.getByText("Chaîne intègre")).toBeVisible();
  await shot5(page, "09-journal-audit");
  await noSeriousA11y(page, "audit");

  await page.goto("/system");
  await expect(page.getByRole("heading", { name: "État du système" })).toBeVisible();
  await expect(page.getByText("Base de données").first()).toBeVisible();
  await expect(page.getByText("Migrations").first()).toBeVisible();
  await expect(page.getByRole("table", { name: "Latence par route" })).toBeVisible();
  await shot5(page, "10-etat-systeme");
  await noSeriousA11y(page, "système");

  // l'export téléchargeable est réservé et audité
  const exportResponse = await auditor.request.get("/api/v1/exports/invoices.csv?limit=5");
  expect(exportResponse.status()).toBe(200);
  expect(exportResponse.headers()["cache-control"]).toBe("no-store");
  const events = (await (await auditor.request.get("/api/v1/audit/events?limit=20&action=export.csv")).json() as { items: { actor: string; outcome: string }[] }).items;
  expect(events[0]).toMatchObject({ actor: "e2e.auditor", outcome: "authorized" });
  await console_.assertNone();
  await auditor.close();
});

test("document : le téléchargement et les lectures exigent une session ; le jeton n'apparaît jamais dans l'interface", async ({ browser, baseURL }) => {
  const anonymous = await playwrightRequest.newContext({ baseURL });
  expect((await anonymous.get("/api/v1/documents/1/download")).status()).toBe(401);
  expect((await anonymous.get("/api/v1/documents/1/fields")).status()).toBe(401);
  await anonymous.dispose();
  const operator = await asRole(browser, "operator");
  await operator.page.goto("/documents");
  await expect(operator.page.getByRole("navigation", { name: "Navigation principale" })).toBeVisible();
  const html = await operator.page.content();
  const session = (await operator.context.storageState()).cookies.find((c) => c.name === "vfx_session")!.value;
  expect(html).not.toContain(session);
  expect(await operator.page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain(session);
  await operator.close();
});
