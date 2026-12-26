import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { setUnauthorizedHandler } from "./api";
import { forgetBusinessData, useAuthActions, useSession } from "./queries";
import type { Session } from "./schemas";

export interface AuthValue {
  session: Session;
  /** Vrai si le rôle courant détient la permission (l'API reste l'autorité : ceci ne sert qu'à masquer ce qui serait refusé). */
  can: (permission: string) => boolean;
  logout: () => void;
}

export const AuthContext = createContext<AuthValue | null>(null);

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth doit être utilisé sous <AuthGate>.");
  return value;
}

export const ROLE_LABELS: Record<string, string> = { admin: "Administrateur", operator: "Opérateur", validator: "Validateur", auditor: "Auditeur" };

const ACTIVITY_EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Verrouille la session après inactivité de l'UTILISATEUR (les rafraîchissements automatiques ne comptent pas) : l'API révoque aussi par inactivité. */
function useIdleLogout(session: Session | null | undefined, onIdle: () => void) {
  const last = useRef(Date.now());
  const idleMs = (session?.idle_timeout_minutes ?? 30) * 60_000;
  useEffect(() => {
    if (!session) return;
    last.current = Date.now();
    const touch = () => { last.current = Date.now(); };
    ACTIVITY_EVENTS.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const timer = window.setInterval(() => { if (Date.now() - last.current >= idleMs) onIdle(); }, 15_000);
    return () => { ACTIVITY_EVENTS.forEach((e) => window.removeEventListener(e, touch)); window.clearInterval(timer); };
  }, [session, idleMs, onIdle]);
}

export function AuthGate({ loading, login, forcePassword, children }: { loading: ReactNode; login: (notice: string | null) => ReactNode; forcePassword: ReactNode; children: ReactNode }) {
  const qc = useQueryClient();
  const sessionQuery = useSession();
  const { logout } = useAuthActions();
  const [notice, setNotice] = useState<string | null>(null);
  const session = sessionQuery.data;

  const expire = useCallback((message: string) => {
    setNotice(message);
    forgetBusinessData(qc);
    qc.setQueryData(["session"], null);
  }, [qc]);
  useEffect(() => {
    setUnauthorizedHandler(() => expire("Votre session a expiré ou a été révoquée. Reconnectez-vous."));
    return () => setUnauthorizedHandler(null);
  }, [expire]);
  const idleLogout = useCallback(() => { logout.mutate(undefined, { onSettled: () => setNotice("Session fermée après une période d'inactivité.") }); }, [logout]);
  useIdleLogout(session, idleLogout);

  const value = useMemo<AuthValue | null>(() => session ? ({
    session,
    can: (permission: string) => session.permissions.includes(permission),
    logout: () => logout.mutate(undefined, { onSettled: () => setNotice(null) }),
  }) : null, [session, logout]);

  if (sessionQuery.isPending) return <>{loading}</>;
  // Une panne réseau passagère ne ferme pas une session connue (la donnée en cache subsiste) ; sans session connue, rien n'est montré.
  if (!session || !value) return <>{login(sessionQuery.isError ? "Le serveur local ne répond pas. Réessayez dans un instant." : notice)}</>;
  if (session.must_change_password) return <AuthContext.Provider value={value}>{forcePassword}</AuthContext.Provider>;
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
