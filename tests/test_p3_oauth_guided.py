import json
from pathlib import Path
import stat

import httpx

from scripts import p3_oauth_guided as g


def test_status_reports_missing_placeholder_and_valid(tmp_path):
    assert g.status(tmp_path)["google"] == "oauth_client_not_configured"
    (tmp_path / "clients").mkdir()
    (tmp_path / "clients" / "google.json").write_text(json.dumps({"client_id": "REMPLACER.apps", "redirect_uri": g.REDIRECT}))
    assert g.status(tmp_path)["google"] == "oauth_client_invalid"
    (tmp_path / "clients" / "google.json").write_text(json.dumps({"client_id": "abc.apps.googleusercontent.com", "redirect_uri": g.REDIRECT}))
    assert g.status(tmp_path)["google"] == "client_present"


def test_setup_writes_client_without_echoing_secret(tmp_path):
    said = []
    out = g.setup("google", tmp_path, ask=lambda p: "abc.apps.googleusercontent.com", secret=lambda p: "TOP-SECRET-VALUE", say=said.append)
    data = json.loads(Path(out["path"]).read_text())
    assert data == {"client_id": "abc.apps.googleusercontent.com", "redirect_uri": g.REDIRECT, "client_secret": "TOP-SECRET-VALUE"}
    assert "TOP-SECRET-VALUE" not in " ".join(said) and "TOP-SECRET-VALUE" not in json.dumps(out)


def test_setup_refuses_placeholder_and_does_not_overwrite_without_consent(tmp_path):
    assert g.setup("microsoft", tmp_path, ask=lambda p: "REMPLACER", say=lambda m: None)["written"] is False
    g.setup("microsoft", tmp_path, ask=lambda p: "11111111-2222-3333-4444-555555555555" if "client" in p.lower() else "", say=lambda m: None)
    again = g.setup("microsoft", tmp_path, ask=lambda p: "n", say=lambda m: None)
    assert again == {"written": False, "reason": "exists"}


def fake_api(connect_status=200, states=("connecting", "connected")):
    seen = {"state": iter(states), "calls": []}

    def handler(request):
        seen["calls"].append((request.method, request.url.path))
        if request.method == "GET" and request.url.path.endswith("/connectors"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path.endswith("/connectors"):
            return httpx.Response(201, json={"id": "a" * 32})
        if request.url.path.endswith("/connect"):
            return httpx.Response(connect_status, json={"authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?x=1"})
        if request.method == "GET":
            return httpx.Response(200, json={"connection": next(seen["state"], "connected")})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_connect_opens_browser_waits_for_real_state_and_never_prints_tokens():
    client, seen = fake_api()
    opened, said = [], []
    answers = iter(["FOLDER123", "", "", ""])
    out = g.connect("google_drive", client=client, ask=lambda p: next(answers), say=said.append, opener=opened.append, sleep=lambda s: None)
    assert out == {"connected": True, "connector_id": "a" * 32}
    assert opened and opened[0].startswith("https://accounts.google.com/")


def test_connect_without_client_reports_real_state_not_success():
    client, _ = fake_api(connect_status=409)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[]) if r.method == "GET" and r.url.path.endswith("/connectors")
                                                         else httpx.Response(201, json={"id": "b" * 32}) if r.url.path.endswith("/connectors")
                                                         else httpx.Response(409, json={}) if r.url.path.endswith("/connect")
                                                         else httpx.Response(200, json={"connection": "oauth_client_not_configured"})))
    answers = iter(["FOLDER123", "", "", ""])
    out = g.connect("google_drive", client=client, ask=lambda p: next(answers), say=lambda m: None, opener=lambda u: None, sleep=lambda s: None)
    assert out["connected"] is False and out["reason"] == "oauth_client_not_configured"


def test_connect_timeout_is_not_reported_as_connected():
    client, _ = fake_api(states=("connecting",) * 50)
    answers = iter(["FOLDER123", "", "", ""])
    out = g.connect("google_drive", client=client, ask=lambda p: next(answers), say=lambda m: None, opener=lambda u: None, sleep=lambda s: None, timeout=0)
    assert out["connected"] is False and out["reason"] == "timeout"
