import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DecisionPanel } from "@/features/DecisionPanel";
import { passwordProblem } from "@/features/PasswordForm";
import { ToastProvider } from "@/components/ui/toast";
import { AuthContext, AuthGate } from "@/lib/auth";
import { request, setUnauthorizedHandler } from "@/lib/api";
import { z } from "zod";
import { ExportSchema } from "@/lib/schemas";
import { Login } from "@/pages/Login";
import { authAs } from "@/test/auth";
import exported from "@/test/fixtures/export.json";

const invoice = ExportSchema.parse(exported).invoices[0];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const shell = (ui: React.ReactNode, role: Parameters<typeof authAs>[0] = "validator") => (
  <QueryClientProvider client={client()}><AuthContext.Provider value={authAs(role)}><ToastProvider><MemoryRouter>{ui}</MemoryRouter></ToastProvider></AuthContext.Provider></QueryClientProvider>
);
beforeEach(() => { document.cookie = "vfx_csrf=jeton-csrf-test; path=/"; });
afterEach(() => { vi.restoreAllMocks(); document.cookie = "vfx_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/"; setUnauthorizedHandler(null); });

describe("client API : session et CSRF", () => {
  it("envoie le jeton CSRF sur les requêtes qui modifient l'état, jamais sur les lectures", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ ok: true }));
    const schema = z.looseObject({ ok: z.boolean() });
    await request("GET", "/documents/", schema);
    await request("POST", "/matching/preview", schema, { json: {} });
    const [, get] = fetchSpy.mock.calls[0];
    const [, post] = fetchSpy.mock.calls[1];
    expect((get!.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
    expect((post!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("jeton-csrf-test");
    expect(post!.credentials).toBe("same-origin");
  });

  it("signale une session expirée (401 métier) mais pas un échec de connexion", async () => {
    const expired = vi.fn();
    setUnauthorizedHandler(expired);
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ detail: "Authentification requise." }, 401));
    await expect(request("GET", "/documents/", z.unknown())).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledTimes(1);
    await expect(request("POST", "/auth/login", z.unknown(), { json: {} })).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledTimes(1);
  });
});

describe("connexion", () => {
  it("n'affiche aucun jeton, vide le mot de passe et reste générique en cas d'échec", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ detail: "Identifiant ou mot de passe incorrect." }, 401));
    render(<QueryClientProvider client={client()}><Login notice={null} /></QueryClientProvider>);
    await userEvent.type(screen.getByLabelText("Identifiant"), "claire");
    await userEvent.type(screen.getByLabelText("Mot de passe"), "mauvais-mot-de-passe");
    await userEvent.click(screen.getByRole("button", { name: /se connecter/i }));
    expect(await screen.findByText("Identifiant ou mot de passe incorrect.")).toBeInTheDocument();
    await waitFor(() => expect((screen.getByLabelText("Mot de passe") as HTMLInputElement).value).toBe(""));
    expect(screen.getByLabelText("Mot de passe")).toHaveAttribute("type", "password");
    expect(screen.getByText(/Aucun compte n'existe par défaut/)).toBeInTheDocument();
  });

  it("refuse l'envoi vide sans appeler l'API", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(<QueryClientProvider client={client()}><Login notice="Session fermée après une période d'inactivité." /></QueryClientProvider>);
    expect(screen.getByText(/période d'inactivité/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /se connecter/i }));
    expect(screen.getByText(/Saisissez votre identifiant/)).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("garde d'authentification", () => {
  const gate = () => render(
    <QueryClientProvider client={client()}>
      <AuthGate loading={<p>chargement</p>} login={(n) => <p>écran de connexion {n}</p>} forcePassword={<p>changement obligatoire</p>}><p>application</p></AuthGate>
    </QueryClientProvider>,
  );
  const session = (extra = {}) => ({ authenticated: true, auth_enabled: true, username: "claire", role: "operator", permissions: ["documents:read"], must_change_password: false, idle_timeout_minutes: 30, session_expires_at: null, ...extra });

  it("montre l'écran de connexion sans session, l'application avec une session, le changement forcé sinon", async () => {
    const spy = vi.spyOn(globalThis, "fetch");
    spy.mockImplementation(async () => json({ detail: "Authentification requise." }, 401));
    const first = gate();
    expect(await screen.findByText(/écran de connexion/)).toBeInTheDocument();
    expect(screen.queryByText("application")).not.toBeInTheDocument();
    first.unmount();
    spy.mockImplementation(async () => json(session()));
    const second = gate();
    expect(await screen.findByText("application")).toBeInTheDocument();
    second.unmount();
    spy.mockImplementation(async () => json(session({ must_change_password: true })));
    gate();
    expect(await screen.findByText("changement obligatoire")).toBeInTheDocument();
    expect(screen.queryByText("application")).not.toBeInTheDocument();
  });

  it("n'expose aucun contenu protégé quand l'API est injoignable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("réseau"));
    gate();
    expect(await screen.findByText(/Le serveur local ne répond pas/)).toBeInTheDocument();
    expect(screen.queryByText("application")).not.toBeInTheDocument();
  });
});

describe("régression : la connexion met réellement l'interface à jour", () => {
  it("passe de l'écran de connexion à l'application sans rechargement, puis revient après déconnexion", async () => {
    const operator = { authenticated: true, auth_enabled: true, username: "claire", role: "operator", permissions: ["documents:read"], must_change_password: false, idle_timeout_minutes: 30, session_expires_at: null };
    let signedIn = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      const path = String(url);
      if (path.endsWith("/auth/login")) { signedIn = true; return json(operator); }
      if (path.endsWith("/auth/logout")) { signedIn = false; return json({ authenticated: false }); }
      return signedIn ? json(operator) : json({ detail: "Authentification requise." }, 401);
    });
    const { Logout } = await import("@/test/logout");
    render(
      <QueryClientProvider client={client()}>
        <AuthGate loading={<p>chargement</p>} login={(n) => <Login notice={n} />} forcePassword={<p>changement</p>}><Logout /></AuthGate>
      </QueryClientProvider>,
    );
    await userEvent.type(await screen.findByLabelText("Identifiant"), "claire");
    await userEvent.type(screen.getByLabelText("Mot de passe"), "un-mot-de-passe-long");
    await userEvent.click(screen.getByRole("button", { name: /se connecter/i }));
    expect(await screen.findByText("application connectée : claire")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "quitter" }));
    expect(await screen.findByRole("button", { name: /se connecter/i })).toBeInTheDocument();
  });
});

