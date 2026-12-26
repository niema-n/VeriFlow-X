"""P5 : le relais transmet la session et le jeton CSRF, renvoie les cookies, et n'ouvre que les routes d'authentification/administration prévues.
API simulée : aucun appel réel ; les protections d'origine et la liste fermée restent strictes."""
import http.client
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
spec = importlib.util.spec_from_file_location("serveur_local_p5", FRONTEND / "serveur_local.py")
serveur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serveur)


class FakeApi(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        FakeApi.calls.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": self.rfile.read(length) if length else b""})
        data = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", "vfx_session=abc; HttpOnly; Path=/; SameSite=lax")
        self.send_header("Set-Cookie", "vfx_csrf=def; Path=/; SameSite=lax")
        self.send_header("X-Request-ID", "req-12345678")
        self.send_header("Retry-After", "7")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = answer


@pytest.fixture
def stack(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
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


def call(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    c.putheader("Host", f"127.0.0.1:{port}")
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    if body is not None:
        c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    data = r.read()
    cookies = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    return r, data, cookies


JSON = {"Content-Type": "application/json"}


def test_cookies_and_csrf_header_travel_both_ways(stack):
    r, _, cookies = call(stack, "POST", "/api/v1/auth/login", headers=JSON, body=b'{"username":"a","password":"b"}')
    assert r.status == 200 and len(cookies) == 2 and cookies[0].startswith("vfx_session=") and "HttpOnly" in cookies[0]
    assert r.getheader("X-Request-ID") == "req-12345678" and r.getheader("Retry-After") == "7"
    call(stack, "PATCH", "/api/v1/users/3", headers={**JSON, "Cookie": "vfx_session=abc; vfx_csrf=def", "X-CSRF-Token": "def"}, body=b'{"role":"auditor"}')
    sent = {k.lower(): v for k, v in FakeApi.calls[-1]["headers"].items()}
    assert sent["cookie"] == "vfx_session=abc; vfx_csrf=def" and sent["x-csrf-token"] == "def"
    assert "origin" not in sent and "x-forwarded-for" not in sent
    call(stack, "GET", "/api/v1/auth/me", headers={"Cookie": "autre=1; vfx_session=abc; analytics=zz"})
    assert {k.lower(): v for k, v in FakeApi.calls[-1]["headers"].items()}["cookie"] == "vfx_session=abc"  # les cookies étrangers ne passent pas
    r, _, cookies = call(stack, "GET", "/api/v1/system/status")
    assert cookies == []  # Set-Cookie n'est relayé que pour /auth/*


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/v1/auth/me"), ("POST", "/api/v1/auth/logout"), ("POST", "/api/v1/auth/password"), ("GET", "/api/v1/users"), ("POST", "/api/v1/users"),
    ("PATCH", "/api/v1/users/4"), ("POST", "/api/v1/users/4/reset-password"), ("POST", "/api/v1/users/4/revoke-sessions"),
    ("GET", "/api/v1/audit/events?limit=20"), ("GET", "/api/v1/audit/verify"), ("GET", "/api/v1/system/status"), ("GET", "/api/v1/system/metrics"),
    ("GET", "/api/v1/health/ready"), ("POST", "/api/v1/invoices/12/approve"), ("POST", "/api/v1/invoices/12/reject"),
])
def test_p5_routes_are_relayed(stack, method, path):
    before = len(FakeApi.calls)
    r, _, _ = call(stack, method, path, headers=JSON, body=b"{}" if method in ("POST", "PATCH") else None)
    assert r.status == 200 and len(FakeApi.calls) == before + 1


@pytest.mark.parametrize("method, path", [
    ("DELETE", "/api/v1/users/4"), ("PUT", "/api/v1/users/4"), ("GET", "/api/v1/users/4"), ("PATCH", "/api/v1/users"), ("POST", "/api/v1/users/x/reset-password"),
    ("POST", "/api/v1/auth/login/x"), ("GET", "/api/v1/auth/login"), ("DELETE", "/api/v1/audit/events"), ("POST", "/api/v1/audit/events"),
    ("GET", "/api/v1/invoices/12/approve"), ("PATCH", "/api/v1/invoices/12/approve"), ("POST", "/api/v1/invoices/0/approve"),
    ("GET", "/openapi.json"),
])
def test_everything_else_stays_closed(stack, method, path):
    before = len(FakeApi.calls)
    r, _, _ = call(stack, method, path, headers=JSON, body=b"{}" if method in ("POST", "PATCH", "PUT") else None)
    assert r.status in (404, 405) and len(FakeApi.calls) == before


def test_auth_bodies_are_capped_at_16_kib_and_origin_checks_still_apply(stack):
    big = b'{"x":"' + b"a" * (16 * 1024) + b'"}'
    for path in ("/api/v1/auth/login", "/api/v1/users", "/api/v1/invoices/3/approve"):
        assert call(stack, "POST", path, headers=JSON, body=big)[0].status == 413
    for headers in ({"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"X-Forwarded-For": "1.2.3.4"}):
        r, _, _ = call(stack, "POST", "/api/v1/auth/login", headers={**JSON, **headers}, body=b"{}")
        assert r.status in (400, 403) and FakeApi.calls == []


def test_d1_fallback_sends_the_csrf_token_and_explains_missing_sessions():
    source = (FRONTEND / "public" / "js" / "api.js").read_text(encoding="utf-8")
    assert "X-CSRF-Token" in source and "vfx_csrf" in source and "401" in source
    assert "vfx_session" not in source  # le jeton de session HttpOnly n'est jamais manipulé par le JavaScript
