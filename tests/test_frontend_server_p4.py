"""P4.12 : relais même origine étendu (connecteurs, exports, captures, planification) et service de l'application React.
API simulée : ces tests ne parlent à aucune API réelle ; les protections d'origine et la liste fermée de routes restent strictes."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import threading

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
spec = importlib.util.spec_from_file_location("serveur_local_p4", FRONTEND / "serveur_local.py")
serveur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serveur)
CID = "a" * 32


class FakeApi(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        FakeApi.calls.append({"method": self.command, "path": self.path, "body": self.rfile.read(length) if length else b""})
        data = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Capture-Info", '{"width":1}')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = answer


@pytest.fixture
def stack(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>VeriFlow X React</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("export {}", encoding="utf-8")
    monkeypatch.setattr(serveur, "SPA_ROOT", dist.resolve())
    FakeApi.calls = []
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
    proxy = serveur.make_server(0, f"http://127.0.0.1:{upstream.server_address[1]}", ui="spa")
    for server in (upstream, proxy):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield proxy.server_address[1]
    for server in (proxy, upstream):
        server.shutdown()
        server.server_close()


def call(port, method, path, headers=None, body=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    c.putheader("Host", host or f"127.0.0.1:{port}")
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    if body is not None:
        c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r, data


def test_react_app_is_served_with_spa_fallback_and_the_same_strict_headers(stack):
    r, data = call(stack, "GET", "/")
    assert r.status == 200 and b"React" in data
    r, data = call(stack, "GET", "/documents/12")  # route React : repli sur l'application
    assert r.status == 200 and b"React" in data
    assert call(stack, "GET", "/assets/missing.js")[0].status == 404  # un fichier absent n'est pas masqué par le repli
    assert call(stack, "GET", "/%2e%2e/serveur_local.py")[0].status == 404
    csp = r.getheader("Content-Security-Policy")
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "unsafe-eval" not in csp and "media-src 'self' blob:" in csp
    assert "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp
    assert r.getheader("Permissions-Policy").startswith("camera=(self)") and "microphone=()" in r.getheader("Permissions-Policy")


def test_connector_export_and_capture_routes_are_relayed(stack):
    for method, path in (("GET", "/api/v1/connectors"), ("GET", f"/api/v1/connectors/{CID}"), ("GET", f"/api/v1/connectors/{CID}/runs?limit=5&offset=0"),
                         ("GET", f"/api/v1/connectors/{CID}/stats"), ("GET", f"/api/v1/connectors/{CID}/browse?parent_id=root"),
                         ("GET", "/api/v1/stream/watcher"), ("GET", "/api/v1/exports/invoices.json?limit=10"), ("GET", "/api/v1/exports/invoices.csv"),
                         ("GET", "/api/v1/documents/3/extract"),
                         ("POST", "/api/v1/connectors"), ("POST", f"/api/v1/connectors/{CID}/connect"), ("POST", f"/api/v1/connectors/{CID}/disconnect"),
                         ("POST", f"/api/v1/connectors/{CID}/sync"), ("POST", f"/api/v1/connectors/{CID}/import"),
                         ("POST", "/api/v1/stream/watcher/start"), ("POST", "/api/v1/stream/watcher/stop"),
                         ("POST", "/api/v1/batches/inspect"), ("POST", "/api/v1/batches/11111111-1111-1111-1111-111111111111/retry"),
                         ("PUT", f"/api/v1/connectors/{CID}/schedule"), ("PUT", f"/api/v1/connectors/{CID}/scope"),
                         ("POST", "/api/v1/captures/analyze"), ("POST", "/api/v1/captures/rectify"), ("POST", "/api/v1/captures/video")):
        r, _ = call(stack, method, path, headers={"Content-Type": "application/json"} if method != "GET" else None, body=b"{}" if method != "GET" else None)
        assert r.status == 200, (method, path)
        assert FakeApi.calls[-1]["path"] == path
    r, _ = call(stack, "POST", "/api/v1/captures/rectify", body=b"x")
    assert r.getheader("X-Capture-Info") == '{"width":1}'  # métadonnées de redressement relayées


def test_oauth_callback_and_unknown_routes_are_never_relayed(stack):
    before = len(FakeApi.calls)
    for method, path in (("GET", "/api/v1/connectors/oauth/callback?code=x&state=y"), ("DELETE", f"/api/v1/connectors/{CID}"),
                         ("GET", "/api/v1/connectors/not-hex"), ("POST", f"/api/v1/connectors/{CID}/schedule"), ("GET", f"/api/v1/connectors/{CID}/secret"),
                         ("POST", "/api/v1/exports/invoices.json"), ("GET", "/api/v1/captures/analyze"), ("POST", "/api/v1/documents/1/ocr"), ("GET", "/api/v1/documents/1/ocr")):
        r, _ = call(stack, method, path, headers={"Content-Type": "application/json"}, body=b"{}" if method in ("POST", "PUT", "PATCH") else None)
        assert r.status in (404, 405), (method, path, r.status)
    assert len(FakeApi.calls) == before  # rien n'a atteint l'API
    assert call(stack, "PUT", "/api/v1/invoices/1/correct", body=b"{}")[0].status == 405


@pytest.mark.parametrize("method,path", [("PUT", f"/api/v1/connectors/{CID}/schedule"), ("POST", f"/api/v1/connectors/{CID}/sync"), ("POST", "/api/v1/captures/video"),
                                         ("GET", "/api/v1/exports/invoices.csv")])
def test_origin_and_host_protections_apply_to_the_new_routes(stack, method, path):
    before = len(FakeApi.calls)
    assert call(stack, method, path, headers={"Origin": "http://evil.example"}, body=b"{}" if method != "GET" else None)[0].status == 403
    assert call(stack, method, path, headers={"Sec-Fetch-Site": "cross-site"}, body=b"{}" if method != "GET" else None)[0].status == 403
    assert call(stack, method, path, host="evil.example", body=b"{}" if method != "GET" else None)[0].status == 421
    assert call(stack, method, path, headers={"X-Forwarded-For": "1.2.3.4"}, body=b"{}" if method != "GET" else None)[0].status == 400
    assert len(FakeApi.calls) == before


def test_json_bodies_are_bounded_and_videos_have_their_own_limit(stack):
    too_big = b"x" * (16 * 1024 + 1)
    assert call(stack, "PUT", f"/api/v1/connectors/{CID}/schedule", headers={"Content-Type": "application/json"}, body=too_big)[0].status == 413
    assert call(stack, "POST", "/api/v1/connectors", headers={"Content-Type": "application/json"}, body=too_big)[0].status == 413
    assert call(stack, "POST", "/api/v1/captures/analyze", body=b"x" * (11 * 1024 * 1024 + 1))[0].status == 413
    assert call(stack, "POST", "/api/v1/captures/video", body=b"x" * (3 * 1024 * 1024))[0].status == 200  # au-dessus de 11 Mo seulement pour la vidéo


def test_d1_remains_available_as_the_fallback_interface():
    proxy = serveur.make_server(0, "http://127.0.0.1:9", ui="d1")
    try:
        assert proxy.spa is False and proxy.static_root == serveur.STATIC_ROOT and (serveur.STATIC_ROOT / "index.html").is_file()
    finally:
        proxy.server_close()


def test_a_refused_post_does_not_poison_the_next_request_on_the_same_connection(stack):
    """Régression : un POST refusé avant lecture du corps laissait ce corps dans le flux keep-alive (réponse 501 à la requête suivante)."""
    c = http.client.HTTPConnection("127.0.0.1", stack, timeout=10)
    for _ in range(3):
        c.request("POST", "/api/v1/documents/1/ocr", body=b'{"decision_reason":"x"}', headers={"Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        assert r.status == 404
        if r.getheader("Connection") == "close":
            c.close()  # le client rouvre : comportement attendu après un refus
    c.request("GET", "/api/v1/connectors")
    assert c.getresponse().status == 200
    c.close()