describe("décision humaine", () => {
  it("n'est proposée qu'au rôle validateur ; les autres rôles voient pourquoi", () => {
    for (const role of ["operator", "auditor", "admin"] as const) {
      const { unmount } = render(shell(<DecisionPanel invoice={invoice} />, role));
      expect(screen.queryByRole("button", { name: /approuver/i })).not.toBeInTheDocument();
      expect(screen.getByText(/Décision réservée aux validateurs/)).toBeInTheDocument();
      unmount();
    }
    render(shell(<DecisionPanel invoice={invoice} />, "validator"));
    expect(screen.getByRole("button", { name: /approuver/i })).toBeInTheDocument();
  });

  it("exige un motif avant tout appel, puis envoie la décision avec CSRF et sans identité fournie par le client", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).endsWith("/approve")) return json({ invoice_id: invoice.invoice_id, event_id: 1, validation_status: "approved", decision_reason: "ok vérifié", decided_by: "validator-test", decided_at: "2026-12-23T10:00:00Z", requires_review: false });
      return json({});
    });
    render(shell(<DecisionPanel invoice={invoice} />, "validator"));
    fireEvent.click(screen.getByRole("button", { name: /approuver/i }));
    expect(screen.getByText(/motif de décision est obligatoire/)).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText(/Motif de la décision/), "ok vérifié");
    fireEvent.click(screen.getByRole("button", { name: /approuver/i }));
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toBe(`/api/v1/invoices/${invoice.invoice_id}/approve`);
    expect(JSON.parse(String(init!.body))).toEqual({ decision_reason: "ok vérifié" });  // aucune identité, aucun statut : le serveur les déduit de la session
    expect((init!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("jeton-csrf-test");
  });

  it("affiche le refus de l'API (séparation des tâches) sans le contourner", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ detail: "Séparation des tâches : l'auteur d'une correction ne peut pas approuver la même facture." }, 422));
    render(shell(<DecisionPanel invoice={invoice} />, "validator"));
    await userEvent.type(screen.getByLabelText(/Motif de la décision/), "tentative");
    fireEvent.click(screen.getByRole("button", { name: /approuver/i }));
    expect(await screen.findByText(/Séparation des tâches/)).toBeInTheDocument();
  });
});

describe("règles de mot de passe côté interface (miroir du serveur)", () => {
  it("applique longueur, différence, identifiant et confirmation", () => {
    expect(passwordProblem("court", "court", "ancien", "claire")).toMatch(/12 caractères/);
    expect(passwordProblem("Nouveau-Mot-Passe-1", "Nouveau-Mot-Passe-1", "Nouveau-Mot-Passe-1", "claire")).toMatch(/différent/);
    expect(passwordProblem("claire-et-un-long-mot", "claire-et-un-long-mot", "ancien", "claire")).toMatch(/identifiant/);
    expect(passwordProblem("Nouveau-Mot-Passe-1", "Autre-Mot-Passe-2026", "ancien", "claire")).toMatch(/diffèrent/);
    expect(passwordProblem("Nouveau-Mot-Passe-1", "Nouveau-Mot-Passe-1", "ancien", "claire")).toBeNull();
  });
});
