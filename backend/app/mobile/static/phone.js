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
  let stream = null, socket = null, peer = null, facing = "environment", wanted = false, retry = 0;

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
    stream.getVideoTracks()[0].addEventListener("ended", () => say("La caméra s'est arrêtée. Appuyez sur Démarrer."));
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

  function connect() {
    socket = new WebSocket(`wss://${location.host}/ws`);
    socket.addEventListener("open", () => socket.send(JSON.stringify({ token, device })));
    socket.addEventListener("message", async (event) => {
      const message = JSON.parse(event.data);
      if (message.type === "joined") { say("Appairé. Connexion de la vidéo…"); await offer(); }
      if (message.type === "answer") {
        await peer.setRemoteDescription({ type: "answer", sdp: message.sdp });
        await Promise.all(peer.getSenders().map(keepResolution));
      }
      if (message.type === "error") { wanted = false; say(message.message); stop(false); }
      if (message.type === "closed") { wanted = false; say("Session terminée depuis l'ordinateur."); stop(false); }
    });
    socket.addEventListener("close", () => { if (wanted) reconnect("Connexion interrompue."); });
  }

  function reconnect(why) {
    if (!wanted || retry > 5) { say(`${why} Générez un nouveau code sur l'ordinateur.`); return; }
    retry += 1;
    say(`${why} Reprise (${retry}/5)…`);
    if (socket && socket.readyState === WebSocket.OPEN) { socket.close(); return; }
    setTimeout(connect, 1000 * retry);
  }

  function stop(message = true) {
    wanted = false;
    socket?.close(); peer?.close();
    stream?.getTracks().forEach((t) => t.stop());
    stream = null; $("preview").srcObject = null;
    $("start").disabled = false; $("stop").disabled = true; $("flip").disabled = true;
    if (message) say("Arrêté.");
  }

  $("start").addEventListener("click", async () => {
    if (!token) return say("Scannez le code affiché sur l'ordinateur.");
    if (!navigator.mediaDevices?.getUserMedia) return say("Ce navigateur n'autorise pas la caméra sur cette adresse.");
    try { await camera(); } catch (error) { return say(ERRORS[error.name] || "Impossible de démarrer la caméra."); }
    $("start").disabled = true; $("stop").disabled = false; $("flip").disabled = false;
    wanted = true; retry = 0; say("Appairage…"); connect();
  });
  $("flip").addEventListener("click", async () => {
    facing = facing === "environment" ? "user" : "environment";
    try {
      await camera();
      await peer?.getSenders()[0]?.replaceTrack(stream.getVideoTracks()[0]);
    } catch (error) { say(ERRORS[error.name] || "Changement de caméra impossible."); }
  });
  $("stop").addEventListener("click", () => stop());
  window.addEventListener("online", () => { if (wanted) reconnect("Réseau retrouvé."); });
})();
