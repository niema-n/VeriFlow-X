"""P5 — qualification de sécurité de l'application COMPLÈTE (create_app(local=True)) avec l'authentification activée.

Les routes sont exercées à travers HTTP ; les comptes sont créés en base de test (SQLite mémoire), jamais par des identifiants par défaut."""

import json
import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from backend.app.core.config import ConfigurationError, Settings, check_settings, settings
from backend.app.db.database import get_db
from backend.app.main import app as legacy_app
from backend.app.main import create_app
from backend.app.models.auth import AuditEvent, AuthSession, User
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_validation_event import InvoiceValidationEvent
from backend.app.security import audit, metrics, passwords, rbac, sessions

PASSWORDS = {role: f"Mot-de-passe-{role}-2026!" for role in rbac.ROLES}
HEADERS = {"origin": "http://127.0.0.1"}


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    monkeypatch.setattr(passwords, "SCRYPT_LOG_N", 10)
    sessions.THROTTLE.reset_all()
    metrics.reset()
    yield
    sessions.THROTTLE.reset_all()


@pytest.fixture
def secured(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    application = create_app(local=True)
    application.dependency_overrides[get_db] = legacy_app.dependency_overrides[get_db]
    with isolated_app["sessions"].begin() as db:
        for role in rbac.ROLES:
            db.add(User(username=role, role=role, password_hash=passwords.hash_password(PASSWORDS[role]),
                        is_active=True, must_change_password=False))
    return application, isolated_app["sessions"]


def new_client(application):
    return TestClient(application, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


def login(application, role="admin", password=None):
    client = new_client(application)
    response = client.post("/api/v1/auth/login", json={"username": role, "password": password or PASSWORDS[role]}, headers=HEADERS)
    assert response.status_code == 200, response.text
    client.headers.update({"x-csrf-token": client.cookies.get(sessions.CSRF_COOKIE), "origin": "http://127.0.0.1"})
    return client


def concrete(template):
    return re.sub(r"\{(\w+)\}", lambda m: "a" * 32 if "connector" in m.group(1) else ("2" if m.group(1) == "user_id" else "1"), template)


def test_export_history_is_scoped_to_actor_and_formats_require_permission(secured):
    from backend.app.models import ExportRun
    application, factory = secured
    with factory.begin() as db:
        db.add_all([ExportRun(actor=actor,format='json',filters={},count=1,outcome='generated') for actor in ('validator','auditor')])
    validator = login(application,'validator')
    assert [r['actor'] for r in validator.get('/api/v1/exports/history').json()['items']]==['validator']
    assert login(application,'admin').get('/api/v1/exports/history').json()['total']==2
    operator = login(application,'operator')
    for route in ('history','documents','invoices.json','invoices.csv','invoices.xlsx'):
        assert operator.get('/api/v1/exports/'+route).status_code==403


def api_routes(application):
    for path, methods in application.openapi()["paths"].items():
        if path.startswith("/api/v1"):
            for method in methods:
                yield method.upper(), path[len("/api/v1"):]


# ---------------------------------------------------------------- P5.2 : classification et matrice


def test_every_route_is_classified_and_none_is_left_open(secured):
    application, _ = secured
    routes = list(api_routes(application))
    assert len(routes) >= 40
    unclassified = [(m, p) for m, p in routes if rbac.classify(m, p)[1] is None]
    assert unclassified == [], f"routes sans règle d'accès : {unclassified}"
    public = sorted(f"{m} {p}" for m, p in routes if rbac.classify(m, p)[1] == rbac.PUBLIC)
    assert public == ["GET /health", "GET /health/ready", "POST /auth/login"]


def test_unknown_route_is_closed_by_default(secured):
    application, _ = secured
    from fastapi import APIRouter

    from backend.app.main import SECURED

    extra = APIRouter()
    extra.add_api_route("/forgotten", lambda: {"secret": 1}, methods=["GET"])
    application.include_router(extra, prefix="/api/v1", dependencies=SECURED)
    client = login(application, "admin")
    assert client.get("/api/v1/forgotten").status_code == 403  # même un administrateur : non classée = refusée


def test_anonymous_access_is_refused_everywhere(secured):
    application, _ = secured
    anonymous = new_client(application)
    for method, template in api_routes(application):
        if rbac.classify(method, template)[1] == rbac.PUBLIC:
            continue
        response = anonymous.request(method, "/api/v1" + concrete(template), headers=HEADERS)
        assert response.status_code == 401, (method, template, response.status_code)


@pytest.mark.parametrize("role", rbac.ROLES)
def test_role_matrix_is_enforced_server_side(secured, role):
    application, _ = secured
    client = login(application, role)
    for method, template in api_routes(application):
        rule = rbac.classify(method, template)[1]
        if rule == rbac.PUBLIC or template == "/auth/logout":
            continue
        response = client.request(method, "/api/v1" + concrete(template))
        should_pass = rule in (rbac.SESSION, rbac.SESSION_OPTIONAL) or rbac.allowed(role, rule)
        assert (response.status_code != 403) == should_pass, (role, method, template, rule, response.status_code)
        assert response.status_code != 401, (role, method, template)


def test_privilege_separation_by_design():
    assert "invoices:decide" in rbac.PERMISSIONS["validator"]
    for role in ("admin", "operator", "auditor"):
        assert "invoices:decide" not in rbac.PERMISSIONS[role]
    for role in ("operator", "validator", "auditor"):
        assert not {"users:manage", "connectors:manage"} & rbac.PERMISSIONS[role]
    writes = {p for p in rbac.PERMISSIONS["auditor"] if p.endswith((":write", ":manage", ":correct", ":decide", ":sync"))}
    assert writes == set()  # l'auditeur est en lecture seule


def test_role_cannot_be_escalated_from_the_client(secured):
    application, _ = secured
    operator = login(application, "operator")
    assert operator.patch("/api/v1/users/1", json={"role": "admin"}).status_code == 403
    assert operator.post("/api/v1/users", json={"username": "evil", "role": "admin", "initial_password": "x" * 16}).status_code == 403
    me = operator.get("/api/v1/auth/me").json()
    assert me["role"] == "operator" and "users:manage" not in me["permissions"]
    assert operator.get("/api/v1/users", headers={"x-role": "admin"}).status_code == 403


# ---------------------------------------------------------------- P5.1 : connexion, sessions


def test_login_sets_httponly_cookie_and_never_returns_a_token(secured):
    application, factory = secured
    client = new_client(application)
    response = client.post("/api/v1/auth/login", json={"username": "Operator", "password": PASSWORDS["operator"]}, headers=HEADERS)
    assert response.status_code == 200 and response.json()["role"] == "operator"
    cookies = {c.split("=")[0]: c for c in response.headers.get_list("set-cookie")}
    session_cookie, csrf_cookie = cookies[sessions.COOKIE], cookies[sessions.CSRF_COOKIE]
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie and "HttpOnly" not in csrf_cookie
    token = client.cookies.get(sessions.COOKIE)
    assert token not in response.text and "password_hash" not in response.text and "scrypt" not in response.text
    with factory() as db:  # seul le SHA-256 est stocké
        stored = db.scalar(select(AuthSession.token_hash))
        assert stored == sessions.sha256(token) and token not in stored


def test_generic_failure_message_and_no_user_enumeration(secured):
    application, _ = secured
    client = new_client(application)
    wrong = client.post("/api/v1/auth/login", json={"username": "admin", "password": "mauvais-mot-de-passe"}, headers=HEADERS)
    unknown = client.post("/api/v1/auth/login", json={"username": "inconnu", "password": "mauvais-mot-de-passe"}, headers=HEADERS)
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    assert client.post("/api/v1/auth/login", json={"username": "admin", "password": 1}, headers=HEADERS).status_code == 422


def test_lockout_after_repeated_failures_even_with_the_right_password(secured, monkeypatch):
    application, factory = secured
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    client = new_client(application)
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json={"username": "validator", "password": "faux-mot-de-passe!"}, headers=HEADERS).status_code == 401
    locked = client.post("/api/v1/auth/login", json={"username": "validator", "password": PASSWORDS["validator"]}, headers=HEADERS)
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    for _ in range(3):  # un identifiant inconnu est limité de la même façon (pas d'énumération)
        client.post("/api/v1/auth/login", json={"username": "fantome", "password": "faux-mot-de-passe!"}, headers=HEADERS)
    assert client.post("/api/v1/auth/login", json={"username": "fantome", "password": "faux-mot-de-passe!"}, headers=HEADERS).status_code == 429
    sessions.THROTTLE.reset_all()  # un redémarrage vide la mémoire : la base garde le verrou
    assert client.post("/api/v1/auth/login", json={"username": "validator", "password": PASSWORDS["validator"]}, headers=HEADERS).status_code == 429
    with factory() as db:
        user = db.scalar(select(User).where(User.username == "validator"))
        user.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.post("/api/v1/auth/login", json={"username": "validator", "password": PASSWORDS["validator"]}, headers=HEADERS).status_code == 200


def test_failures_expire_so_spaced_typos_never_lock_an_account(secured, monkeypatch):
    application, factory = secured
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    clock = {"now": 1000.0}
    monkeypatch.setattr(sessions.time, "monotonic", lambda: clock["now"])
    client = new_client(application)
    for _ in range(2):
        assert client.post("/api/v1/auth/login", json={"username": "validator", "password": "faux-mot-de-passe!"}, headers=HEADERS).status_code == 401
    clock["now"] += settings.LOGIN_LOCKOUT_MINUTES * 60 + 1  # la fenêtre est écoulée : le compteur repart de zéro
    for _ in range(2):
        assert client.post("/api/v1/auth/login", json={"username": "validator", "password": "faux-mot-de-passe!"}, headers=HEADERS).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "validator", "password": PASSWORDS["validator"]}, headers=HEADERS).status_code == 200
    with factory() as db:
        assert db.scalar(select(User.failed_attempts).where(User.username == "validator")) == 0


