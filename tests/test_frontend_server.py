"""D1 : serveur local de l'interface (statique + relais même origine). Aucune base, aucune API réelle : API simulée."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import re
import threading

import pytest


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
spec = importlib.util.spec_from_file_location("serveur_local", FRONTEND / "serveur_local.py")
serveur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serveur)


class FakeApi(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        FakeApi.calls.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": body})
        data = json.dumps({"ok": True, "path": self.path}).encode()
        self.send_response(201 if self.command == "POST" else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Set-Cookie", "ne=pas-relayer")
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PATCH = answer


@pytest.fixture
def servers():
    FakeApi.calls = []
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
    proxy = serveur.make_server(0, f"http://127.0.0.1:{upstream.server_address[1]}")
    for server in (upstream, proxy):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield proxy.server_address[1], upstream
    for server in (proxy, upstream):
        server.shutdown()
        server.server_close()


def call(port, method, path, host=None, headers=None, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    connection.putheader("Host", host or f"127.0.0.1:{port}")
    for name, value in (headers or {}).items():
        connection.putheader(name, value)
    if body is not None:
        connection.putheader("Content-Length", str(len(body)))
    connection.endheaders(body)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def test_static_index_with_strict_security_headers(servers):
    port, _ = servers
    response, data = call(port, "GET", "/")
    assert response.status == 200 and b"VeriFlow X" in data
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    csp = response.getheader("Content-Security-Policy")
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
    assert response.getheader("X-Content-Type-Options") == "nosniff"
    response, _ = call(port, "GET", "/js/app.js")
    assert response.status == 200 and response.getheader("Content-Type").startswith("text/javascript")


def test_batch_and_stream_proxy_allowlist_and_query(servers):
    port, _ = servers
    batch = "/api/v1/batches/12345678-1234-1234-1234-123456789abc"
    for path in (batch, batch + "/items?offset=10&limit=10", "/api/v1/stream/recent?limit=5"):
        response, _ = call(port, "GET", path)
        assert response.status == 200 and FakeApi.calls[-1]["path"] == path
    response, _ = call(port, "POST", "/api/v1/batches",
                       headers={"Idempotency-Key": "test", "Content-Type": "multipart/form-data; boundary=x"},
                       body=b"--x--")
    assert response.status == 201
    assert FakeApi.calls[-1]["headers"]["idempotency-key"] == "test"
    assert len(FakeApi.calls) == 4
    for method, path in (("PATCH", "/api/v1/batches"), ("GET", batch + "/jobs"),  # GET /batches : liste des lots, exposée en P7
                         ("POST", "/api/v1/stream/recent"), ("GET", "/api/v1/batches/invalid/items"),
                         ("POST", batch + "/approve")):
        assert call(port, method, path)[0].status == 404
    assert call(port, "POST", "/api/v1/batches", headers={"Origin": "http://elsewhere"},
                body=b"")[0].status == 403
    assert len(FakeApi.calls) == 4


@pytest.mark.parametrize("path", ["/../serveur_local.py", "/%2e%2e/serveur_local.py", "/js/../../serveur_local.py",
                                  "/inexistant.js"])
def test_static_files_never_escape_public_folder(servers, path):
    port, _ = servers
    response, data = call(port, "GET", path)
    assert response.status == 404 and b"import" not in data


@pytest.mark.parametrize("host", ["evil.example:80", "192.168.1.10:{port}", "127.0.0.1:1"])
def test_foreign_host_header_refused(servers, host):
    port, upstream = servers
    response, _ = call(port, "GET", "/api/v1/documents/", host=host.format(port=port))
    assert response.status == 421 and FakeApi.calls == []


@pytest.mark.parametrize("headers", [{"Origin": "http://evil.example"}, {"Origin": "http://127.0.0.1:1"},
                                     {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                                     {"X-Forwarded-For": "10.0.0.1"}])
def test_cross_origin_requests_are_refused_before_relay(servers, headers):
    port, _ = servers
    response, _ = call(port, "POST", "/api/v1/matching/preview", headers=headers, body=b"{}")
    assert response.status in (400, 403) and FakeApi.calls == []


@pytest.mark.parametrize("method, path", [
    # P5 : approve/reject sont désormais relayées (session + CSRF + rôle validateur imposés par l'API) ; voir test_frontend_server_p5.py
    ("GET", "/api/v1/documents/1/ocr"), ("POST", "/api/v1/documents/"), ("GET", "/api/v1/documents/1/../2"),
    ("GET", "/api/v1/documents/abc/fields"), ("GET", "/api/v1/documents/0/fields"), ("GET", "/openapi.json/../api/v1/x"),
])
def test_only_allowlisted_routes_are_relayed(servers, method, path):
    port, _ = servers
    response, _ = call(port, method, path, body=b"{}" if method == "POST" else None)
    assert response.status == 404 and FakeApi.calls == []


@pytest.mark.parametrize("method", ["PUT", "DELETE", "OPTIONS"])
def test_write_methods_other_than_post_and_patch_refused(servers, method):
    port, _ = servers
    response, _ = call(port, method, "/api/v1/invoices/1/correct", body=b"{}")
    assert response.status == 405 and FakeApi.calls == []


def test_patch_only_relays_invoice_correction(servers):
    port, _ = servers
    body = json.dumps({"field_name": "invoice_number", "new_value": "F1", "reason": "relu"}).encode()
    headers = {"Content-Type": "application/json"}
    response, _ = call(port, "PATCH", "/api/v1/invoices/7/correct", headers=headers, body=body)
    assert response.status == 200
    assert FakeApi.calls[-1]["method"] == "PATCH" and FakeApi.calls[-1]["path"] == "/api/v1/invoices/7/correct"
    assert FakeApi.calls[-1]["body"] == body
    sent = len(FakeApi.calls)
    for path in ("/api/v1/invoices/7", "/api/v1/invoices/0/correct", "/api/v1/invoices/7/approve",
                 "/api/v1/documents/1/analyze-and-save", "/api/v1/invoices/7/correct/x"):
        assert call(port, "PATCH", path, headers=headers, body=body)[0].status == 404
    big = b"x" * (16 * 1024 + 1)
    assert call(port, "PATCH", "/api/v1/invoices/7/correct", headers=headers, body=big)[0].status == 413
    assert call(port, "PATCH", "/api/v1/invoices/7/correct", headers={"Origin": "http://evil.example"},
                body=body)[0].status == 403
    assert len(FakeApi.calls) == sent


def test_same_origin_post_is_relayed_without_origin_or_forwarding_headers(servers):
    port, upstream = servers
    body = json.dumps({"invoice_document_id": 1, "purchase_order_document_id": 2,
                       "delivery_note_document_ids": [3]}).encode()
    response, data = call(port, "POST", "/api/v1/matching/preview", body=body, headers={
        "Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json",
        "Cookie": "secret=1"})
    assert response.status == 201 and json.loads(data)["path"] == "/api/v1/matching/preview"
    assert response.getheader("Set-Cookie") is None and response.getheader("Cache-Control") == "no-store"
    sent = FakeApi.calls[0]
    names = {k.lower() for k in sent["headers"]}
    assert sent["body"] == body and sent["headers"]["Host"] == f"127.0.0.1:{upstream.server_address[1]}"
    assert not names & {"origin", "cookie", "x-forwarded-for", "x-forwarded-host", "forwarded", "sec-fetch-site"}


def test_get_routes_and_query_string_relayed(servers):
    port, _ = servers
    for path in ("/api/v1/documents/", "/api/v1/documents/12/line-items/saved", "/api/v1/documents/12/download",
                 "/api/v1/health"):
        response, _ = call(port, "GET", path)
        assert response.status == 200
    assert [c["path"] for c in FakeApi.calls] == ["/api/v1/documents/", "/api/v1/documents/12/line-items/saved",
                                                  "/api/v1/documents/12/download", "/api/v1/health"]


def test_oversized_body_refused_without_relay(servers):
    port, _ = servers
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest("POST", "/api/v1/documents/upload", skip_host=True)
    connection.putheader("Host", f"127.0.0.1:{port}")
    connection.putheader("Content-Length", str(serveur.MAX_BODY + 1))
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 413 and FakeApi.calls == []
    connection.close()


def test_unreachable_api_gives_502():
    proxy = serveur.make_server(0, "http://127.0.0.1:9")
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        response, data = call(proxy.server_address[1], "GET", "/api/v1/health")
        assert response.status == 502 and "injoignable".encode() in data
    finally:
        proxy.shutdown()
        proxy.server_close()


@pytest.mark.parametrize("api", ["http://192.168.1.5:8000", "https://127.0.0.1:8000", "http://exemple.fr:8000",
                                 "http://127.0.0.1"])
def test_api_target_must_be_local_http_with_port(api):
    with pytest.raises(SystemExit):
        serveur.make_server(0, api)


def test_listens_on_loopback_only(servers):
    port, _ = servers
    proxy = serveur.make_server(0, "http://127.0.0.1:8000")
    try:
        assert proxy.server_address[0] == "127.0.0.1"
    finally:
        proxy.server_close()


# --- Règles statiques sur le code de l'interface ---------------------------------------------------------------

SCRIPTS = sorted((FRONTEND / "public" / "js").rglob("*.js"))


def test_interface_files_exist():
    assert {p.name for p in SCRIPTS} >= {"app.js", "api.js", "ui.js", "status.js", "dashboard.js", "import.js",
                                         "document.js", "matching.js"}


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_no_html_injection_or_dynamic_code(script):
    source = script.read_text(encoding="utf-8")
    for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert forbidden not in source, forbidden


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_no_decision_route_and_no_direct_database_access(script):
    source = script.read_text(encoding="utf-8")
    assert not re.search(r"/(approve|reject)\b", source)
    # La correction humaine (sans décision) n'est appelée que depuis api.js, sur la seule route PATCH .../correct.
    assert script.name == "api.js" or not re.search(r"/correct\b", source)
    assert not re.search(r"postgres(ql)?://|PGPASSWORD|45434|5432", source, re.IGNORECASE)
    assert "localStorage.setItem" not in source or script.name == "ui.js"


def test_matched_is_never_labelled_as_approved():
    status = (FRONTEND / "public" / "js" / "status.js").read_text(encoding="utf-8")
    matched = re.search(r'matched: \["(\w+)", "([^"]+)"', status)
    consistent = re.search(r'consistent: \["(\w+)", "([^"]+)"', status)
    assert matched and "approuv" not in matched.group(2).lower()
    assert consistent and "approuv" not in consistent.group(2).lower()
    # La seule mention d'approbation positive est la décision humaine explicite.
    assert re.findall(r'"Approuvée[^"]*"', status) == ['"Approuvée par une décision humaine"']


def test_html_has_no_inline_script_or_style():
    html = (FRONTEND / "public" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html) and "style=" not in html and "<style" not in html


def test_non_loopback_bind_is_refused_outside_container(monkeypatch):
    monkeypatch.delenv("VERIFLOW_CONTAINER", raising=False)
    with pytest.raises(SystemExit):
        serveur.make_server(0, "http://127.0.0.1:8000", bind="0.0.0.0")
    monkeypatch.setenv("VERIFLOW_CONTAINER", "1")
    server = serveur.make_server(0, "http://127.0.0.1:8000", bind="0.0.0.0")
    server.server_close()
