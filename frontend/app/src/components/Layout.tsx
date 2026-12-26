import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { Activity, AlertTriangle, Camera, FileText, GitCompare, LayoutDashboard, LogOut, Menu, Moon, Monitor, Plug, ScrollText, ServerCog, Sun, Users as UsersIcon, WifiOff, X } from "lucide-react";
import { BrandMark } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { useHealth } from "@/lib/queries";
import { applyTheme, getThemePreference, setThemePreference, type ThemePreference } from "@/lib/theme";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/", label: "Tableau de bord", icon: LayoutDashboard, end: true, permission: "documents:read" },
  { to: "/documents", label: "Documents", icon: FileText, permission: "documents:read" },
  { to: "/capture", label: "Capture caméra / vidéo", icon: Camera, permission: "captures:use" },
  { to: "/matching", label: "Smart Matching", icon: GitCompare, permission: "matching:use" },
  { to: "/anomalies", label: "Anomalies", icon: AlertTriangle, permission: "invoices:read" },
  { to: "/integrations", label: "Intégrations", icon: Plug, permission: "connectors:read" },
  { to: "/exports", label: "Exports et suivi", icon: Activity, permission: "invoices:read" },
  { to: "/system", label: "État du système", icon: ServerCog, permission: "system:read" },
  { to: "/audit", label: "Journal d'audit", icon: ScrollText, permission: "audit:read" },
  { to: "/users", label: "Utilisateurs", icon: UsersIcon, permission: "users:manage" },
];  // l'API refuse de toute façon ce que le rôle ne permet pas : le menu ne fait que masquer l'inutile

function ThemeToggle() {
  const [pref, setPref] = useState<ThemePreference>(getThemePreference);
  useEffect(() => {
    if (pref !== "system") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => applyTheme("system");
    media.addEventListener("change", listener);
    return () => media.removeEventListener("change", listener);
  }, [pref]);
  const next: Record<ThemePreference, ThemePreference> = { light: "dark", dark: "system", system: "light" };
  const Icon = pref === "light" ? Sun : pref === "dark" ? Moon : Monitor;
  const label = { light: "Thème clair", dark: "Thème sombre", system: "Thème du système" }[pref];
  return (
    <Button variant="ghost" size="icon" aria-label={`${label} : changer de thème`} title={label} onClick={() => { setPref(next[pref]); setThemePreference(next[pref]); }}>
      <Icon className="h-4 w-4" />
    </Button>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { can } = useAuth();
  return (
    <nav aria-label="Navigation principale" className="flex h-full flex-col gap-1 p-3">
      <div className="mb-4 flex items-center gap-3 px-2 py-2">
        <BrandMark />
        <div className="leading-tight">
          <p className="text-base font-semibold text-sidebar-foreground">VeriFlow X</p>
          <p className="text-xs text-sidebar-muted">Vérification documentaire</p>
        </div>
      </div>
      {NAV.filter((item) => can(item.permission)).map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          className={({ isActive }) => cn("flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-sidebar-muted transition-colors hover:bg-sidebar-active hover:text-sidebar-foreground", isActive && "bg-sidebar-active text-sidebar-foreground")}
        >
          <Icon className="h-4 w-4" aria-hidden />
          {label}
        </NavLink>
      ))}
      <div className="mt-auto rounded-md bg-sidebar-active/60 p-3 text-xs text-sidebar-muted">
        <p className="font-medium text-sidebar-foreground">Mode local</p>
        <p>Accès authentifié, depuis cet ordinateur uniquement.</p>
      </div>
    </nav>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const health = useHealth();
  const { session, logout } = useAuth();
  useEffect(() => { document.getElementById("main")?.focus({ preventScroll: true }); }, [location.pathname]);
  const offline = health.isError;
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-foreground">Aller au contenu</a>
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 bg-sidebar lg:block">
        <Sidebar />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" aria-label="Fermer le menu" className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-72 bg-sidebar"><Sidebar onNavigate={() => setOpen(false)} /></aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-card/90 px-4 backdrop-blur">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Ouvrir le menu" onClick={() => setOpen((v) => !v)}>{open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</Button>
          <div className="flex-1" />
          <Badge tone={offline ? "danger" : health.isSuccess ? "success" : "neutral"} aria-live="polite">
            {offline ? "API injoignable" : health.isSuccess ? `API ${health.data.version}` : "API…"}
          </Badge>
          {health.data?.document_engine === "p7" && <Badge tone="warning">Moteur P7 expérimental</Badge>}
          {!session.auth_enabled && <Badge tone="danger">Authentification désactivée</Badge>}
          <span className="hidden text-sm sm:inline" data-testid="whoami">{session.username} · <span className="text-muted-foreground">{ROLE_LABELS[session.role]}</span></span>
          <ThemeToggle />
          {session.auth_enabled && <Button variant="ghost" size="icon" aria-label="Se déconnecter" title="Se déconnecter" onClick={logout}><LogOut className="h-4 w-4" /></Button>}
        </header>
        {offline && (
          <div role="alert" className="flex items-center gap-2 bg-danger-soft px-4 py-2 text-sm font-medium text-danger">
            <WifiOff className="h-4 w-4" aria-hidden /> Le serveur local ne répond pas. Les données affichées peuvent être périmées ; la page se rafraîchit automatiquement dès que l'API revient.
          </div>
        )}
        <main id="main" tabIndex={-1} className="mx-auto w-full min-w-0 max-w-7xl flex-1 p-4 focus:outline-none sm:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
