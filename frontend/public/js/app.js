// Point d'entrée : routage par fragment (#/…), en-tête d'état de l'API.
import { api } from "./api.js";
import { errorBox, h } from "./ui.js";
import { dashboardView } from "./views/dashboard.js";
import { importView } from "./views/import.js";
import { documentView } from "./views/document.js";
import { matchingView } from "./views/matching.js";

const ROUTES = [
  { pattern: /^#\/(?:tableau)?$/, nav: "tableau", view: dashboardView },
  { pattern: /^#\/import$/, nav: "import", view: importView },
  { pattern: /^#\/documents\/([1-9]\d{0,17})$/, nav: "tableau", view: documentView },
  { pattern: /^#\/rapprochement(?:\?(.*))?$/, nav: "rapprochement", view: matchingView },
];

let generation = 0;

async function render() {
  const hash = location.hash || "#/tableau";
  const current = ++generation;
  const main = document.getElementById("vue");
  main.replaceChildren();
  const route = ROUTES.find((r) => r.pattern.test(hash));
  for (const link of document.querySelectorAll("[data-nav]")) {
    link.classList.toggle("active", route && link.dataset.nav === route.nav);
    if (route && link.dataset.nav === route.nav) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (!route) {
    main.append(h("div", { class: "empty" }, h("strong", {}, "Page introuvable."), h("a", { href: "#/tableau" },
      "Revenir au tableau de bord")));
    return;
  }
  const ctx = { main, alive: () => current === generation, rerender: render };
  try {
    await route.view(ctx, ...hash.match(route.pattern).slice(1));
  } catch (error) {
    if (ctx.alive()) main.replaceChildren(errorBox(error, render));
  }
  if (ctx.alive()) {
    document.title = `VeriFlow X — ${main.querySelector("h1")?.textContent || "Contrôle des factures"}`;
  }
}

async function checkHealth() {
  const zone = document.getElementById("env-status");
  try {
    const health = await api.health();
    zone.replaceChildren(h("span", { class: "dot ok", "aria-hidden": "true" }),
      `API ${health.status === "healthy" ? "disponible" : health.status} · version ${health.version} · local`);
  } catch (error) {
    zone.replaceChildren(h("span", { class: "dot bad", "aria-hidden": "true" }), "API indisponible");
  }
}

window.addEventListener("hashchange", () => {
  document.querySelector(".toast-zone")?.replaceChildren();  // un message ne survit pas au changement d'écran
  render();
  document.getElementById("vue").focus({ preventScroll: true });
  window.scrollTo(0, 0);
});
render();
checkHealth();
setInterval(checkHealth, 30000);