def test_ip_rate_limit(secured, monkeypatch):
    application, _ = secured
    monkeypatch.setattr(settings, "LOGIN_IP_MAX_PER_MINUTE", 4)
    client = new_client(application)
    codes = [client.post("/api/v1/auth/login", json={"username": f"user{i}", "password": "faux-mot-de-passe!"}, headers=HEADERS).status_code for i in range(6)]
    assert codes[:4] == [401] * 4 and codes[4:] == [429, 429]


def test_logout_revokes_the_session_immediately(secured):
    application, _ = secured
    client = login(application, "operator")
    stolen = client.cookies.get(sessions.COOKIE)
    assert client.post("/api/v1/auth/logout").status_code == 200
    replay = new_client(application)
    replay.cookies.set(sessions.COOKIE, stolen)
    assert replay.get("/api/v1/auth/me").status_code == 401


def test_idle_and_absolute_expiry(secured):
    application, factory = secured
    idle, absolute = login(application, "operator"), login(application, "validator")
    with factory() as db:
        rows = {u.username: s for s, u in db.execute(select(AuthSession, User).join(User, User.id == AuthSession.user_id)).all()}
        rows["operator"].last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=settings.SESSION_IDLE_MINUTES + 1)
        rows["validator"].expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert idle.get("/api/v1/auth/me").status_code == 401 and absolute.get("/api/v1/auth/me").status_code == 401
    with factory() as db:
        assert {s.revoked_reason for s in db.scalars(select(AuthSession))} == {"idle_timeout", "expired"}


