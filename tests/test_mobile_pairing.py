"""CAM.02 / CAM.11 — appairage temporaire : usage unique, expiration, isolation, origine, contrôle d'accès."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.mobile import pairing
from backend.app.mobile.gateway import certificate, internal_app, public_app
from backend.app.security import rbac

ORIGIN = "https://192.168.1.20:18443"
OFFER = "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\n"


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup():
    clock = Clock()
    store = pairing.Store(clock)
    return store, clock, TestClient(public_app(store, ORIGIN)), TestClient(internal_app(store, ORIGIN))


def create(internal, owner="operateur"):
    body = internal.post("/sessions", json={"owner": owner}).json()
    return body, body["url"].split("#t=")[1]


def phone(public, origin=ORIGIN):
    return public.websocket_connect("/ws", headers={"origin": origin})


def test_session_carries_a_secret_in_the_fragment_and_a_qr(setup):
    _, _, _, internal = setup
    body, token = create(internal)
    assert body["url"].startswith(ORIGIN + "/#t=") and len(token) >= 40 and body["expires_in"] == pairing.PAIR_TTL
    assert body["qr_png"].startswith("iVBOR")


def test_offer_and_answer_reach_each_side(setup):
    _, _, public, internal = setup
    body, token = create(internal)
    with phone(public) as socket:
        socket.send_json({"token": token, "device": "tel-1"})
        assert socket.receive_json() == {"type": "joined"}
        socket.send_json({"type": "offer", "sdp": OFFER})
        for _ in range(100):
            state = internal.post(f"/sessions/{body['id']}/state", json={"owner": "operateur"}).json()
            if state["offer"]:
                break
        assert state["state"] == "connected" and state["offer"] == OFFER
        answer = {"owner": "operateur", "offer_id": state["offer_id"], "sdp": OFFER}
        assert internal.post(f"/sessions/{body['id']}/answer", json=answer).status_code == 200
        assert socket.receive_json() == {"type": "answer", "sdp": OFFER}


def test_code_is_single_device_and_only_that_device_can_resume(setup):
    store, _, _, internal = setup
    body, token = create(internal)
    session = store.join(token, "tel-1", "a")
    with pytest.raises(pairing.PairingError, match="autre appareil"):
        store.join(token, "tel-2", "b")
    store.leave(session, "a")
    assert session.state() == "disconnected"
    assert store.join(token, "tel-1", "c") is session


def test_code_expires_and_sessions_end(setup):
    store, clock, _, internal = setup
    body, token = create(internal)
    clock.now += pairing.PAIR_TTL + 1
    with pytest.raises(pairing.PairingError, match="expiré"):
        store.join(token, "tel-1", "a")
    body, token = create(internal)
    store.join(token, "tel-1", "a")
    clock.now += pairing.SESSION_TTL + 1
    assert internal.post(f"/sessions/{body['id']}/state", json={"owner": "operateur"}).status_code == 404


def test_another_person_cannot_read_answer_or_close_a_session(setup):
    store, _, _, internal = setup
    body, _ = create(internal)
    for path, extra in (("state", {}), ("close", {}), ("answer", {"offer_id": 1, "sdp": OFFER})):
        assert internal.post(f"/sessions/{body['id']}/{path}", json={"owner": "intrus", **extra}).status_code == 404
    assert body["id"] in store.sessions
    other, _ = create(internal, "autre")
    create(internal)  # nouveau code : l'ancien de la même personne est révoqué, pas celui des autres
    assert body["id"] not in store.sessions and other["id"] in store.sessions


def test_wrong_origin_or_token_is_refused(setup):
    _, _, public, internal = setup
    _, token = create(internal)
    with pytest.raises(WebSocketDisconnect):
        with phone(public, "https://evil.example") as socket:
            socket.receive_json()
    with phone(public) as socket:
        socket.send_json({"token": token[:-2] + "xx", "device": "tel-1"})
        assert socket.receive_json()["type"] == "error"


def test_public_side_exposes_only_the_phone_page(setup):
    _, _, public, _ = setup
    assert public.get("/").status_code == 200 and "script-src 'self'" in public.get("/").headers["content-security-policy"]
    for path in ("/sessions", "/api/v1/documents/", "/docs", "/openapi.json", "/../backend/app/core/config.py"):
        assert public.get(path).status_code == 404, path
    assert public.post("/sessions", json={"owner": "x"}).status_code == 404


def test_certificate_names_the_local_address(tmp_path):
    from cryptography import x509
    cert, key = certificate("192.168.1.20", tmp_path)
    names = x509.load_pem_x509_certificate(open(cert, "rb").read()).extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value
    assert [str(value) for value in names.get_values_for_type(x509.IPAddress)] == ["192.168.1.20"]


def test_only_capture_users_can_pair():
    for method, path in (("POST", "/captures/pairing"), ("GET", "/captures/pairing/0123456789abcdef"),
                         ("POST", "/captures/pairing/0123456789abcdef/answer"),
                         ("POST", "/captures/pairing/0123456789abcdef/close")):
        assert rbac.classify(method, path)[1] == "captures:use"
    assert [role for role in rbac.ROLES if rbac.allowed(role, "captures:use")] == ["operator"]


def test_local_authority_is_kept_limited_to_private_addresses_and_leaf_is_acceptable_to_safari(tmp_path):
    from cryptography import x509
    from cryptography.x509.oid import ExtendedKeyUsageOID

    from backend.app.mobile.gateway import authority

    cert_path, _ = certificate("192.168.1.20", tmp_path)
    ca, _ = authority(tmp_path)
    leaf = x509.load_pem_x509_certificate(open(cert_path, "rb").read())
    leaf.verify_directly_issued_by(ca)
    assert (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days <= 398
    assert ExtendedKeyUsageOID.SERVER_AUTH in leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    limits = ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees
    networks = [str(item.value) for item in limits if isinstance(item, x509.IPAddress)]
    assert "192.168.0.0/16" in networks and "0.0.0.0/0" not in networks
    certificate("192.168.1.30", tmp_path)   # nouvelle adresse : même autorité, le téléphone n'a rien à réinstaller
    assert authority(tmp_path)[0].fingerprint(leaf.signature_hash_algorithm) == ca.fingerprint(leaf.signature_hash_algorithm)


def test_only_the_public_authority_certificate_is_downloadable(tmp_path):
    public = TestClient(public_app(pairing.Store(), ORIGIN, b"certificat-public"))
    assert public.get("/ca.cer").content == b"certificat-public"
    for path in ("/ca-key.pem", "/key.pem", "/certs/ca-key.pem"):
        assert public.get(path).status_code == 404


def test_full_resolution_photo_only_from_the_paired_device_and_only_an_image(setup):
    store, _, public, internal = setup
    body, token = create(internal)
    jpeg = b"\xff\xd8\xff" + b"0" * 100
    headers = {"origin": ORIGIN, "x-pairing-token": token, "x-device": "tel-1"}
    assert public.post("/photo", content=jpeg, headers=headers).status_code == 403   # pas encore appairé
    store.join(token, "tel-1", "a")
    assert public.post("/photo", content=jpeg, headers={**headers, "x-device": "tel-2"}).status_code == 403
    assert public.post("/photo", content=jpeg, headers={**headers, "origin": "https://evil.example"}).status_code == 403
    assert public.post("/photo", content=b"<html>", headers=headers).status_code == 422
    assert public.post("/photo", content=b"\xff\xd8\xff" + b"0" * pairing.MAX_PHOTO, headers=headers).status_code == 413
    assert public.post("/photo", content=jpeg, headers=headers).status_code == 200
    state = internal.post(f"/sessions/{body['id']}/state", json={"owner": "operateur"}).json()
    assert state["photo_id"] == 1
    read = internal.post(f"/sessions/{body['id']}/photo", json={"owner": "operateur"})
    assert read.content == jpeg and read.headers["content-type"] == "image/jpeg"   # octets d'origine
    assert internal.post(f"/sessions/{body['id']}/photo", json={"owner": "intrus"}).status_code == 404
