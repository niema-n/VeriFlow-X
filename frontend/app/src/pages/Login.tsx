import { useState } from "react";
import { LockKeyhole } from "lucide-react";
import { BrandMark } from "@/components/brand";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { ApiError } from "@/lib/api";
import { useAuthActions } from "@/lib/queries";

export function Login({ notice }: { notice: string | null }) {
  const { login } = useAuthActions();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = () => {
    setError(null);
    if (!username.trim() || !password) { setError("Saisissez votre identifiant et votre mot de passe."); return; }
    login.mutate({ username: username.trim(), password }, {
      onError: (e) => setError(e instanceof ApiError && e.status === 401 ? "Identifiant ou mot de passe incorrect." : e.message),
      onSettled: () => setPassword(""),
    });
  };

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardContent className="flex flex-col gap-5 p-6">
          <div className="flex items-center gap-3"><BrandMark /><div><h1 className="text-lg font-semibold">VeriFlow X</h1><p className="text-sm text-muted-foreground">Connexion à l'espace de travail</p></div></div>
          {notice && <Alert tone="warning" title="Session terminée">{notice}</Alert>}
          <form onSubmit={(e) => { e.preventDefault(); submit(); }} noValidate className="flex flex-col gap-4" aria-label="Connexion">
            <Field label="Identifiant">{(p) => <Input {...p} autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={64} value={username} onChange={(e) => setUsername(e.target.value)} />}</Field>
            <Field label="Mot de passe">{(p) => <Input {...p} type="password" autoComplete="current-password" maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
            {error && <Alert tone="danger" title="Connexion refusée">{error}</Alert>}
            <Button type="submit" disabled={login.isPending}><LockKeyhole className="h-4 w-4" aria-hidden /> {login.isPending ? "Connexion…" : "Se connecter"}</Button>
          </form>
          <p className="text-xs text-muted-foreground">Compte fourni par un administrateur. Aucun compte n'existe par défaut ; après plusieurs échecs, le compte est verrouillé temporairement.</p>
        </CardContent>
      </Card>
    </main>
  );
}