def test_disabled_user_loses_access_and_admin_can_revoke_sessions(secured):
    application, factory = secured
    admin, operator = login(application, "admin"), login(application, "operator")
    with factory() as db:
        operator_id = db.scalar(select(User.id).where(User.username == "operator"))
    assert admin.post(f"/api/v1/users/{operator_id}/revoke-sessions").json()["sessions_revoked"] == 1
    assert operator.get("/api/v1/auth/me").status_code == 401
    operator = login(application, "operator")
    assert admin.patch(f"/api/v1/users/{operator_id}", json={"is_active": False}).status_code == 200
    assert operator.get("/api/v1/auth/me").status_code == 401
    refused = new_client(application).post("/api/v1/auth/login", json={"username": "operator", "password": PASSWORDS["operator"]}, headers=HEADERS)
    assert refused.status_code == 401


def test_password_change_policy_and_revocation_of_other_sessions(secured):
    application, _ = secured
    first, second = login(application, "operator"), login(application, "operator")
    assert first.post("/api/v1/auth/password", json={"current_password": PASSWORDS["operator"], "new_password": "court"}).status_code == 422
    assert first.post("/api/v1/auth/password", json={"current_password": "faux-faux-faux!", "new_password": "Un-Nouveau-Mot-2027!"}).status_code == 403
    ok = first.post("/api/v1/auth/password", json={"current_password": PASSWORDS["operator"], "new_password": "Un-Nouveau-Mot-2027!"})
    assert ok.status_code == 200 and ok.json()["other_sessions_revoked"] == 1
    assert second.get("/api/v1/auth/me").status_code == 401 and first.get("/api/v1/auth/me").status_code == 200
    old = new_client(application).post("/api/v1/auth/login", json={"username": "operator", "password": PASSWORDS["operator"]}, headers=HEADERS)
    assert old.status_code == 401


def test_new_accounts_must_change_their_password_first(secured):
    application, _ = secured
    admin = login(application, "admin")
    created = admin.post("/api/v1/users", json={"username": "nouvel.operateur", "role": "operator", "initial_password": "Provisoire-Long-2026!"})
    assert created.status_code == 201 and created.json()["must_change_password"] is True
    user = login(application, "nouvel.operateur", "Provisoire-Long-2026!")
    assert user.get("/api/v1/auth/me").json()["must_change_password"] is True
    assert user.get("/api/v1/documents/").status_code == 403  # tout est bloqué jusqu'au changement
    changed = user.post("/api/v1/auth/password", json={"current_password": "Provisoire-Long-2026!", "new_password": "Definitif-Long-2026!!"})
    assert changed.status_code == 200
    assert user.get("/api/v1/documents/").status_code != 403


