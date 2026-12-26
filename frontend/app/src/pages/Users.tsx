import { useState } from "react";
import { KeyRound, LogOut, UserPlus } from "lucide-react";
import { Alert, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/form";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { PageHeader } from "@/components/status";
import { PasswordForm } from "@/features/PasswordForm";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { useUserActions, useUsers } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";

const ROLE_HELP: Record<string, string> = {
  admin: "Comptes, connecteurs, audit, état du système. Ne corrige ni n'approuve les factures.",
  operator: "Importe, capture, relit et corrige les factures. Ne les approuve pas.",
  validator: "Corrige, approuve ou rejette (séparation des tâches), exporte.",
  auditor: "Lecture seule : documents, exports, audit, état du système.",
};

export function Users() {
  const { session } = useAuth();
  const users = useUsers();
  const actions = useUserActions();
  const { notify } = useToast();
  const [form, setForm] = useState({ username: "", role: "operator", initial_password: "" });
  const [error, setError] = useState<string | null>(null);

  const create = () => {
    setError(null);
    actions.create.mutate(form, {
      onSuccess: (u) => { notify({ tone: "success", title: `Compte « ${u.username} » créé`, description: "Mot de passe provisoire : changement exigé à la première connexion." }); setForm({ username: "", role: "operator", initial_password: "" }); },
      onError: (e) => setError(e.message),
    });
  };
  const fail = (e: Error) => notify({ tone: "danger", title: "Action refusée", description: e.message });

  return (
    <>
      <PageHeader title="Utilisateurs et rôles" description="Les autorisations sont appliquées par l'API ; cette page ne fait que les piloter. Aucun compte par défaut n'existe." />
      <div className="grid gap-6 2xl:grid-cols-[1fr_22rem]">
        <Card>
          <CardHeader><CardTitle>Comptes</CardTitle></CardHeader>
          <CardContent>
            {users.isPending ? <Skeleton className="h-32" /> : users.isError ? <ErrorState error={users.error} onRetry={() => void users.refetch()} /> : (
              <Table aria-label="Comptes utilisateurs">
                <THead><TR><TH>Identifiant</TH><TH>Rôle</TH><TH>État</TH><TH>Dernière connexion</TH><TH>Actions</TH></TR></THead>
                <TBody>{users.data.map((u) => (
                  <TR key={u.id}>
                    <TD className="font-medium">{u.username}{u.username === session.username && <span className="ml-2 text-xs text-muted-foreground">(vous)</span>}</TD>
                    <TD>
                      <Select aria-label={`Rôle de ${u.username}`} className="min-w-[9.5rem]" value={u.role} disabled={u.username === session.username || actions.update.isPending}
                        onChange={(e) => actions.update.mutate({ id: u.id, role: e.target.value }, { onSuccess: () => notify({ tone: "success", title: "Rôle modifié", description: "Les sessions de ce compte ont été fermées." }), onError: fail })}>
                        {Object.entries(ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </Select>
                    </TD>
                    <TD className="whitespace-nowrap">
                      <Badge tone={u.is_active ? "success" : "neutral"}>{u.is_active ? "actif" : "désactivé"}</Badge>{" "}
                      {u.locked && <Badge tone="danger">verrouillé</Badge>} {u.must_change_password && <Badge tone="warning">mot de passe provisoire</Badge>}
                    </TD>
                    <TD className="whitespace-nowrap text-xs">{u.last_login_at ? formatDateTime(u.last_login_at) : "jamais"}</TD>
                    <TD>
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" variant="outline" disabled={u.username === session.username}
                          onClick={() => actions.update.mutate({ id: u.id, is_active: !u.is_active }, { onSuccess: () => notify({ tone: "success", title: u.is_active ? "Compte désactivé" : "Compte réactivé" }), onError: fail })}>
                          {u.is_active ? "Désactiver" : "Réactiver"}
                        </Button>
                        <Button size="sm" variant="outline" aria-label={`Fermer les sessions de ${u.username}`} onClick={() => actions.revoke.mutate(u.id, { onSuccess: (r) => notify({ tone: "success", title: `${r.sessions_revoked} session(s) fermée(s)` }), onError: fail })}><LogOut className="h-4 w-4" aria-hidden /></Button>
                        <ResetPassword id={u.id} username={u.username} />
                      </div>
                    </TD>
                  </TR>
                ))}</TBody>
              </Table>
            )}
          </CardContent>
        </Card>
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader><CardTitle>Créer un compte</CardTitle></CardHeader>
            <CardContent>
              <form onSubmit={(e) => { e.preventDefault(); create(); }} noValidate className="flex flex-col gap-3" aria-label="Créer un compte">
                <Field label="Identifiant" hint="3 à 64 caractères : a-z, 0-9, point, tiret, souligné.">{(p) => <Input {...p} autoComplete="off" autoCapitalize="none" maxLength={64} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />}</Field>
                <Field label="Rôle" hint={ROLE_HELP[form.role]}>{(p) => <Select {...p} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>{Object.entries(ROLE_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
                <Field label="Mot de passe provisoire" hint="12 caractères minimum. L'utilisateur devra le changer.">{(p) => <Input {...p} type="password" autoComplete="new-password" maxLength={256} value={form.initial_password} onChange={(e) => setForm({ ...form, initial_password: e.target.value })} />}</Field>
                {error && <Alert tone="danger" title="Création refusée">{error}</Alert>}
                <div><Button type="submit" disabled={actions.create.isPending}><UserPlus className="h-4 w-4" aria-hidden /> Créer le compte</Button></div>
              </form>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Mon mot de passe</CardTitle></CardHeader>
            <CardContent><PasswordForm username={session.username} /></CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

function ResetPassword({ id, username }: { id: number; username: string }) {
  const actions = useUserActions();
  const { notify } = useToast();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  if (!open) return <Button size="sm" variant="outline" aria-label={`Réinitialiser le mot de passe de ${username}`} onClick={() => setOpen(true)}><KeyRound className="h-4 w-4" aria-hidden /></Button>;
  return (
    <form className="flex items-center gap-2" onSubmit={(e) => {
      e.preventDefault();
      actions.reset.mutate({ id, new_password: password }, {
        onSuccess: () => { notify({ tone: "success", title: "Mot de passe provisoire défini", description: "Sessions fermées ; changement exigé." }); setOpen(false); setPassword(""); },
        onError: (err) => notify({ tone: "danger", title: "Réinitialisation refusée", description: err.message }),
      });
    }}>
      <Input aria-label={`Nouveau mot de passe provisoire de ${username}`} type="password" autoComplete="new-password" maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} className="w-44" />
      <Button size="sm" type="submit">OK</Button>
      <Button size="sm" type="button" variant="ghost" onClick={() => { setOpen(false); setPassword(""); }}>Annuler</Button>
    </form>
  );
}
