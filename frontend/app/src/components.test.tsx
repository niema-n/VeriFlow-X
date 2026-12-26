import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CornerEditor } from "@/features/CornerEditor";
import { ReviewPanel } from "@/features/ReviewPanel";
import { UploadPanel, validateFiles } from "@/features/UploadPanel";
import { Integrations } from "@/pages/Integrations";
import { ToastProvider } from "@/components/ui/toast";
import { AuthContext } from "@/lib/auth";
import { operatorAuth } from "@/test/auth";
import { ExportSchema } from "@/lib/schemas";
import type { Point } from "@/lib/geometry";
import exported from "@/test/fixtures/export.json";
import connectors from "@/test/fixtures/connectors.json";
import connectorStats from "@/test/fixtures/connector-stats.json";

const invoice = ExportSchema.parse(exported).invoices[0];
const wrap = (ui: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthContext.Provider value={operatorAuth}><ToastProvider><MemoryRouter>{ui}</MemoryRouter></ToastProvider></AuthContext.Provider></QueryClientProvider>
);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.restoreAllMocks());

describe("import de fichiers", () => {
  it("écarte formats, fichiers vides et trop gros", () => {
    const pdf = new File(["x"], "a.pdf", { type: "application/pdf" });
    const big = new File([new Uint8Array(10 * 1024 * 1024 + 1)], "gros.png");
    const { ok, problems } = validateFiles([pdf, new File(["x"], "a.exe"), new File([], "vide.pdf"), big]);
    expect(ok).toEqual([pdf]);
    expect(problems).toHaveLength(3);
  });
  it("exige le fournisseur avant l'envoi", async () => {
    render(wrap(<UploadPanel />));
    await userEvent.upload(screen.getByTestId("file-input"), new File(["%PDF"], "f.pdf", { type: "application/pdf" }));
    expect(screen.getByRole("button", { name: /Importer/ })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Fournisseur"), "ACME");
    expect(screen.getByRole("button", { name: /Importer/ })).toBeEnabled();
  });
});

describe("revue humaine", () => {
  it("valide le format et le motif avant tout appel réseau", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json(exported));
    render(wrap(<ReviewPanel invoice={invoice} />));
    await userEvent.selectOptions(screen.getByLabelText("Champ"), "total_ttc");
    await userEvent.type(screen.getByLabelText(/Nouvelle valeur/), "45,6x");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));
    expect(await screen.findByText(/Montant attendu/)).toBeInTheDocument();
    expect(screen.getByText(/Motif obligatoire/)).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([url]) => String(url).includes("/correct"))).toBe(false); // aucune requête de correction avant validation locale
    expect(screen.getByText(/Aucune approbation automatique/)).toBeInTheDocument();
  });
  it("envoie la valeur attendue et affiche le conflit 409", async () => {
    const calls: { url: string; body: string }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      calls.push({ url: String(input), body: String(init?.body ?? "") });
      if (String(input).includes("/correct")) return json({ detail: "La valeur actuelle a changé : modification concurrente." }, 409);
      return json(exported);
    });
    render(wrap(<ReviewPanel invoice={invoice} />));
    await userEvent.selectOptions(screen.getByLabelText("Champ"), "total_ttc");
    await userEvent.type(screen.getByLabelText(/Nouvelle valeur/), "46.00");
    await userEvent.type(screen.getByLabelText(/Motif/), "lu sur la page 1");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));
    expect(await screen.findByText("Conflit de modification")).toBeInTheDocument();
    const patch = calls.find((c) => c.url.includes("/correct"))!;
    expect(JSON.parse(patch.body)).toMatchObject({ field_name: "total_ttc", new_value: "46.00", expected_value: invoice.fields.total_ttc });
  });
  it("interdit toute correction hors statut « en attente »", () => {
    render(wrap(<ReviewPanel invoice={{ ...invoice, validation: { ...invoice.validation, status: "approved" } }} />));
    expect(screen.getByText("Correction impossible")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enregistrer la correction" })).toBeDisabled();
  });
});

function EditorHarness({ initial, spy }: { initial: Point[]; spy: (c: Point[]) => void }) {
  const [corners, setCorners] = useState<Point[]>(initial);
  return <CornerEditor imageUrl="blob:x" width={1000} height={800} corners={corners} detected={null} onChange={(c) => { setCorners(c); spy(c); }} />;
}

describe("éditeur de coins", () => {
  it("déplace un coin au clavier (flèches, Maj = 10 px)", () => {
    const seen: Point[][] = [];
    render(<EditorHarness initial={[[100, 100], [900, 100], [900, 700], [100, 700]]} spy={(c) => seen.push(c)} />);
    const handle = screen.getByTestId("corner-0");
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    fireEvent.keyDown(handle, { key: "ArrowDown", shiftKey: true });
    expect(seen.at(-1)![0]).toEqual([101, 110]);
    expect(screen.queryByRole("alert")).toBeNull();
  });
  it("signale un quadrilatère croisé", () => {
    render(<CornerEditor imageUrl="blob:x" width={1000} height={800} corners={[[100, 100], [900, 700], [900, 100], [100, 700]]} detected={null} onChange={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent(/convexe/);
  });
});

describe("hub d'intégrations", () => {
  it("affiche « Non configuré », le double verrou et aucun secret", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/connectors")) return json([{ ...connectors[0], sync_interval_minutes: 30, periodic_sync_active: false }]);
      if (url.includes("/stats")) return json(connectorStats);
      if (url.includes("/runs")) return json([]);
      if (url.includes("/stream/recent")) return json({ connector_status: "unknown", items: [] });
      return json({}, 404);
    });
    const { container } = render(wrap(<Integrations />));
    expect((await screen.findAllByText("Non configuré")).length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByTestId("lock-state")).toHaveTextContent("éteint"));
    expect(screen.getByTestId("lock-state")).toHaveTextContent("Aucune synchronisation automatique ne s'exécute");
    expect(screen.getByTestId("redirect-uri")).toHaveTextContent("http://127.0.0.1:18090/api/v1/connectors/oauth/callback");
    expect(screen.queryByTestId("sync")).toBeNull();
    expect(container.innerHTML).not.toMatch(/access_token|refresh_token|client_secret|Bearer /);
  });
});