def test_user_management_rules(secured):
    application, factory = secured
    admin = login(application, "admin")
    good = {"role": "operator", "initial_password": "Provisoire-Long-2026!"}
    assert admin.post("/api/v1/users", json={"username": "x", **good}).status_code == 422
    assert admin.post("/api/v1/users", json={"username": "marie.d", "role": "root", "initial_password": good["initial_password"]}).status_code == 422
    for weak in ("court", "password1234", "marie.d-et-plus-long"):
        assert admin.post("/api/v1/users", json={"username": "marie.d", "role": "operator", "initial_password": weak}).status_code == 422
    ok = admin.post("/api/v1/users", json={"username": "marie.d", **good})
    assert ok.status_code == 201 and "password_hash" not in json.dumps(ok.json()) and "Provisoire" not in json.dumps(ok.json())
    assert admin.post("/api/v1/users", json={"username": "Marie.D", **good}).status_code == 409
    with factory() as db:
        admin_id = db.scalar(select(User.id).where(User.username == "admin"))
    assert admin.patch(f"/api/v1/users/{admin_id}", json={"role": "auditor"}).status_code == 409  # dernier administrateur
    assert admin.patch(f"/api/v1/users/{admin_id}", json={"is_active": False}).status_code == 409
    assert admin.patch("/api/v1/users/99999", json={"role": "auditor"}).status_code == 404
    assert "password_hash" not in json.dumps(admin.get("/api/v1/users").json())


def test_passwords_are_scrypt_hashed_with_unique_salts():
    first, second = passwords.hash_password("Un-Mot-De-Passe-Solide-1"), passwords.hash_password("Un-Mot-De-Passe-Solide-1")
    assert first != second and first.startswith("scrypt$") and "Solide" not in first
    assert passwords.verify_password("Un-Mot-De-Passe-Solide-1", first) and not passwords.verify_password("autre", first)
    assert not passwords.verify_password("x", "format-invalide") and not passwords.verify_password("x", "scrypt$99$8$1$AA==$AA==")
    for weak in ("court", "a" * 12, "password1234", "Alice-Alice-Alice!"):
        with pytest.raises(passwords.PasswordPolicyError):
            passwords.check_policy(weak, "alice")


def test_production_refuses_disabled_authentication():
    with pytest.raises(ConfigurationError):
        check_settings(Settings(DATABASE_URL="sqlite+pysqlite:///:memory:", APP_ENV="production", AUTH_ENABLED=False, _env_file=None))
    check_settings(Settings(DATABASE_URL="sqlite+pysqlite:///:memory:", APP_ENV="local", AUTH_ENABLED=False, _env_file=None))


# ---------------------------------------------------------------- P5.4 : CSRF, origine, documentation


def test_csrf_and_origin_protect_state_changing_requests(secured):
    application, _ = secured
    client = login(application, "operator")
    own = client.headers["x-csrf-token"]
    del client.headers["x-csrf-token"]
    assert client.post("/api/v1/matching/preview", json={}).status_code == 403
    client.headers["x-csrf-token"] = "jeton-forge"
    assert client.post("/api/v1/matching/preview", json={}).status_code == 403
    client.headers["x-csrf-token"] = own
    client.headers["origin"] = "http://evil.example"
    assert client.post("/api/v1/matching/preview", json={}).status_code == 403
    client.headers["origin"] = "http://127.0.0.1"
    assert client.post("/api/v1/matching/preview", json={}).status_code != 403
    other = login(application, "validator")  # le jeton valide d'une AUTRE session ne fonctionne pas
    client.headers["x-csrf-token"] = other.cookies.get(sessions.CSRF_COOKIE)
    assert client.post("/api/v1/matching/preview", json={}).status_code == 403


