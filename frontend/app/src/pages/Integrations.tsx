import { useEffect, useState } from "react";
import { ExternalLink, Folder, Plug, Plus, RefreshCw, Unplug } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { useToast } from "@/components/ui/toast";
import { ConnectionBadge, PageHeader } from "@/components/status";
import { useAuth } from "@/lib/auth";
import { RunsTable, StatsLine } from "@/features/RunsTable";
import { CONNECTION_LABELS, errorCodeLabel, providerLabel } from "@/lib/labels";
import { useConnectorActions, useConnectors, useStream } from "@/lib/queries";
import type { z } from "zod";
import type { ConnectorSchema } from "@/lib/schemas";
import { formatDateTime, relativeTime } from "@/lib/utils";

type Connector = z.infer<typeof ConnectorSchema>;
/** URI de redirection documentée (assistant p3_oauth_guided) : à déclarer telle quelle chez Google / Microsoft ; l'API doit y être joignable. */
export const REDIRECT_URI = "http://127.0.0.1:18090/api/v1/connectors/oauth/callback";
const INTERVALS = [15, 30, 60, 120, 360, 720, 1440];

const SCOPE_FIELDS: Record<string, { key: string; label: string; required: boolean; hint: string }[]> = {
  google_drive: [{ key: "folder_id", label: "Identifiant du dossier Drive", required: true, hint: "Dans l'URL du dossier : …/folders/<identifiant>." }, { key: "drive_id", label: "Identifiant du drive partagé", required: false, hint: "Laisser vide pour « Mon Drive »." }],
  graph_drive: [{ key: "drive_id", label: "drive_id OneDrive", required: true, hint: "Graph Explorer : GET /me/drive → id." }, { key: "folder_id", label: "folder_id du dossier", required: true, hint: "GET /me/drive/root/children → id." }],
  graph_mail: [{ key: "mailbox_id", label: "Boîte aux lettres", required: true, hint: "Adresse ou identifiant de la boîte." }, { key: "folder_id", label: "Identifiant du dossier Outlook", required: true, hint: "GET /me/mailFolders → id." }],
};

function AddDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const actions = useConnectorActions();
  const { notify } = useToast();
  const [provider, setProvider] = useState("google_drive");
  const [name, setName] = useState("");
  const [supplier, setSupplier] = useState("");
  const [scope, setScope] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setError(null); setScope({}); } }, [open, provider]);
  const fields = SCOPE_FIELDS[provider];
  const missing = !name.trim() || !supplier.trim() || fields.some((f) => f.required && !scope[f.key]?.trim());
  const submit = () => {
    setError(null);
    const clean = Object.fromEntries(fields.filter((f) => scope[f.key]?.trim()).map((f) => [f.key, scope[f.key].trim()]));
    actions.create.mutate({ provider, name: name.trim(), scope: clean, supplier: supplier.trim(), document_type: "invoice" }, {
      onSuccess: () => { notify({ tone: "success", title: "Connecteur configuré", description: "Aucun secret n'est stocké ici. Connectez-le ensuite pour autoriser l'accès en lecture seule." }); setName(""); setSupplier(""); onClose(); },
      onError: (e) => setError(e.message),
    });
  };
  return (
    <Dialog open={open} onClose={onClose} title="Ajouter un connecteur" description="La configuration ne contient aucun secret : les identifiants OAuth et les jetons restent côté serveur.">
      <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="flex flex-col gap-3">
        <Field label="Fournisseur">{(p) => <Select {...p} value={provider} onChange={(e) => setProvider(e.target.value)}><option value="google_drive">Google Drive</option><option value="graph_drive">OneDrive</option><option value="graph_mail">Outlook (pièces jointes)</option></Select>}</Field>
        <Field label="Nom du connecteur">{(p) => <Input {...p} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Fournisseur associé aux documents" hint="Obligatoire.">{(p) => <Input {...p} value={supplier} maxLength={200} onChange={(e) => setSupplier(e.target.value)} />}</Field>
        {fields.map((f) => <Field key={f.key} label={f.label + (f.required ? "" : " (facultatif)")} hint={f.hint}>{(p) => <Input {...p} value={scope[f.key] ?? ""} onChange={(e) => setScope({ ...scope, [f.key]: e.target.value })} />}</Field>)}
        {error && <Alert tone="danger" title="Configuration refusée">{error}</Alert>}
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Annuler</Button><Button type="submit" disabled={missing || actions.create.isPending}>Ajouter</Button></div>
      </form>
    </Dialog>
  );
}

