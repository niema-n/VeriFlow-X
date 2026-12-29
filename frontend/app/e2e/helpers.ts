import { expect, type APIRequestContext, type Browser, type Page, type TestInfo } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

export const FIXTURES = process.env.VERIFLOW_DOC_FIXTURES ?? path.join(process.env.LOCALAPPDATA ?? "", "VeriFlowX-P4", "fixtures");
export const SHOTS = path.resolve(process.cwd(), "../../docs/v3/captures-p4");
export const fixture = (name: string) => path.join(FIXTURES, name);

/** P5 : comptes de test aléatoires et états de session (hors dépôt, hors OneDrive), créés par scripts/p5_e2e_users.py. */
export const P5_DIR = path.join(process.env.LOCALAPPDATA ?? "", "VeriFlowX-P5");
export const USERS_FILE = path.join(P5_DIR, "e2e-users.json");
export type Role = "admin" | "operator" | "validator" | "auditor";
export const statePath = (role: Role) => path.join(P5_DIR, `state-${role}.json`);
export const credentials = (role: Role) => JSON.parse(readFileSync(USERS_FILE, "utf-8"))[role] as { username: string; password: string };

/** Contexte navigateur authentifié avec le rôle demandé (en plus du rôle par défaut du projet). */
export async function asRole(browser: Browser, role: Role) {
  const context = await browser.newContext({ storageState: statePath(role), viewport: { width: 1440, height: 900 }, locale: "fr-FR", acceptDownloads: true });
  return { context, page: await context.newPage(), request: context.request, close: () => context.close() };
}

/** En-tête CSRF de la session portée par ce contexte de requêtes (double soumission : cookie vfx_csrf -> en-tête X-CSRF-Token). */
export async function csrfHeaders(request: APIRequestContext): Promise<Record<string, string>> {
  const token = (await request.storageState()).cookies.find((c) => c.name === "vfx_csrf")?.value;
  return token ? { "X-CSRF-Token": token } : {};
}
export const invoiceNumber = () => readFileSync(fixture("invoice-number.txt"), "utf-8").trim();

/** Erreurs console / page à signaler. Les « Failed to load resource » correspondent à des 4xx ATTENDUS dans certains parcours (409, 404) et sont filtrés. */
export function watchConsole(page: Page, testInfo: TestInfo) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const text = m.text();
    if (/Failed to load resource/.test(text)) return;
    problems.push(`console.error: ${text}`);
  });
  return {
    assertNone: async () => {
      await testInfo.attach("console-problems", { body: problems.join("\n") || "aucun", contentType: "text/plain" });
      expect(problems, `Erreurs console/CSP : ${problems.join(" | ")}`).toEqual([]);
    },
  };
}

export const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: false });

export async function apiJson<T = unknown>(request: APIRequestContext, url: string): Promise<T> {
  const response = await request.get(url);
  expect(response.ok(), `${url} -> ${response.status()}`).toBeTruthy();
  return (await response.json()) as T;
}

export async function waitBatchDone(page: Page, timeout = 120_000) {
  await expect(page.getByTestId("batch-row").first().getByText(/^(Terminé|En échec)$/)).toBeVisible({ timeout });
}

/** P5 : captures authentiques de la qualification de sécurité. */
export const SHOTS5 = path.resolve(process.cwd(), "../../docs/v3/captures-p5");
export const shot5 = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS5, `${name}.png`), fullPage: false });
