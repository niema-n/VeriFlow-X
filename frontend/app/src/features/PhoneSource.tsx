import { useCallback, useEffect, useRef, useState } from "react";
import { Smartphone } from "lucide-react";
import { z } from "zod";
import { Alert } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScanView } from "@/features/ScanView";
import { request } from "@/lib/api";
import type { Candidate } from "@/lib/capture";

const Pairing = z.object({ id: z.string(), url: z.string(), qr_png: z.string(), expires_in: z.number() });
const State = z.object({ state: z.enum(["waiting", "connected", "disconnected"]), offer: z.string().nullable(), offer_id: z.number(), expires_in: z.number() });
const LABELS = { waiting: "En attente du téléphone", connected: "Téléphone connecté", disconnected: "Téléphone déconnecté" };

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

  const drop = useCallback(() => {
    peer.current?.close();
    peer.current = null;
    if (video.current) video.current.srcObject = null;
    setStreaming(false);
    setRtt(null);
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

  useEffect(() => {
    if (!pairing) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const connect = async (sdp: string, offerId: number) => {
      drop();
      const connection = new RTCPeerConnection({ iceServers: [] });  // réseau local seulement
      peer.current = connection;
      connection.ontrack = async (event) => {
        if (!video.current) return;
        video.current.srcObject = event.streams[0] ?? new MediaStream([event.track]);
        await video.current.play().catch(() => undefined);
        setStreaming(true);
      };
      connection.onconnectionstatechange = () => { if (["failed", "closed"].includes(connection.connectionState) && peer.current === connection) drop(); };
      await connection.setRemoteDescription({ type: "offer", sdp });
      await connection.setLocalDescription(await connection.createAnswer());
      await new Promise<void>((done) => {
        if (connection.iceGatheringState === "complete") return done();
        const limit = setTimeout(done, 3000);
        connection.addEventListener("icegatheringstatechange", () => { if (connection.iceGatheringState === "complete") { clearTimeout(limit); done(); } });
      });
      await request("POST", `/captures/pairing/${pairing.id}/answer`, z.looseObject({}), { json: { offer_id: offerId, sdp: connection.localDescription!.sdp } });
    };
    const poll = async () => {
      try {
        const next = await request("GET", `/captures/pairing/${pairing.id}`, State);
        if (stopped) return;
        setState(next.state);
        setRemaining(next.expires_in);
        setError(null);
        if (next.offer) await connect(next.offer, next.offer_id);
        const stats = await peer.current?.getStats();
        stats?.forEach((s) => { if (s.type === "candidate-pair" && s.state === "succeeded" && s.currentRoundTripTime !== undefined) setRtt(Math.round(s.currentRoundTripTime * 1000)); });
      } catch (e) {
        if (stopped) return;
        const message = e instanceof Error ? e.message : "Liaison interrompue.";
        setError(message);
        if (/introuvable|expiré/i.test(message)) { drop(); setPairing(null); return; }
      }
      if (!stopped) timer = setTimeout(() => void poll(), 1000);
    };
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [pairing, drop]);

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
            <Badge tone={state === "connected" ? "success" : state === "waiting" ? "info" : "warning"}>{LABELS[state]}</Badge>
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
              </div>
            </div>
          )}
        </>
      )}
      <ScanView video={video} active={streaming} source="phone" count={count} onCandidate={onCandidate} label="Vidéo du téléphone" />
    </div>
  );
}
