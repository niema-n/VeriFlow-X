"""Middleware ASGI : identifiant de corrélation, en-têtes de sécurité de l'API, mesure de latence."""

import re
import time
import uuid

from backend.app.security import audit, metrics

VALID_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
NO_STORE_PREFIXES = ("/api/v1/auth", "/api/v1/users", "/api/v1/audit", "/api/v1/exports", "/api/v1/system", "/api/v1/connectors")


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        incoming = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if VALID_ID.match(incoming) else uuid.uuid4().hex
        token = audit.correlation_id.set(request_id)
        started, status, path = time.perf_counter(), 500, scope.get("path", "")

        async def wrapped(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                extra = [(b"x-request-id", request_id.encode()), (b"x-content-type-options", b"nosniff")]
                if path.startswith(NO_STORE_PREFIXES):
                    extra.append((b"cache-control", b"no-store"))
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        try:
            await self.app(scope, receive, wrapped)
        finally:
            metrics.observe(scope.get("method", "GET"), path, status, time.perf_counter() - started)
            audit.correlation_id.reset(token)
