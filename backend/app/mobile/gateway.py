"""Passerelle téléphone (CAM.02, CAM.11). Démarrée à la demande, jamais avec l'application.

Deux écoutes distinctes :
- « public » (HTTPS, réseau local) : la page du téléphone et sa signalisation WebSocket, RIEN d'autre de l'application ;
- « interne » (réseau Docker seulement, port non publié) : l'API, qui a déjà authentifié la personne, gère les sessions.
La vidéo ne transite pas par ici : WebRTC la transmet directement du téléphone au navigateur de l'ordinateur.
"""

import asyncio
import base64
import datetime as dt
import ipaddress
import json
import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.mobile import pairing

PUBLIC_HOST = os.environ.get("MOBILE_PUBLIC_HOST", "127.0.0.1")
PUBLIC_PORT = int(os.environ.get("MOBILE_PUBLIC_PORT", "18443"))
STATIC = Path(__file__).parent / "static"
MAX_MESSAGE = 64 * 1024
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'"


def origin() -> str:
    return f"https://{PUBLIC_HOST}:{PUBLIC_PORT}"


def qr_png(text: str) -> str:
    import cv2
    code = cv2.QRCodeEncoder.create().encode(text)
    code = cv2.copyMakeBorder(cv2.resize(code, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST),
                              24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
    return base64.b64encode(cv2.imencode(".png", code)[1].tobytes()).decode("ascii")


def public_app(store: pairing.Store, allowed_origin: str, public_ca: bytes | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update({"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                                 "Permissions-Policy": "camera=(self), microphone=()"})
        return response

    @app.get("/")
    def page():
        return FileResponse(STATIC / "phone.html", media_type="text/html; charset=utf-8")

    @app.get("/phone.js")
    def script():
        return FileResponse(STATIC / "phone.js", media_type="text/javascript; charset=utf-8")

    @app.get("/phone.css")
    def style():
        return FileResponse(STATIC / "phone.css", media_type="text/css; charset=utf-8")

    @app.post("/photo")
    async def photo(request: Request):
        if request.headers.get("origin") != allowed_origin:
            raise HTTPException(403, "Origine refusée.")
        try:
            session = store.authenticate(request.headers.get("x-pairing-token", ""), request.headers.get("x-device", ""))
            data = bytearray()
            async for chunk in request.stream():
                data += chunk
                if len(data) > pairing.MAX_PHOTO:
                    raise pairing.PairingError(413, "Photo supérieure à 12 Mo.")
            store.set_photo(session, bytes(data))
        except pairing.PairingError as error:
            raise HTTPException(error.status, str(error)) from None
        return {"received": len(data)}

    @app.get("/ca.cer")
    def local_authority():
        if public_ca is None:
            raise HTTPException(404)
        return Response(public_ca, media_type="application/x-x509-ca-cert",
                        headers={"Content-Disposition": 'attachment; filename="veriflow-local.cer"'})

    @app.websocket("/ws")
    async def signal(socket: WebSocket):
        if socket.headers.get("origin") != allowed_origin:
            await socket.close(code=4403)
            return
        await socket.accept()
        session = None
        try:
            hello = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
            session = store.join(str(hello.get("token", "")), str(hello.get("device", "")), socket)
            await socket.send_json({"type": "joined"})
            sent = 0
            while store.sessions.get(session.id) is session and session.expires_at() > store.clock():
                try:
                    raw = await asyncio.wait_for(socket.receive_text(), 0.5)
                except asyncio.TimeoutError:
                    raw = None
                if raw is not None:
                    if len(raw) > MAX_MESSAGE:
                        break
                    message = json.loads(raw)
                    if message.get("type") == "offer":
                        store.set_offer(session, message.get("sdp"))
                if session.answer is not None and sent != session.offer_id:
                    sent = session.offer_id
                    await socket.send_json({"type": "answer", "sdp": session.answer})
            await socket.send_json({"type": "closed"})
            await socket.close()
        except pairing.PairingError as error:
            await socket.send_json({"type": "error", "message": str(error)})
            await socket.close(code=4403)
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, AttributeError, RuntimeError):
            pass
        finally:
            if session is not None:
                store.leave(session, socket)

    return app


class Owner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: str = Field(min_length=1, max_length=200)


class Answer(Owner):
    offer_id: int = Field(ge=1)
    sdp: str = Field(min_length=3, max_length=pairing.MAX_SDP)


def internal_app(store: pairing.Store, public_origin: str, ca_fingerprint: str = "") -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def call(action):
        try:
            return action()
        except pairing.PairingError as error:
            raise HTTPException(error.status, str(error)) from None

    @app.post("/sessions")
    def create(body: Owner):
        session, token = call(lambda: store.create(body.owner))
        url = f"{public_origin}/#t={token}"   # fragment : jamais transmis ni journalisé par le serveur web
        return {"id": session.id, "url": url, "qr_png": qr_png(url), "expires_in": pairing.PAIR_TTL,
                "ca_url": f"{public_origin}/ca.cer", "ca_fingerprint": ca_fingerprint}

    @app.post("/sessions/{session_id}/state")
    def state(session_id: str, body: Owner):
        session = call(lambda: store.get(session_id, body.owner))
        pending = session.offer is not None and session.answer is None
        return {"state": session.state(), "offer": session.offer if pending else None, "offer_id": session.offer_id,
                "expires_in": max(0, int(session.expires_at() - store.clock())), "photo_id": session.photo_id}

    @app.post("/sessions/{session_id}/photo")
    def read_photo(session_id: str, body: Owner):
        session = call(lambda: store.get(session_id, body.owner))
        if session.photo is None:
            raise HTTPException(404, "Aucune photo reçue.")
        kind = "image/png" if session.photo[:4] == b"\x89PNG" else "image/jpeg"
        return Response(session.photo, media_type=kind, headers={"Cache-Control": "no-store"})

    @app.post("/sessions/{session_id}/answer")
    def answer(session_id: str, body: Answer):
        session = call(lambda: store.get(session_id, body.owner))
        if body.offer_id != session.offer_id or not body.sdp.startswith("v=0"):
            raise HTTPException(409, "La connexion du téléphone a changé. Reprise en cours.")
        session.answer = body.sdp
        return {"ok": True}

    @app.post("/sessions/{session_id}/close")
    def close(session_id: str, body: Owner):
        call(lambda: store.get(session_id, body.owner))
        store.close(session_id)
        return {"closed": True}

    return app


PRIVATE_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
LEAF_DAYS = 397   # Safari refuse un certificat serveur de plus de 398 jours


def _pem_key(key):
    from cryptography.hazmat.primitives import serialization
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def authority(directory: Path):
    """Autorité locale, créée une fois puis réutilisée (le téléphone ne l'installe qu'une fois). Elle ne peut signer
    que des adresses privées (contraintes de noms) : sa clé ne permettrait pas d'imiter un site Internet."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert_path, key_path = directory / "ca.pem", directory / "ca-key.pem"
    if cert_path.exists() and key_path.exists():
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if cert.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=LEAF_DAYS):
            return cert, serialization.load_pem_private_key(key_path.read_bytes(), None)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VeriFlow X - autorite locale de ce PC")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=825))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.NameConstraints(permitted_subtrees=[
                *(x509.IPAddress(ipaddress.ip_network(net)) for net in PRIVATE_NETWORKS),
                x509.DNSName("veriflow.invalid")], excluded_subtrees=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(_pem_key(key))
    os.chmod(key_path, 0o600)
    return cert, key


def fingerprint(cert) -> str:
    from cryptography.hazmat.primitives import hashes
    return ":".join(f"{byte:02X}" for byte in cert.fingerprint(hashes.SHA256()))


def certificate(host: str, directory: Path) -> tuple[str, str]:
    """Certificat serveur de l'adresse locale, signé par l'autorité locale."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    ca, ca_key = authority(directory)
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
            .issuer_name(ca.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=LEAF_DAYS))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    cert_path, key_path = directory / "cert.pem", directory / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM)
                          + ca.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(_pem_key(key))
    os.chmod(key_path, 0o600)
    return str(cert_path), str(key_path)


async def serve():  # pragma: no cover - exercé par les parcours navigateur
    import uvicorn
    store = pairing.Store()
    directory = Path(os.environ.get("MOBILE_CERT_DIR") or tempfile.mkdtemp(prefix="veriflow-mobile-"))
    cert, key = certificate(PUBLIC_HOST, directory)
    ca, _ = authority(directory)
    options = {"log_level": "warning", "access_log": False}
    from cryptography.hazmat.primitives import serialization
    public_ca = ca.public_bytes(serialization.Encoding.DER)   # certificat public seulement, jamais la clé
    public = uvicorn.Server(uvicorn.Config(public_app(store, origin(), public_ca), host="0.0.0.0", port=8443,
                                           ssl_certfile=cert, ssl_keyfile=key, ws_max_size=MAX_MESSAGE, **options))
    internal = uvicorn.Server(uvicorn.Config(internal_app(store, origin(), fingerprint(ca)), host="0.0.0.0", port=8444, **options))
    await asyncio.gather(public.serve(), internal.serve())


if __name__ == "__main__":
    asyncio.run(serve())