def test_documentation_is_closed_in_production(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    client = new_client(create_app(local=False))
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/invoices/1").status_code in (401, 404)


# ---------------------------------------------------------------- P5.2 : approbation protégée


def seed_invoice(factory):
    from test_invoice_corrections import seed
    from test_invoice_validation import ready

    seed(factory)
    ready(factory)


def test_approval_requires_authenticated_validator_and_is_traced(secured):
    application, factory = secured
    seed_invoice(factory)
    body = {"decision_reason": "motif de test"}
    for role in ("operator", "auditor", "admin"):
        assert login(application, role).post("/api/v1/invoices/501/approve", json=body).status_code == 403
    assert new_client(application).post("/api/v1/invoices/501/approve", json=body, headers=HEADERS).status_code == 401
    validator = login(application, "validator")
    assert validator.post("/api/v1/invoices/501/approve", json={**body, "decided_by": "autre"}).status_code == 422  # identité jamais fournie par le client
    ok = validator.post("/api/v1/invoices/501/approve", json={"decision_reason": "Facture vérifiée sur pièce"})
    assert ok.status_code == 200 and ok.json()["decided_by"] == "validator"
    with factory() as db:
        assert db.scalar(select(InvoiceValidationEvent.decided_by)) == "validator"
        assert {e.action for e in db.scalars(select(AuditEvent))} >= {"invoice.approve", "access.denied"}


def test_four_eyes_the_corrector_cannot_approve(secured):
    application, factory = secured
    seed_invoice(factory)
    validator = login(application, "validator")
    corrected = validator.patch("/api/v1/invoices/501/correct", json={"field_name": "supplier_name", "new_value": "Fournisseur Corrigé", "reason": "faute de frappe"})
    assert corrected.status_code == 200
    with factory() as db:
        from backend.app.models.invoice_correction import InvoiceCorrection

        assert db.scalar(select(InvoiceCorrection.corrected_by)) == "validator"  # identité authentifiée, transactionnelle
    blocked = validator.post("/api/v1/invoices/501/approve", json={"decision_reason": "tentative d'auto-approbation"})
    assert blocked.status_code == 422 and "Séparation des tâches" in blocked.json()["detail"]
    with factory() as db:
        assert db.get(Invoice, 501).validation_status == "pending"
    rejected = validator.post("/api/v1/invoices/501/reject", json={"decision_reason": "Rejet motivé par le relecteur"})
    assert rejected.status_code == 200  # le rejet reste possible ; seule l'approbation est sous séparation des tâches


def test_no_automatic_financial_approval_path_exists(secured):
    application, _ = secured
    approvers = [(m, p) for m, p in api_routes(application) if rbac.classify(m, p)[1] == "invoices:decide"]
    assert sorted(approvers) == [("POST", "/invoices/{invoice_id}/approve"), ("POST", "/invoices/{invoice_id}/reject")]


# ---------------------------------------------------------------- P5.5 : audit


def test_audit_trail_is_chained_complete_and_free_of_secrets(secured):
    application, factory = secured
    seed_invoice(factory)
    new_client(application).post("/api/v1/auth/login", json={"username": "operator", "password": "Mot-De-Passe-Secret-Faux1"}, headers=HEADERS)
    operator = login(application, "operator")
    assert operator.patch("/api/v1/invoices/501/correct", json={"field_name": "customer_name", "new_value": "Client Y", "reason": "correction demandée"}).status_code == 200
    assert operator.get("/api/v1/exports/invoices.json").status_code == 403  # l'opérateur n'exporte pas...
    assert operator.get("/api/v1/invoices").status_code == 200  # ...mais lit les factures à relire (flux de l'interface, non audité)
    auditor = login(application, "auditor")
    assert auditor.get("/api/v1/exports/invoices.csv").status_code == 200
    events = auditor.get("/api/v1/audit/events?limit=100").json()["items"]
    actions = {(e["action"], e["outcome"]) for e in events}
    assert {("auth.login", "failure"), ("auth.login", "success"), ("invoice.correct", "success"),
            ("access.denied", "denied"), ("export.csv", "authorized")} <= actions
    assert all(e["correlation_id"] for e in events)
    flat = json.dumps(events).lower()
    assert "mot-de-passe-secret" not in flat and "scrypt" not in flat and sessions.COOKIE not in flat
    verified = auditor.get("/api/v1/audit/verify").json()
    assert verified["valid"] is True and verified["checked"] >= len(events)
    with factory() as db:  # falsifier une ligne rompt la chaîne
        db.execute(text("UPDATE audit_events SET outcome = 'success' WHERE action = 'access.denied'"))
        db.commit()
    assert auditor.get("/api/v1/audit/verify").json()["valid"] is False


def test_audit_endpoints_are_restricted_and_read_only(secured):
    application, _ = secured
    for role in ("operator", "validator"):
        assert login(application, role).get("/api/v1/audit/events").status_code == 403
    admin = login(application, "admin")
    assert admin.get("/api/v1/audit/events").status_code == 200
    for method in ("post", "put", "patch", "delete"):
        assert getattr(admin, method)("/api/v1/audit/events").status_code in (403, 404, 405)


def test_audit_sanitizer_drops_secrets_and_bounds_size():
    cleaned = json.loads(audit.sanitize({"access_token": "abc", "password": "x", "reason_code": "ok", "note": "n" * 1000, "client_secret": "s",
                                         "authorization": "Bearer z", "document_text": "contenu confidentiel", "field": "total_ttc"}))
    assert set(cleaned) == {"note", "field"} and len(cleaned["note"]) == 200


def test_log_filter_redacts_secrets_and_adds_correlation():
    import logging

    record = logging.LogRecord("t", logging.WARNING, __file__, 1, "refresh_token=abc123 Authorization: Bearer xyz password=hunter2 ok", (), None)
    audit.RedactingFilter().filter(record)
    assert "abc123" not in record.msg and "hunter2" not in record.msg and "ok" in record.msg and record.correlation_id == "-"


def test_access_logs_never_carry_oauth_codes_or_states():
    import logging

    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/1.1" %d',
                               ("127.0.0.1:5000", "GET", "/api/v1/connectors/oauth/callback?code=4%2F0AbCdEf&state=Zs9Xk2LmNq&scope=x", 200), None)
    audit.RedactingFilter().filter(record)
    assert "4%2F0AbCdEf" not in record.msg and "Zs9Xk2LmNq" not in record.msg and "oauth/callback?code=[masqué]" in record.msg


