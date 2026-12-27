"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const say = (text) => { $("status").textContent = text; };
  const token = new URLSearchParams(location.hash.slice(1)).get("t");
  // secret propre à cet appareil : lui seul peut reprendre la session après une coupure
  let device = sessionStorage.getItem("vfx-device");
  if (!device) {
    device = Array.from(crypto.getRandomValues(new Uint8Array(24)), (b) => b.toString(16).padStart(2, "0")).join("");
    sessionStorage.setItem("vfx-device", device);
  }
  let stream = null, socket = null, peer = null, facing = "environment", wanted = false, retry = 0, lock = null, pending = null;

  // l'écran qui s'éteint coupe la caméra d'iOS : on demande de le garder allumé
  async function keepAwake() { try { lock = await navigator.wakeLock?.request("screen"); } catch { /* non pris en charge */ } }

  const ERRORS = {
    NotAllowedError: "Accès à la caméra refusé. Autorisez-la dans les réglages du navigateur, puis réessayez.",
    NotFoundError: "Aucune caméra trouvée.", NotReadableError: "La caméra est utilisée par une autre application.",
  };

  async function camera() {
    stream?.getTracks().forEach((t) => t.stop());
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1080 } },
    });
    $("preview").srcObject = stream;
    stream.getVideoTracks()[0].contentHint = "detail";   // texte : la netteté prime sur la fluidité
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => { if (wanted) say("La caméra s'est arrêtée : reprise dès le retour sur cette page."); });
    track.addEventListener("mute", () => say("Caméra suspendue par le téléphone."));
    track.addEventListener("unmute", () => say("Caméra reprise."));
  }

  // Sans ces réglages, WebRTC réduit fortement l'image (480×270 mesuré) : le document devient illisible pour l'OCR.
  async function keepResolution(sender) {
    const parameters = sender.getParameters();
    if (!parameters.encodings?.length) parameters.encodings = [{}];
    parameters.degradationPreference = "maintain-resolution";
    Object.assign(parameters.encodings[0], { maxBitrate: 12_000_000, maxFramerate: 15, scaleResolutionDownBy: 1 });
    try { await sender.setParameters(parameters); } catch { /* navigateur sans ce réglage : la résolution est contrôlée à la capture */ }
  }

  async function offer() {
    peer?.close();
    peer = new RTCPeerConnection({ iceServers: [] });   // réseau local seulement : aucun serveur extérieur
    stream.getTracks().forEach((t) => peer.addTrack(t, stream));
    peer.addEventListener("connectionstatechange", () => {
      if (peer.connectionState === "connected") { say("Connecté : la vidéo est affichée sur l'ordinateur."); retry = 0; }
      if (peer.connectionState === "failed") reconnect("Connexion vidéo perdue.");
      if (peer.connectionState === "disconnected") {
        const current = peer;
        clearTimeout(pending);
        pending = setTimeout(() => { if (wanted && peer === current && current.connectionState !== "connected") reconnect("Connexion vidéo interrompue."); }, 6000);
      }
    });
    await Promise.all(peer.getSenders().map(keepResolution));
    await peer.setLocalDescription(await peer.createOffer());
    await new Promise((done) => {
      if (peer.iceGatheringState === "complete") return done();
      const timer = setTimeout(done, 3000);
      peer.addEventListener("icegatheringstatechange", () => {
        if (peer.iceGatheringState === "complete") { clearTimeout(timer); done(); }
      });
    });
    socket.send(JSON.stringify({ type: "offer", sdp: peer.localDescription.sdp }));
  }

  function photos(enabled) {
    $("photo").disabled = !enabled;
    $("photo-label").setAttribute("aria-disabled", String(!enabled));
  }

  // Photo de l'appareil photo (pleine résolution), envoyée telle quelle : aucune recompression.
  async function sendPhoto(file) {
    say(`Envoi de la photo (${(file.size / 1048576).toFixed(1)} Mo)…`);
    try {
      const response = await fetch("/photo", { method: "POST", body: file,
        headers: { "Content-Type": "application/octet-stream", "X-Pairing-Token": token, "X-Device": device } });
      say(response.ok ? "Photo reçue par l'ordinateur." : (await response.json()).detail || "Envoi refusé.");
    } catch { say("Envoi impossible : vérifiez le réseau et réessayez."); }
  }

  function connect() {
    socket = new WebSocket(`wss://${location.host}/ws`);
    socket.addEventListener("open", () => socket.send(JSON.stringify({ token, device })));
    socket.addEventListener("message", async (event) => {
      const message = JSON.parse(event.data);
      if (message.type === "joined") { say("Appairé. Connexion de la vidéo…"); photos(true); await offer(); }
      if (message.type === "answer") {
        await peer.setRemoteDescription({ type: "answer", sdp: message.sdp });
        await Promise.all(peer.getSenders().map(keepResolution));
      }
      if (message.type === "error") { wanted = false; say(message.message); stop(false); }
      if (message.type === "closed") { wanted = false; say("Session terminée depuis l'ordinateur."); stop(false); }
    });
    socket.addEventListener("close", () => { if (wanted) { clearTimeout(pending); pending = setTimeout(connect, 1000 * Math.max(1, retry)); } });
  }

  function reconnect(why) {
    if (!wanted || retry > 5) { say(`${why} Générez un nouveau code sur l'ordinateur.`); return; }
    retry += 1;
    say(`${why} Reprise (${retry}/5)…`);
    // fermer déclenche l'événement « close », qui relance : une seule relance à la fois
    if (socket && socket.readyState === WebSocket.OPEN) { socket.close(); return; }
    clearTimeout(pending);
    pending = setTimeout(connect, 1000 * retry);
  }

  function stop(message = true) {
    wanted = false;
    clearTimeout(pending); lock?.release?.(); lock = null;
    socket?.close(); peer?.close();
    stream?.getTracks().forEach((t) => t.stop());
    stream = null; $("preview").srcObject = null;
    $("start").disabled = false; $("stop").disabled = true; $("flip").disabled = true; photos(false);
    if (message) say("Arrêté.");
  }

  $("start").addEventListener("click", async () => {
    if (!token) return say("Scannez le code affiché sur l'ordinateur.");
    if (!navigator.mediaDevices?.getUserMedia) return say("Ce navigateur n'autorise pas la caméra sur cette adresse.");
    try { await camera(); } catch (error) { return say(ERRORS[error.name] || "Impossible de démarrer la caméra."); }
    $("start").disabled = true; $("stop").disabled = false; $("flip").disabled = false;
    wanted = true; retry = 0; say("Appairage…"); connect(); await keepAwake();
  });
  $("flip").addEventListener("click", async () => {
    facing = facing === "environment" ? "user" : "environment";
    try {
      await camera();
      await peer?.getSenders()[0]?.replaceTrack(stream.getVideoTracks()[0]);
    } catch (error) { say(ERRORS[error.name] || "Changement de caméra impossible."); }
  });
  $("stop").addEventListener("click", () => stop());
  $("photo").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (file) await sendPhoto(file);
  });
  window.addEventListener("online", () => { if (wanted) { retry = 0; reconnect("Réseau retrouvé."); } });
  document.addEventListener("visibilitychange", async () => {
    if (!wanted || document.visibilityState !== "visible") return;
    await keepAwake();
    const track = stream?.getVideoTracks()[0];
    if (track && track.readyState === "live" && !track.muted && peer?.connectionState === "connected") return;
    try { await camera(); retry = 0; reconnect("Retour sur la page."); } catch (error) { say(ERRORS[error.name] || "Caméra indisponible."); }
  });
})();
