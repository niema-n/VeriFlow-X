import { useCallback, useEffect, useRef, useState } from "react";
import { Smartphone } from "lucide-react";
import { z } from "zod";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScanView } from "@/features/ScanView";
import { ApiError, request } from "@/lib/api";
import { nextDelay } from "@/lib/scan";
import type { Candidate } from "@/lib/capture";
import { toCandidate } from "@/lib/candidate";
import { analyzeImage } from "@/lib/queries";

const Pairing = z.object({ id: z.string(), url: z.string(), qr_png: z.string(), expires_in: z.number(), ca_url: z.string().optional(), ca_fingerprint: z.string().optional() });
const State = z.object({ state: z.enum(["waiting", "connected", "disconnected"]), offer: z.string().nullable(), offer_id: z.number(), expires_in: z.number(), photo_id: z.number().optional() });
/** État affiché : la signalisation, la liaison vidéo ET l'arrivée d'images doivent être bonnes pour dire « connecté ». */
function status(state: "waiting" | "connected" | "disconnected", link: RTCPeerConnectionState | null, streaming: boolean, frozen: boolean) {
  if (state === "waiting") return { label: "En attente du téléphone", tone: "info" as const };
  if (state === "disconnected") return { label: "Téléphone déconnecté", tone: "warning" as const };
  if (link === "connected" && streaming && !frozen) return { label: "Téléphone connecté", tone: "success" as const };
  if (frozen) return { label: "Vidéo interrompue", tone: "danger" as const };
  return { label: link === "failed" || link === "disconnected" ? "Reconnexion en cours" : "Connexion de la vidéo…", tone: "warning" as const };
}

