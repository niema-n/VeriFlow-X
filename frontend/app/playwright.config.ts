import { defineConfig } from "@playwright/test";
import path from "node:path";

const STATE = (role: string) => path.join(process.env.LOCALAPPDATA ?? "", "VeriFlowX-P5", `state-${role}.json`);

// Parcours sur l'application RÉELLE (proxy + API + worker + PostgreSQL isolé). Navigateur : Microsoft Edge installé (aucun téléchargement de navigateur).
// La caméra est simulée par Edge (--use-fake-device-for-media-stream) avec un fichier vidéo synthétique : aucun essai physique.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: "test-results/e2e.json" }]],
  use: {
    baseURL: process.env.VERIFLOW_UI ?? "http://127.0.0.1:18081",
    channel: "msedge",
    headless: true,
    viewport: { width: 1440, height: 900 },
    locale: "fr-FR",
    permissions: ["camera"],
    launchOptions: {
      args: [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        ...(process.env.VERIFLOW_FAKE_CAMERA ? [`--use-file-for-fake-video-capture=${process.env.VERIFLOW_FAKE_CAMERA}`] : []),
      ],
    },
    trace: "off",
  },
  // P5 : les sessions sont ouvertes par auth.setup.ts ; les parcours P4 tournent avec le rôle « opérateur » (les autres rôles sont pris au cas par cas).
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    { name: "p4", testMatch: /p4\.spec\.ts/, dependencies: ["setup"], use: { storageState: STATE("operator") } },
    { name: "p5", testMatch: /p5\.spec\.ts/, dependencies: ["setup"] },
    // pile conteneurisée (compose.v3.yaml) : VERIFLOW_UI=http://127.0.0.1:18082 npx playwright test --project=docker
    { name: "docker", testMatch: /docker\.spec\.ts/ },
    // P7 : pile isolée préparée par scripts/p7/prepare_e2e.py (VERIFLOW_P7=<fichier>)
    { name: "p7", testMatch: /p7\.spec\.ts/ },
    { name: "dashboard", testMatch: /dashboard\.spec\.ts/ },
    // Smart Matching : pile isolée ; VERIFLOW_MATCHING_E2E = dossier des PDF synthétiques et du mot de passe de test
    { name: "matching", testMatch: /matching\.spec\.ts/ },
    { name: "anomalies", testMatch: /anomalies\.spec\.ts/ },
    // CAM : caméra simulée et passerelle téléphone sur 127.0.0.1:18443 (pile isolée)
    { name: "capture", testMatch: /capture\.spec\.ts/, dependencies: ["setup"] },
  ],
});