function ConnectorCard({ c }: { c: Connector }) {
  const actions = useConnectorActions();
  const { can } = useAuth();
  const manage = can("connectors:manage"), mayPull = can("connectors:sync");
  const { notify } = useToast();
  const [confirm, setConfirm] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const meta = CONNECTION_LABELS[c.connection];
  const running = c.last_run?.status === "running";

  useEffect(() => { if (waiting && c.connection === "connected") { setWaiting(false); notify({ tone: "success", title: `${c.name} connecté`, description: "Accès en lecture seule accordé." }); } }, [waiting, c.connection, c.name, notify]);
  useEffect(() => { if (!waiting) return; const t = setTimeout(() => setWaiting(false), 5 * 60_000); return () => clearTimeout(t); }, [waiting]);

  const connect = () => actions.connect.mutate(c.id, {
    onSuccess: (r) => { window.open(r.authorization_url, "_blank", "noopener,noreferrer"); setWaiting(true); },
    onError: (e) => notify({ tone: "danger", title: "Connexion impossible", description: e.message }),
  });
  const sync = () => actions.sync.mutate(c.id, { onSuccess: () => notify({ tone: "info", title: "Synchronisation lancée", description: "La première exécution pose une ligne de base sans importer l'existant." }), onError: (e) => notify({ tone: "danger", title: "Synchronisation refusée", description: e.message }) });
  const disconnect = () => actions.disconnect.mutate(c.id, {
    onSuccess: (r) => { setConfirm(false); notify({ tone: "success", title: "Déconnecté", description: `Jeton local supprimé. ${r.remote_revoked === true ? "Révocation confirmée chez le fournisseur." : r.remote_revocation_supported ? "Révocation distante non confirmée." : "Ce fournisseur n'offre pas de révocation distante : retirez le consentement dans votre compte."}` }); },
    onError: (e) => notify({ tone: "danger", title: "Déconnexion impossible", description: e.message }),
  });
  const schedule = (value: string) => actions.schedule.mutate({ id: c.id, minutes: value ? Number(value) : null }, { onError: (e) => notify({ tone: "danger", title: "Planification refusée", description: e.message }) });

  return (
    <Card data-testid="connector-card">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>{c.name}</CardTitle>
          <ConnectionBadge state={c.connection} />
        </div>
        <CardDescription>{providerLabel(c.provider)} · documents associés au fournisseur « {c.supplier} » · dernière synchronisation {relativeTime(c.last_sync_at)}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {c.connection !== "connected" && <Alert tone={meta?.tone === "danger" ? "danger" : "warning"} title={meta?.label}>
          {meta?.help}
          {c.connection === "oauth_client_not_configured" && <p className="mt-1">Créez le client OAuth (Google Cloud ou Microsoft Entra) puis installez-le avec <code className="rounded bg-muted px-1">powershell -ExecutionPolicy Bypass -File .\scripts\p3_oauth_guided.ps1 setup {c.provider === "google_drive" ? "google" : "microsoft"}</code> ; étapes dans docs/v3/P3-oauth-configuration.md. Aucun identifiant n'est jamais saisi dans cette interface.</p>}
        </Alert>}
        {c.last_error && <p className="text-sm text-danger">Dernière erreur : {errorCodeLabel(c.last_error)}</p>}
        <div className="flex flex-wrap items-center gap-2">
          {c.connection === "connected" ? (
            <>
              <Button onClick={sync} disabled={running || actions.sync.isPending || !mayPull} data-testid="sync"><RefreshCw className={`h-4 w-4 ${running ? "animate-spin" : ""}`} /> {running ? "Synchronisation en cours…" : "Synchroniser maintenant"}</Button>
              {manage && <Button variant="outline" onClick={() => setConfirm(true)}><Unplug className="h-4 w-4" /> Déconnecter</Button>}
            </>
          ) : (
            manage ? <Button onClick={connect} disabled={actions.connect.isPending || waiting || c.connection === "secrets_dir_not_configured"} data-testid="connect"><ExternalLink className="h-4 w-4" /> {waiting ? "En attente de l'autorisation…" : c.connection === "reauthorization_required" ? "Reconnecter" : "Connecter (lecture seule)"}</Button> : <p className="text-sm text-muted-foreground">La connexion d'un connecteur est réservée à l'administrateur.</p>
          )}
        </div>
        <div className="flex flex-wrap items-end gap-3 rounded-lg border border-border p-3">
          <Field label="Synchronisation périodique" hint="Désactivée par défaut. Elle ne tourne que si le planificateur global est aussi activé sur le serveur.">
            {(p) => <Select {...p} className="w-48" disabled={!manage} value={c.sync_interval_minutes ?? ""} onChange={(e) => schedule(e.target.value)}><option value="">Désactivée</option>{INTERVALS.map((m) => <option key={m} value={m}>Toutes les {m >= 60 ? `${m / 60} h` : `${m} min`}</option>)}</Select>}
          </Field>
          <div className="flex flex-col gap-1 text-sm" data-testid="lock-state">
            <span className="font-medium">Double verrou</span>
            <span>1. Intervalle du connecteur : {c.sync_interval_minutes ? <Badge tone="info">{c.sync_interval_minutes} min</Badge> : <Badge>aucun</Badge>}</span>
            <span>2. Planificateur global : {c.sync_interval_minutes === null ? <Badge>non observable sans intervalle</Badge> : c.periodic_sync_active ? <Badge tone="success">actif</Badge> : <Badge tone="warning">éteint (CONNECTOR_SCHEDULER_ENABLED)</Badge>}</span>
            <span className="text-xs text-muted-foreground">{c.periodic_sync_active ? "Les synchronisations planifiées s'exécutent automatiquement." : "Aucune synchronisation automatique ne s'exécute actuellement."}</span>
          </div>
        </div>
        <StatsLine connectorId={c.id} />
        <details className="rounded-lg border border-border p-3"><summary className="cursor-pointer text-sm font-medium">Historique des synchronisations</summary><div className="mt-3"><RunsTable connectorId={c.id} /></div></details>
      </CardContent>
      <Dialog open={confirm} onClose={() => setConfirm(false)} title={`Déconnecter « ${c.name} » ?`} description="Le jeton local est supprimé et, si le fournisseur le permet, révoqué. Les documents déjà importés sont conservés.">
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setConfirm(false)}>Annuler</Button><Button variant="danger" onClick={disconnect} disabled={actions.disconnect.isPending} data-testid="confirm-disconnect">Déconnecter</Button></div>
      </Dialog>
    </Card>
  );
}