/** Caméra du téléphone : appairage temporaire par QR Code, puis vidéo WebRTC reçue directement par ce navigateur. */
export function PhoneSource({ onCandidate, count }: { onCandidate: (c: Candidate) => void; count: number }) {
  const video = useRef<HTMLVideoElement>(null);
  const peer = useRef<RTCPeerConnection | null>(null);
  const [pairing, setPairing] = useState<z.infer<typeof Pairing> | null>(null);
  const [state, setState] = useState<z.infer<typeof State>["state"]>("waiting");
  const [remaining, setRemaining] = useState(0);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rtt, setRtt] = useState<number | null>(null);
  const [link, setLink] = useState<RTCPeerConnectionState | null>(null);
  const [frozen, setFrozen] = useState(false);
  const [size, setSize] = useState<[number, number] | null>(null);

  const drop = useCallback(() => {
    peer.current?.close();
    peer.current = null;
    if (video.current) video.current.srcObject = null;
    setStreaming(false);
    setRtt(null);
    setLink(null);
    setSize(null);
  }, []);

  const stop = useCallback(async (id: string | null) => {
    drop();
    setPairing(null);
    if (id) await request("POST", `/captures/pairing/${id}/close`, z.looseObject({}), { json: {} }).catch(() => undefined);
  }, [drop]);
  const current = useRef<string | null>(null);
  current.current = pairing?.id ?? null;
  useEffect(() => () => { void stop(current.current); }, [stop]);

  const start = async () => {
    setError(null);
    try {
      const created = await request("POST", "/captures/pairing", Pairing, { json: {} });
      setState("waiting");
      setRemaining(created.expires_in);
      setPairing(created);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Appairage impossible.");
    }
  };

  const [received, setReceived] = useState<string | null>(null);
  const receivePhoto = useCallback(async (id: string) => {
    const response = await fetch(`/api/v1/captures/pairing/${id}/photo`, { credentials: "same-origin" });
    if (!response.ok) throw new Error("Photo indisponible.");
    const blob = await response.blob();                      // octets d'origine : l'original est préservé
    const analysis = await analyzeImage(blob);
    onCandidate(toCandidate(blob, analysis, { source: "phone", manual: true, fullResolution: true }));
    setReceived(`Photo haute définition reçue : ${analysis.width}×${analysis.height}.`);
  }, [onCandidate]);

  useEffect(() => {
    if (!pairing) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let handled = 0;                                            // dernière offre traitée : jamais deux fois
    let photo = 0;                                              // dernière photo haute définition reçue
    let pending: { offer_id: number; sdp: string } | null = null;  // réponse à (re)transmettre
    let refusals = 0;
    const connect = async (sdp: string, offerId: number) => {
      drop();
      const connection = new RTCPeerConnection({ iceServers: [] });  // réseau local seulement
      peer.current = connection;
      connection.ontrack = (event) => {
        const element = video.current;
        if (!element) return;
        element.srcObject = event.streams[0] ?? new MediaStream([event.track]);
        element.onresize = () => setSize([element.videoWidth, element.videoHeight]);
        void element.play().catch(() => undefined);
        setStreaming(true);
      };
      connection.onconnectionstatechange = () => { if (peer.current === connection) setLink(connection.connectionState); };
      await connection.setRemoteDescription({ type: "offer", sdp });
      await connection.setLocalDescription(await connection.createAnswer());
      await new Promise<void>((done) => {
        if (connection.iceGatheringState === "complete") return done();
        const limit = setTimeout(done, 3000);
        connection.addEventListener("icegatheringstatechange", () => { if (connection.iceGatheringState === "complete") { clearTimeout(limit); done(); } });
      });
      pending = { offer_id: offerId, sdp: connection.localDescription!.sdp };
    };
    const poll = async () => {
      let delay: number;
      try {
        const next = await request("GET", `/captures/pairing/${pairing.id}`, State);
        if (stopped) return;
        refusals = 0;
        setState(next.state);
        setRemaining(next.expires_in);
        setError(null);
        if (next.offer && next.offer_id !== handled) { handled = next.offer_id; await connect(next.offer, next.offer_id); }
        if (pending) {   // un envoi refusé ou perdu est retenté : la liaison en cours n'est pas détruite
          await request("POST", `/captures/pairing/${pairing.id}/answer`, z.looseObject({}), { json: pending });
          pending = null;
        }
        if ((next.photo_id ?? 0) > photo) {
          photo = next.photo_id!;
          await receivePhoto(pairing.id);
        }
        if (next.state === "disconnected" && peer.current) drop();   // le téléphone est parti : plus d'image périmée
        const stats = await peer.current?.getStats();
        stats?.forEach((s) => { if (s.type === "candidate-pair" && s.nominated && s.currentRoundTripTime !== undefined) setRtt(Math.round(s.currentRoundTripTime * 1000)); });
        delay = next.state === "connected" && peer.current?.connectionState === "connected" ? 2000 : 1000;
      } catch (e) {
        if (stopped) return;
        const message = e instanceof Error ? e.message : "Liaison interrompue.";
        if (/introuvable|expiré/i.test(message)) { setError(message); drop(); setPairing(null); return; }
        if (e instanceof ApiError && e.status === 429) refusals += 1;
        else if (e instanceof ApiError && e.status === 409) pending = null;   // l'offre a changé : la suivante sera traitée
        else setError(message);
        delay = nextDelay(0, refusals, 1500);
      }
      if (!stopped) timer = setTimeout(() => void poll(), delay);
    };
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [pairing, drop, receivePhoto]);

  return (
    <div className="flex flex-col gap-4">
      {!pairing && (
        <>
          <Alert tone="info" title="Utiliser la caméra de votre téléphone">
            Le téléphone et l'ordinateur doivent être sur le même réseau Wi-Fi. Le code est temporaire et à usage unique. Le navigateur du téléphone affichera un avertissement de certificat (auto-signé, local) à accepter.
          </Alert>
          <div><Button onClick={() => void start()} data-testid="pair-phone"><Smartphone className="h-4 w-4" /> Associer un téléphone</Button></div>
        </>
      )}
      {error && <Alert tone="danger" title="Connexion téléphone">{error}</Alert>}
      {pairing && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={status(state, link, streaming, frozen).tone}>{status(state, link, streaming, frozen).label}</Badge>
            {size && <Badge tone={Math.min(...size) >= 720 ? "neutral" : "warning"}>reçu {size[0]}×{size[1]}{Math.min(...size) >= 720 ? "" : " : trop faible pour l'OCR"}</Badge>}
            {rtt !== null && <Badge tone="neutral">latence réseau {rtt} ms</Badge>}
            <span className="text-muted-foreground tabular">expire dans {Math.floor(remaining / 60)} min {String(remaining % 60).padStart(2, "0")} s</span>
            <Button size="sm" variant="outline" onClick={() => void stop(pairing.id)}>Terminer l'appairage</Button>
          </div>
          {!streaming && (
            <div className="flex flex-wrap items-center gap-4 rounded-xl border border-border p-4">
              <img src={`data:image/png;base64,${pairing.qr_png}`} alt="QR Code d'appairage à scanner avec le téléphone" className="h-44 w-44 rounded-lg bg-white" data-testid="pairing-qr" />
              <div className="min-w-0 text-sm">
                <p>1. Scannez ce code avec le téléphone.</p><p>2. Acceptez l'avertissement de certificat.</p><p>3. Touchez « Démarrer la caméra ».</p>
                <p className="mt-2 break-all text-xs text-muted-foreground" data-testid="pairing-url">{pairing.url}</p>
                {pairing.ca_url && (
                  <details className="mt-2 text-xs"><summary className="cursor-pointer font-medium">iPhone : installer le certificat local (recommandé)</summary>
                    <p className="mt-1">Ouvrez <span className="break-all font-mono">{pairing.ca_url}</span> dans Safari, installez le profil, puis activez-le dans Réglages → Général → Informations → Réglages des certificats.</p>
                    <p className="mt-1">Avant d'activer, vérifiez l'empreinte SHA-256 : <span className="break-all font-mono" data-testid="ca-fingerprint">{pairing.ca_fingerprint}</span></p>
                  </details>
                )}
              </div>
            </div>
          )}
        </>
      )}
      {streaming && !received && <Alert tone="info" title="Pour une bonne lecture, utilisez la photo haute définition">Sur le téléphone, touchez « Photo haute définition ». Les images prises dans la vidéo sont moins nettes et lisent mal les petits caractères.</Alert>}
      {received && <Alert tone="success">{received}</Alert>}
      <ScanView video={video} active={streaming} source="phone" count={count} onCandidate={onCandidate} label="Vidéo du téléphone" onFrozen={setFrozen} />
    </div>
  );
}
