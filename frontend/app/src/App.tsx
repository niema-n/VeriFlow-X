import { lazy, Suspense, type ReactElement } from "react";
import { Route, Routes } from "react-router";
import { Layout } from "@/components/Layout";
import { Spinner } from "@/components/ui/feedback";
import { PasswordForm } from "@/features/PasswordForm";
import { AuthGate, useAuth } from "@/lib/auth";
import { Dashboard } from "@/pages/Dashboard";
import { Login } from "@/pages/Login";
import { NotFound } from "@/pages/NotFound";

// Pages lourdes chargées à la demande (pdf.js, graphiques, caméra).
const Documents = lazy(() => import("@/pages/Documents").then((m) => ({ default: m.Documents })));
const DocumentDetail = lazy(() => import("@/pages/DocumentDetail").then((m) => ({ default: m.DocumentDetail })));
const Capture = lazy(() => import("@/pages/Capture").then((m) => ({ default: m.Capture })));
const Matching = lazy(() => import("@/pages/Matching").then((m) => ({ default: m.Matching })));
const Anomalies = lazy(() => import("@/pages/Anomalies").then((m) => ({ default: m.Anomalies })));
const Integrations = lazy(() => import("@/pages/Integrations").then((m) => ({ default: m.Integrations })));
const Exports = lazy(() => import("@/pages/Exports").then((m) => ({ default: m.Exports })));
const System = lazy(() => import("@/pages/System").then((m) => ({ default: m.System })));
const Audit = lazy(() => import("@/pages/Audit").then((m) => ({ default: m.Audit })));
const Users = lazy(() => import("@/pages/Users").then((m) => ({ default: m.Users })));

const Loading = <div className="p-8"><Spinner /></div>;

function ForcedPasswordChange() {
  const { session, logout } = useAuth();
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 p-4">
      <h1 className="text-xl font-semibold">Choisir votre mot de passe</h1>
      <PasswordForm username={session.username} forced />
      <button type="button" className="self-start text-sm text-muted-foreground underline" onClick={logout}>Se déconnecter</button>
    </main>
  );
}

/** Route réservée : l'écran est masqué sans la permission (l'API reste l'autorité et répond 403 de toute façon). */
function Guard({ permission, children }: { permission: string; children: ReactElement }) {
  const { can } = useAuth();
  return can(permission) ? children : <NotFound />;
}

export function App() {
  return (
    <AuthGate loading={Loading} login={(notice) => <Login notice={notice} />} forcePassword={<ForcedPasswordChange />}>
      <Suspense fallback={Loading}>
        <AppRoutes />
      </Suspense>
    </AuthGate>
  );
}

function AppRoutes() {
  return (
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="documents" element={<Documents />} />
          <Route path="documents/:id" element={<DocumentDetail />} />
          <Route path="capture" element={<Capture />} />
          <Route path="matching" element={<Matching />} />
          <Route path="anomalies" element={<Anomalies />} />
          <Route path="integrations" element={<Integrations />} />
          <Route path="exports" element={<Exports />} />
          <Route path="system" element={<Guard permission="system:read"><System /></Guard>} />
          <Route path="audit" element={<Guard permission="audit:read"><Audit /></Guard>} />
          <Route path="users" element={<Guard permission="users:manage"><Users /></Guard>} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
  );
}
