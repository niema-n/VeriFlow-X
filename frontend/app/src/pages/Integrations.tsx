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
import { useConnectorActions, useConnectors, useDriveBrowse, useLocalWatcher, useLocalWatcherActions, useStream } from "@/lib/queries";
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

function GoogleDrivePanel({ c }: { c: Connector }) {
  const actions = useConnectorActions();
  const { notify } = useToast();
  const [parent, setParent] = useState(String(c.scope.folder_id));
  const [trail, setTrail] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [pageToken, setPageToken] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<{ id: string; name: string; mimeType: string; size?: string | null; modifiedTime?: string | null }[]>([]);
  const browse = useDriveBrowse(c.id, parent, c.connection === "connected", pageToken);
  const items = [...loaded, ...(browse.data?.items ?? [])];
  const folders = items.filter((item) => item.mimeType === "application/vnd.google-apps.folder");
  const files = items.filter((item) => item.mimeType !== "application/vnd.google-apps.folder");
  const chooseFolder = () => actions.selectFolder.mutate({ id: c.id, folder_id: parent }, {
    onSuccess: () => notify({ tone: "success", title: "Dossier Drive sélectionné", description: "La portée des prochaines synchronisations utilise ce dossier." }),
    onError: (e) => notify({ tone: "danger", title: "Sélection refusée", description: e.message }),
  });
  const importFiles = (ids: string[]) => actions.importFiles.mutate({ id: c.id, file_ids: ids }, {
    onSuccess: () => { setSelected([]); notify({ tone: "info", title: "Import Drive lancé", description: `${ids.length} fichier(s) envoyé(s) au pipeline documentaire.` }); },
    onError: (e) => notify({ tone: "danger", title: "Import Drive refusé", description: e.message }),
  });
  return (
    <section className="rounded-lg border border-border p-3" aria-label="Navigation Google Drive">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">Dossier sélectionné</span><code className="text-xs">{parent}</code>
        <Button variant="outline" disabled={parent === c.scope.folder_id} onClick={() => { setParent(c.scope.folder_id); setTrail([]); setLoaded([]); setPageToken(null); }}>Retour à la portée</Button>
        <Button variant="outline" disabled={trail.length === 0} onClick={() => { setParent(trail.at(-1)!); setTrail(trail.slice(0, -1)); setLoaded([]); setPageToken(null); }}>Dossier précédent</Button>
        <Button variant="outline" onClick={() => { chooseFolder(); setSelected([]); }}>Utiliser ce dossier pour la synchronisation</Button>
      </div>
      {browse.isError ? <ErrorState error={browse.error} onRetry={() => void browse.refetch()} /> : browse.isLoading ? <Skeleton className="mt-3 h-14" /> : (
        <>
          {folders.length > 0 && <ul className="mt-3 flex flex-wrap gap-2">{folders.map((folder) => <li key={folder.id}><Button variant="ghost" onClick={() => { setTrail([...trail, parent]); setParent(folder.id); setSelected([]); setLoaded([]); setPageToken(null); }}><Folder className="h-4 w-4" /> {folder.name}</Button></li>)}</ul>}
          {files.length === 0 ? <p className="mt-3 text-sm text-muted-foreground">Aucun PDF ou image dans ce dossier.</p> : <ul className="mt-3 divide-y divide-border">{files.map((file) => <li key={file.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <label className="flex min-w-0 items-center gap-2 text-sm"><input type="checkbox" checked={selected.includes(file.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, file.id] : selected.filter((id) => id !== file.id))} /><span className="truncate">{file.name}</span><Badge>{file.mimeType.split("/").at(-1)?.toUpperCase()}</Badge></label>
            <Button variant="outline" disabled={actions.importFiles.isPending} onClick={() => importFiles([file.id])}>Importer ce fichier</Button>
          </li>)}</ul>}
          {files.length > 0 && <Button className="mt-3" disabled={!selected.length || actions.importFiles.isPending} onClick={() => importFiles(selected)}>Importer la sélection ({selected.length})</Button>}
          {browse.data?.next_page_token && <Button variant="outline" className="mt-3 ml-2" disabled={browse.isFetching} onClick={() => { setLoaded([...loaded, ...browse.data!.items]); setPageToken(browse.data!.next_page_token!); }}>Afficher plus</Button>}
        </>
      )}
    </section>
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
        {c.provider === "google_drive" && c.connection === "connected" && <GoogleDrivePanel c={c} />}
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
  const watcher = useLocalWatcher();
  const watcherActions = useLocalWatcherActions();
  const [adding, setAdding] = useState(false);
  const [inboxPath, setInboxPath] = useState("");
  const [watchSupplier, setWatchSupplier] = useState("");
  const [watchPoll, setWatchPoll] = useState("3");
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
            {watcher.isError ? <ErrorState error={watcher.error} /> : watcher.isLoading ? <Skeleton className="h-10" /> : <div className="mb-3 flex flex-wrap items-center gap-2" data-testid="local-watcher-state">
              <Badge tone={watcher.data!.state === "running" ? "success" : watcher.data!.state === "error" ? "danger" : "neutral"}>{watcher.data!.state === "running" ? "Surveillance active" : watcher.data!.state === "error" ? "Erreur de surveillance" : "Surveillance arrêtée"}</Badge>
              {watcher.data!.inbox_name && <span>{watcher.data!.inbox_name} · {watcher.data!.supplier} · {watcher.data!.poll_seconds} s</span>}
              <span>{watcher.data!.received} nouveau(x) lot(s)</span>
              {watcher.data!.last_error && <span className="text-danger">{errorCodeLabel(watcher.data!.last_error)}</span>}
            </div>}
            {can("connectors:manage") && <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); watcherActions.start.mutate({ inbox_path: inboxPath.trim(), supplier: watchSupplier.trim(), document_type: "invoice", poll_seconds: Number(watchPoll) }); }}>
              <Field label="Chemin absolu du dossier d'arrivée" hint="Dossier existant, isolé du projet et hors OneDrive.">{(p) => <Input {...p} value={inboxPath} onChange={(e) => setInboxPath(e.target.value)} className="min-w-72" placeholder="C:\\VeriFlowX-Inbox" />}</Field>
              <Field label="Fournisseur associé">{(p) => <Input {...p} value={watchSupplier} onChange={(e) => setWatchSupplier(e.target.value)} maxLength={200} />}</Field>
              <Field label="Intervalle de contrôle">{(p) => <Select {...p} value={watchPoll} onChange={(e) => setWatchPoll(e.target.value)}><option value="1">1 seconde</option><option value="3">3 secondes</option><option value="10">10 secondes</option><option value="30">30 secondes</option><option value="60">60 secondes</option></Select>}</Field>
              {watcher.data?.state === "running" ? <Button type="button" variant="outline" onClick={() => watcherActions.stop.mutate()} disabled={watcherActions.stop.isPending}>Arrêter la surveillance</Button> : <Button type="submit" disabled={!inboxPath.trim() || !watchSupplier.trim() || watcherActions.start.isPending}>Démarrer la surveillance</Button>}
            </form>}
            {watcherActions.start.isError && <Alert tone="danger" title="Démarrage refusé">{watcherActions.start.error.message}</Alert>}
            {stream.isError ? <ErrorState error={stream.error} /> : stream.isLoading ? <Skeleton className="h-10" /> : <p className="text-muted-foreground">{stream.data!.items.length ? `${stream.data!.items.length} réception(s) récente(s) · dernière : « ${stream.data!.items[0].name} » le ${formatDateTime(stream.data!.items[0].received_at)}.` : "Aucune réception locale pour l'instant."}</p>}
          </CardContent>
        </Card>
      </div>
      <AddDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
