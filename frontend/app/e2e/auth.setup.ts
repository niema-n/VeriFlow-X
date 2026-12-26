import { expect, request as playwrightRequest, test as setup } from "@playwright/test";
import { readFileSync } from "node:fs";
import { statePath, USERS_FILE } from "./helpers";

/** Ouvre une session par rôle via l'API réelle (proxy same-origin) et mémorise cookies de session + jeton CSRF. Aucun identifiant n'est dans le dépôt. */
const ROLES = ["admin", "operator", "validator", "auditor"] as const;
for (const role of ROLES) {
  setup(`session ${role}`, async ({ baseURL }) => {
    const credentials = JSON.parse(readFileSync(USERS_FILE, "utf-8"))[role] as { username: string; password: string };
    const context = await playwrightRequest.newContext({ baseURL });
    const response = await context.post("/api/v1/auth/login", { data: credentials });
    expect(response.status(), `connexion ${role}`).toBe(200);
    expect((await response.json()).role).toBe(role);
    await context.storageState({ path: statePath(role) });
    await context.dispose();
  });
}
