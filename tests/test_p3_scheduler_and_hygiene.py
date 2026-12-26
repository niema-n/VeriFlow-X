"""P3.11-P3.12 : synchronisation périodique (désactivée par défaut), permissions minimales, absence de secrets dans les journaux.
Fournisseurs et jetons SIMULÉS : aucun de ces tests ne prouve une synchronisation réelle."""
import asyncio
from datetime import datetime, timedelta, timezone
import logging

import httpx
from sqlalchemy import select

from backend.app.api.routes import connectors
from backend.app.core.config import settings
from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun
from backend.app.services import connector_control_service as control
from backend.app.services import oauth_service as oauth
from test_connector_control import CLIENT_SECRET, GOOGLE, SECRET_ACCESS, SECRET_REFRESH, api, connect_flow, secrets_dir, store  # noqa: F401


def tick(api_fixture, isolated_app, *, minutes_ahead=0, **kw):
    client, upstream, server, store_ = api_fixture
    return asyncio.run(control.run_due(
        isolated_app["sessions"], store_, isolated_app["storage"],
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(upstream)),
        oauth_client_factory=lambda: httpx.Client(transport=httpx.MockTransport(server)),
        now=datetime.now(timezone.utc) + timedelta(minutes=minutes_ahead), pause=lambda _: asyncio.sleep(0), **kw))


def schedule(client, cid, minutes):
    return client.put(f"/api/v1/connectors/{cid}/schedule", json={"interval_minutes": minutes})


def test_periodic_sync_is_disabled_by_default_at_both_levels(api, isolated_app):
    client, *_ = api
    cid = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
    detail = client.get(f"/api/v1/connectors/{cid}").json()
    assert settings.CONNECTOR_SCHEDULER_ENABLED is False
    assert detail["sync_interval_minutes"] is None and detail["periodic_sync_active"] is False
    with isolated_app["sessions"]() as db:
        assert control.due_connectors(db, datetime.now(timezone.utc) + timedelta(days=30)) == []  # sans intervalle : jamais échu


def test_schedule_validation_and_double_lock(api, monkeypatch):
    client, *_ = api
    cid = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
    for bad in (5, 1441, 0, -3, True):
        assert schedule(client, cid, bad).status_code == 422, bad
    ok = schedule(client, cid, 60)
    assert ok.status_code == 200 and ok.json()["sync_interval_minutes"] == 60
    assert ok.json()["periodic_sync_active"] is False  # intervalle posé, mais planificateur global éteint
    monkeypatch.setattr(settings, "CONNECTOR_SCHEDULER_ENABLED", True)
    assert client.get(f"/api/v1/connectors/{cid}").json()["periodic_sync_active"] is True
    assert schedule(client, cid, None).json()["sync_interval_minutes"] is None  # désactivation


def test_scheduled_runs_follow_the_interval_use_the_baseline_and_are_traced(api, isolated_app):
    client, upstream, *_ = api
    cid = connect_flow(client)
    assert schedule(client, cid, 15).status_code == 200
    first = tick(api, isolated_app)
    assert [r["connector_id"] for r in first["ran"]] == [cid]
    runs = client.get(f"/api/v1/connectors/{cid}/runs").json()
    assert runs[0]["trigger"] == "scheduled" and runs[0]["status"] == "succeeded" and runs[0]["created"] == 0  # ligne de base, aucun import historique
    assert tick(api, isolated_app, minutes_ahead=5)["ran"] == []  # pas encore échu
    later = tick(api, isolated_app, minutes_ahead=16)
    assert len(later["ran"]) == 1
    runs = client.get(f"/api/v1/connectors/{cid}/runs").json()
    assert len(runs) == 2 and runs[0]["created"] >= 1
    created = runs[0]["created"]
    tick(api, isolated_app, minutes_ahead=40)
    assert client.get(f"/api/v1/connectors/{cid}/stats").json()["documents_created"] == created  # aucun import multiple