export function Integrations() {
  const { can } = useAuth();
  const connectors = useConnectors();
  const stream = useStream();
  const [adding, setAdding] = useState(false);
  const list = connectors.data ?? [];
  return (
    <>
      <PageHeader title="Hub d'intégrations" description="États réels, jamais simulés : un connecteur n'est « connecté » que si un jeton valide est présent côté serveur. Aucun secret ni jeton n'est exposé au navigateur." actions={can("connectors:manage") ? <Button onClick={() => setAdding(true)} data-testid="add-connector"><Plus className="h-4 w-4" /> Ajouter un connecteur</Button> : undefined} />
      <Alert tone="info" className="mb-4" title="Parcours OAuth et URI de redirection">
        <p>« Connecter » ouvre la page d'autorisation du fournisseur dans un nouvel onglet ; le retour arrive directement sur l'API locale, à l'URI de redirection à déclarer chez le fournisseur : <code className="break-all rounded bg-muted px-1" data-testid="redirect-uri">{REDIRECT_URI}</code></p>
        <p className="mt-1">L'API doit être joignable à cette adresse (port 18090 par défaut). Seule la lecture est demandée (Drive : <code>drive.readonly</code>, OneDrive : <code>Files.Read</code>, Outlook : <code>Mail.Read</code>). Les connexions réelles sont reportées à la phase P6 : sans identifiants installés, l'état affiché est « Non configuré ».</p>
      </Alert>
      {connectors.isError ? <ErrorState error={connectors.error} onRetry={() => void connectors.refetch()} /> : connectors.isLoading ? <Skeleton className="h-48" /> : list.length === 0 ? (
        <EmptyState icon={<Plug className="h-8 w-8" />} title="Aucun connecteur configuré" action={can("connectors:manage") ? <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Ajouter un connecteur</Button> : undefined}>Google Drive, OneDrive et Outlook sont pris en charge.</EmptyState>
      ) : <div className="grid gap-4 xl:grid-cols-2">{list.map((c) => <ConnectorCard key={c.id} c={c} />)}</div>}
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Hugging Face</CardTitle><CardDescription>Jeux de données publics.</CardDescription></CardHeader>
          <CardContent className="text-sm"><Badge tone="neutral">Ligne de commande uniquement</Badge><p className="mt-2 text-muted-foreground">L'ingestion Hugging Face existe côté serveur mais n'a pas d'API de pilotage : son état n'est pas observable depuis cette interface, et elle n'est donc pas présentée comme un connecteur actif.</p></CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><Folder className="h-4 w-4" /> Dossier surveillé local</CardTitle><CardDescription>Réceptions observées dans le flux local.</CardDescription></CardHeader>
          <CardContent className="text-sm">
            {stream.isError ? <ErrorState error={stream.error} /> : stream.isLoading ? <Skeleton className="h-10" /> : (
              <>
                <p><Badge tone={stream.data!.items.length ? "success" : "neutral"}>{stream.data!.items.length} réception(s) récente(s)</Badge></p>
                {stream.data!.items[0] ? <p className="mt-2 text-muted-foreground">Dernière : « {stream.data!.items[0].name} » le {formatDateTime(stream.data!.items[0].received_at)}.</p> : <p className="mt-2 text-muted-foreground">Aucune réception : le service de surveillance est lancé en ligne de commande (<code>ingestion_stream</code>) ; il n'a pas d'API de pilotage.</p>}
              </>
            )}
          </CardContent>
        </Card>
      </div>
      <AddDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