def test_correlation_id_is_propagated_and_sanitised(secured):
    application, _ = secured
    client = new_client(application)
    assert re.fullmatch(r"[0-9a-f]{32}", client.get("/api/v1/health").headers["x-request-id"])
    assert client.get("/api/v1/health", headers={"x-request-id": "corr-12345678"}).headers["x-request-id"] == "corr-12345678"
    forged = client.get("/api/v1/health", headers={"x-request-id": "a b;Set-Cookie: x"})
    assert "set-cookie" not in forged.headers and re.fullmatch(r"[0-9a-f]{32}", forged.headers["x-request-id"])
    assert client.get("/api/v1/health").headers["x-content-type-options"] == "nosniff"


# ---------------------------------------------------------------- P5.7 : observabilité


def test_status_and_metrics_are_real_and_restricted(secured):
    application, _ = secured
    anonymous = new_client(application)
    assert anonymous.get("/api/v1/health/ready").json() == {"status": "ready"}
    assert anonymous.get("/api/v1/system/status").status_code == 401
    assert login(application, "operator").get("/api/v1/system/status").status_code == 403
    auditor = login(application, "auditor")
    status = auditor.get("/api/v1/system/status").json()
    assert status["auth"] == {"enabled": True} and status["database"]["status"] == "ok"
    assert status["worker"]["status"] == "never_seen" and status["scheduler"]["status"] == "disabled"
    assert status["queue"] == {"jobs_by_status": {}}
    snapshot = auditor.get("/api/v1/system/metrics").json()
    assert snapshot["totals"].get("2xx", 0) >= 2 and "GET /api/v1/system/status" in snapshot["routes"]
    assert snapshot["routes"]["GET /api/v1/system/status"]["p95_ms"] is not None


def test_worker_heartbeat_is_reported(secured):
    application, factory = secured
    from backend.app.security.heartbeat import beat

    beat(factory, "worker", "worker-1")
    assert login(application, "admin").get("/api/v1/system/status").json()["worker"]["status"] == "ok"


# ---------------------------------------------------------------- P5.3 : OAuth


def test_oauth_tokens_are_encrypted_at_rest_and_legacy_plaintext_is_migrated(tmp_path, monkeypatch):
    from backend.app.services import oauth_service as oauth

    monkeypatch.setattr(settings, "APP_ENV", "local")
    (tmp_path / "secrets").mkdir()
    store = oauth.SecretStore(tmp_path / "secrets")
    cid = "a" * 32
    path = store.root / "tokens" / f"{cid}.json"
    store.write(cid, {"access_token": "ACCESS-SECRET-123", "refresh_token": "REFRESH-SECRET-456", "expires_at": 1})
    raw = path.read_text()
    assert "ACCESS-SECRET-123" not in raw and "REFRESH-SECRET-456" not in raw and json.loads(raw)["alg"] == "fernet"
    assert store.read(cid)["refresh_token"] == "REFRESH-SECRET-456"
    path.write_text(json.dumps({"access_token": "LEGACY-PLAIN", "expires_at": 1}))
    assert store.read(cid)["access_token"] == "LEGACY-PLAIN"
    assert "LEGACY-PLAIN" not in path.read_text()  # rechiffré dès la lecture
    path.write_text(json.dumps({"v": 1, "alg": "fernet", "data": "falsifie"}))
    with pytest.raises(oauth.OAuthError):
        store.read(cid)


def test_production_requires_an_explicit_token_key(tmp_path, monkeypatch):
    from backend.app.services import oauth_service as oauth

    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "CONNECTOR_TOKEN_KEY", None)
    monkeypatch.setattr(settings, "CONNECTOR_TOKEN_KEY_FILE", None)
    (tmp_path / "secrets").mkdir()
    with pytest.raises(oauth.OAuthError) as caught:
        oauth.SecretStore(tmp_path / "secrets").write("b" * 32, {"access_token": "x"})
    assert caught.value.code == "token_key_missing"


def test_oauth_state_is_bound_to_the_initiating_session():
    from backend.app.services import oauth_service as oauth

    pending = oauth.PendingAuthorizations()
    state = pending.add("a" * 32, "verifier", bind=7)
    with pytest.raises(oauth.OAuthError) as caught:
        pending.pop(state, bind=8)
    assert caught.value.code == "oauth_state_session_mismatch"
    with pytest.raises(oauth.OAuthError):  # consommé : pas de rejeu, même avec la bonne session
        pending.pop(state, bind=7)
    assert pending.pop(pending.add("a" * 32, "v", bind=7), bind=7) == ("a" * 32, "v")


def test_oauth_callback_requires_the_session_that_started_the_flow(secured, tmp_path, monkeypatch):
    from backend.app.services import oauth_service as oauth

    application, _ = secured
    oauth.PENDING._items.clear()
    state = oauth.PENDING.add("a" * 32, "verifier", bind=999)
    anonymous = new_client(application).get(f"/api/v1/connectors/oauth/callback?code=abc&state={state}")
    assert anonymous.status_code == 401 and "Session" in anonymous.text
    assert state not in oauth.PENDING._items  # l'état est brûlé
    state = oauth.PENDING.add("a" * 32, "verifier", bind=999)  # lié à une AUTRE session
    admin = login(application, "admin")
    (tmp_path / "secrets").mkdir()
    monkeypatch.setattr(settings, "CONNECTOR_SECRETS_DIR", tmp_path / "secrets")
    mismatch = admin.get(f"/api/v1/connectors/oauth/callback?code=abc&state={state}")
    assert mismatch.status_code == 400 and "Connexion réussie" not in mismatch.text and "oauth_state_session_mismatch" in mismatch.text


