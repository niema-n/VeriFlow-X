import { useState } from "react";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { useAuthActions } from "@/lib/queries";

/** Règles identiques à celles du serveur (l'API reste l'autorité) : 12 caractères minimum, différent de l'actuel et de l'identifiant. */
export function passwordProblem(next: string, confirm: string, current: string, username: string): string | null {
  if (next.length < 12) return "12 caractères minimum.";
  if (next.length > 128) return "128 caractères maximum.";
  if (next === current) return "Le nouveau mot de passe doit être différent de l'actuel.";
  if (next.toLowerCase().includes(username.toLowerCase())) return "Le mot de passe ne doit pas contenir l'identifiant.";
  if (next !== confirm) return "Les deux saisies du nouveau mot de passe diffèrent.";
  return null;
}

export function PasswordForm({ username, forced = false }: { username: string; forced?: boolean }) {
  const { changePassword } = useAuthActions();
  const { notify } = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = () => {
    const problem = passwordProblem(next, confirm, current, username);
    setError(problem);
    if (problem) return;
    changePassword.mutate({ current_password: current, new_password: next }, {
      onSuccess: (r) => {
        notify({ tone: "success", title: "Mot de passe modifié", description: r.other_sessions_revoked ? `${r.other_sessions_revoked} autre(s) session(s) fermée(s).` : undefined });
        setCurrent(""); setNext(""); setConfirm("");
      },
      onError: (e) => setError(e.message),
    });
  };

  return (
    <form onSubmit={(e) => { e.preventDefault(); submit(); }} noValidate className="flex flex-col gap-4" aria-label="Changer le mot de passe">
      {forced && <Alert tone="warning" title="Changement obligatoire">Ce compte utilise un mot de passe provisoire. Choisissez un mot de passe personnel pour continuer.</Alert>}
      <Field label="Mot de passe actuel">{(p) => <Input {...p} type="password" autoComplete="current-password" maxLength={256} value={current} onChange={(e) => setCurrent(e.target.value)} />}</Field>
      <Field label="Nouveau mot de passe" hint="12 caractères minimum, sans votre identifiant.">{(p) => <Input {...p} type="password" autoComplete="new-password" maxLength={256} value={next} onChange={(e) => setNext(e.target.value)} />}</Field>
      <Field label="Confirmer le nouveau mot de passe">{(p) => <Input {...p} type="password" autoComplete="new-password" maxLength={256} value={confirm} onChange={(e) => setConfirm(e.target.value)} />}</Field>
      {error && <Alert tone="danger" title="Changement refusé">{error}</Alert>}
      <div><Button type="submit" disabled={changePassword.isPending}>{changePassword.isPending ? "Enregistrement…" : "Changer le mot de passe"}</Button></div>
    </form>
  );
}