def test_scheduler_skips_unconnected_and_already_running_connectors(api, isolated_app):
    client, *_ = api
    idle = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
    schedule(client, idle, 15)
    outcome = tick(api, isolated_app)
    assert outcome["ran"] == [] and outcome["skipped"][0]["connector_id"] == idle
    assert client.get(f"/api/v1/connectors/{idle}/runs").json() == []  # rien n'est forcé ni enregistré
    busy = connect_flow(client)
    schedule(client, busy, 15)
    with isolated_app["sessions"].begin() as db:
        db.add(ConnectorSyncRun(connector_id=busy, status="running", started_at=datetime.now(timezone.utc), trigger="manual"))
    outcome = tick(api, isolated_app, minutes_ahead=16)
    assert busy not in [r["connector_id"] for r in outcome["ran"]]
    assert any(s["connector_id"] == busy and "en cours" in s["reason"] for s in outcome["skipped"])


def test_failed_scheduled_run_is_recorded_and_retried_only_at_the_next_interval(api, isolated_app):
    client, upstream, *_ = api
    cid = connect_flow(client)
    schedule(client, cid, 15)
    upstream.override = lambda request: httpx.Response(503)
    tick(api, isolated_app)
    run = client.get(f"/api/v1/connectors/{cid}/runs").json()[0]
    assert run["status"] == "failed" and run["error_code"] == "provider_unavailable" and run["trigger"] == "scheduled"
    assert tick(api, isolated_app, minutes_ahead=3)["ran"] == []  # pas de martèlement d'un fournisseur en erreur
    upstream.override = None
    assert len(tick(api, isolated_app, minutes_ahead=16)["ran"]) == 1
    assert client.get(f"/api/v1/connectors/{cid}/runs").json()[0]["status"] == "succeeded"


def test_scheduler_loop_survives_a_failing_tick_and_logs_no_detail(monkeypatch, caplog, isolated_app):
    async def boom(*a, **k):
        raise RuntimeError(f"secret detail {SECRET_ACCESS}")
    monkeypatch.setattr(control, "run_due", boom)
    monkeypatch.setattr(connectors, "get_secret_store", lambda: object())
    monkeypatch.setattr(connectors.documents, "UPLOAD_DIR", isolated_app["storage"])
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
    with caplog.at_level(logging.DEBUG):
        asyncio.run(connectors.scheduler_loop(sleep=sleep, iterations=2))
    assert len(slept) == 2 and "connector_scheduler_tick_failed type=RuntimeError" in caplog.text
    assert SECRET_ACCESS not in caplog.text


def test_scopes_are_read_only_and_minimal():
    scopes = {name: spec["scopes"] for name, spec in oauth.PROVIDERS.items()}
    assert scopes["google_drive"] == ["https://www.googleapis.com/auth/drive.readonly"]
    assert set(scopes["graph_drive"]) == {"offline_access", "Files.Read"}
    assert set(scopes["graph_mail"]) == {"offline_access", "Mail.Read"}
    for granted in scopes.values():
        assert not any(w in s for s in granted for w in ("ReadWrite", "Send", "Delete", "full", "Files.ReadWrite"))


def test_no_token_or_client_secret_reaches_the_logs_whatever_happens(api, isolated_app, caplog):
    client, upstream, server, store_ = api
    with caplog.at_level(logging.DEBUG):
        cid = connect_flow(client)
        client.post(f"/api/v1/connectors/{cid}/sync")
        upstream.override = lambda request: httpx.Response(429, headers={"Retry-After": "9"})
        client.post(f"/api/v1/connectors/{cid}/sync")
        upstream.override = lambda request: httpx.Response(401)
        client.post(f"/api/v1/connectors/{cid}/sync")
        token = store_.read(cid)
        store_.write(cid, {**token, "expires_at": 1})
        server.fail_refresh = True
        client.post(f"/api/v1/connectors/{cid}/sync")
        client.post(f"/api/v1/connectors/{cid}/disconnect")
    for secret in (SECRET_ACCESS, SECRET_REFRESH, CLIENT_SECRET, "NEW-ACCESS"):
        assert secret not in caplog.text, secret