def test_connector_responses_never_contain_secrets(secured, tmp_path, monkeypatch):
    application, _ = secured
    (tmp_path / "secrets").mkdir()
    monkeypatch.setattr(settings, "CONNECTOR_SECRETS_DIR", tmp_path / "secrets")
    admin = login(application, "admin")
    created = admin.post("/api/v1/connectors", json={"provider": "google_drive", "name": "Test", "scope": {"folder_id": "abc123"}, "supplier": "Fournisseur"})
    assert created.status_code == 201, created.text
    listing = json.dumps(admin.get("/api/v1/connectors").json()).lower()
    for forbidden in ("access_token", "refresh_token", "client_secret", "code_verifier", "password"):
        assert forbidden not in listing
    refused = login(application, "auditor").post("/api/v1/connectors", json={"provider": "google_drive", "name": "x", "scope": {}, "supplier": "x"})
    assert refused.status_code == 403


# ---------------------------------------------------------------- P5.4 : fichiers et ressources


def test_upload_signature_name_and_size_are_enforced(secured):
    application, _ = secured
    operator = login(application, "operator")
    fake = operator.post("/api/v1/documents/upload", files={"file": ("facture.pdf", b"MZ\x90\x00 pas un pdf", "application/pdf")})
    assert fake.status_code in (400, 415, 422), fake.text
    exe = operator.post("/api/v1/documents/upload", files={"file": ("virus.exe", b"MZ\x90\x00", "application/octet-stream")})
    assert exe.status_code in (400, 415, 422)
    traversal = operator.post("/api/v1/documents/upload", files={"file": ("../../etc/passwd.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})
    assert traversal.status_code in (200, 201, 400, 415, 422)
    if traversal.status_code in (200, 201):
        assert ".." not in json.dumps(traversal.json())
    assert login(application, "auditor").post("/api/v1/documents/upload", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}).status_code == 403


def test_heavy_routes_are_rate_limited_per_account_and_audited(secured, monkeypatch):
    application, factory = secured
    monkeypatch.setattr(settings, "HEAVY_REQUESTS_PER_MINUTE", 3)
    sessions.HEAVY.reset()
    operator, other = login(application, "operator"), login(application, "admin")
    codes = [operator.post("/api/v1/captures/analyze", files={"file": ("p.png", b"pas une image", "image/png")}).status_code for _ in range(5)]
    assert 429 not in codes[:3] and codes[3:] == [429, 429]  # au-delà de la limite : refus ; les trois premiers sont traités (ici rejetés comme image invalide)
    assert operator.get("/api/v1/documents/").status_code != 429  # les lectures ne comptent pas
    assert other.get("/api/v1/documents/").status_code != 429  # limite par compte : un autre compte n'est pas affecté
    with factory() as db:
        assert db.scalar(select(AuditEvent.action).where(AuditEvent.action == "access.rate_limited")) == "access.rate_limited"
    sessions.HEAVY.reset()


def test_connector_scope_blocks_ssrf_style_hosts_and_identifiers(secured, tmp_path, monkeypatch):
    application, _ = secured
    (tmp_path / "secrets").mkdir()
    monkeypatch.setattr(settings, "CONNECTOR_SECRETS_DIR", tmp_path / "secrets")
    admin = login(application, "admin")
    base = {"provider": "graph_drive", "name": "ssrf", "supplier": "x", "scope": {"drive_id": "d1", "folder_id": "f1"}}
    for hosts in (["169.254.169.254"], ["localhost"], ["127.0.0.1"], ["evil.example.com"], ["internal.sharepoint.com.evil.example"], "sharepoint.com", ["a.sharepoint.com"] * 6):
        scope = {**base["scope"], "allowed_download_hosts": hosts}
        assert admin.post("/api/v1/connectors", json={**base, "scope": scope}).status_code == 422, hosts
    for identifier in ("../../etc", "http://169.254.169.254/", "a b", "x" * 600, "folder/../x"):
        assert admin.post("/api/v1/connectors", json={**base, "scope": {"drive_id": "d1", "folder_id": identifier}}).status_code == 422, identifier
    ok = admin.post("/api/v1/connectors", json={**base, "scope": {**base["scope"], "allowed_download_hosts": ["contoso-my.sharepoint.com"]}})
    assert ok.status_code == 201


def test_oauth_endpoints_are_pinned_to_the_provider_hosts():
    from backend.app.services import oauth_service as oauth

    for provider in oauth.PROVIDERS:
        client = {"tenant": "common", "client_id": "x"}
        assert oauth._endpoint(provider, "token", client).startswith("https://")
    original = oauth.FAMILIES["google"]["token"]
    try:
        oauth.FAMILIES["google"]["token"] = "https://evil.example/token"
        with pytest.raises(oauth.OAuthError):
            oauth._endpoint("google_drive", "token", {"tenant": "common"})
        oauth.FAMILIES["google"]["token"] = "http://oauth2.googleapis.com/token"
        with pytest.raises(oauth.OAuthError):
            oauth._endpoint("google_drive", "token", {"tenant": "common"})
    finally:
        oauth.FAMILIES["google"]["token"] = original


def test_document_filenames_are_data_never_markup_or_paths(secured):
    application, factory = secured
    operator = login(application, "operator")
    hostile = '"><img src=x onerror=window.__xss=1>.pdf'
    response = operator.post("/api/v1/documents/upload", files={"file": (hostile, b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf")},
                             data={"document_type": "invoice", "supplier": "Fournisseur <script>alert(1)</script>"})
    assert response.status_code in (200, 201, 400, 415, 422)
    assert response.headers["content-type"].startswith("application/json")  # jamais rendu comme HTML par l'API
    listing = operator.get("/api/v1/documents/")
    assert listing.headers["content-type"].startswith("application/json") and listing.headers["x-content-type-options"] == "nosniff"


def test_capture_limits_apply_through_the_secured_api(secured):
    application, _ = secured
    operator = login(application, "operator")
    assert operator.post("/api/v1/captures/video", files={"file": ("v.mp4", b"pas une video", "video/mp4")}).status_code in (400, 415, 422)
    assert operator.post("/api/v1/captures/analyze", files={"file": ("p.png", b"pas une image", "image/png")}).status_code in (400, 415, 422)
    assert login(application, "validator").post("/api/v1/captures/video", files={"file": ("v.mp4", b"x", "video/mp4")}).status_code == 403


def test_oauth_scopes_stay_read_only_and_pkce_s256_is_used():
    import re as _re
    from urllib.parse import parse_qs, urlsplit

    from backend.app.services import oauth_service as oauth

    for provider, spec in oauth.PROVIDERS.items():
        assert all(_re.search(r"(readonly|\.Read$|offline_access)", scope) for scope in spec["scopes"]), (provider, spec["scopes"])
        assert not any(_re.search(r"(Write|ReadWrite|Send|full|\.all$|/drive$)", scope, _re.I) for scope in spec["scopes"])

    class Store:
        def client(self, provider):
            return {"client_id": "id-test", "redirect_uri": "http://127.0.0.1:18090/api/v1/connectors/oauth/callback", "tenant": "common"}

    pending = oauth.PendingAuthorizations()
    query = parse_qs(urlsplit(oauth.start_authorization(Store(), "google_drive", "a" * 32, pending=pending, bind=1)["authorization_url"]).query)
    assert query["code_challenge_method"] == ["S256"] and len(query["code_challenge"][0]) == 43 and len(query["state"][0]) >= 40
    assert "code_verifier" not in query  # le vérificateur reste côté serveur


@pytest.mark.parametrize("path", ["/system/status", "/system/info", "/system/metrics"])
def test_service_health_is_reserved_to_admin_and_auditor(secured, path):
    """DASH.41 : la matrice complète, par rôle, des indicateurs de santé des services."""
    application, _ = secured
    assert new_client(application).get("/api/v1" + path).status_code == 401
    for role, expected in {"admin": 200, "auditor": 200, "operator": 403, "validator": 403}.items():
        response = login(application, role).get("/api/v1" + path)
        assert response.status_code == expected, (role, path)
        if expected == 403:
            assert not ({"database", "worker", "migrations", "scheduler", "routes", "modules"} & set(response.json()))


def test_anonymous_readiness_gives_no_detail(secured):
    application, _ = secured
    assert new_client(application).get("/api/v1/health/ready").json() == {"status": "ready"}


def test_integration_navigation_import_and_local_watcher_routes_have_explicit_rbac():
    connector = "/connectors/" + "a" * 32
    routes = {
        ("GET", connector + "/browse"): "connectors:read",
        ("PUT", connector + "/scope"): "connectors:manage",
        ("POST", connector + "/import"): "connectors:sync",
        ("GET", "/stream/watcher"): "connectors:read",
        ("POST", "/stream/watcher/start"): "connectors:manage",
        ("POST", "/stream/watcher/stop"): "connectors:manage",
    }
    for (method, path), permission in routes.items():
        assert rbac.classify(method, path)[1] == permission
    assert rbac.allowed("admin", "connectors:manage")
    assert rbac.allowed("operator", "connectors:sync") and not rbac.allowed("operator", "connectors:manage")
    assert rbac.allowed("validator", "connectors:read") and not rbac.allowed("validator", "connectors:sync")
    assert rbac.allowed("auditor", "connectors:read") and not rbac.allowed("auditor", "connectors:manage")
