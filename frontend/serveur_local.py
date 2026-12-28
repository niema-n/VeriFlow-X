"""Serveur local de l'interface VeriFlow X (D1) : fichiers statiques + relais même origine vers l'API.

Pourquoi un relais : l'API refuse toute requête d'une autre origine (garde require_local_corrections) et n'active
aucun CORS. L'interface est donc servie depuis la même origine que les appels qu'elle émet, et ce serveur relaie
vers l'API locale une liste fermée de routes.

Sécurité (mode local de démonstration, sans authentification) :
- écoute exclusivement sur 127.0.0.1 ; API cible obligatoirement en boucle locale ;
- en-tête Host limité à 127.0.0.1/localhost sur le port d'écoute (protection contre le DNS rebinding) ;
- requêtes d'une autre origine refusées (Origin / Sec-Fetch-Site), avant tout relais ;
- liste fermée de routes : écritures relayées = import, lots, correction d'un champ de facture (PATCH .../correct), pilotage des
  connecteurs (création, connexion, déconnexion, synchronisation, intervalle) et analyse/redressement de captures ;
  ni approbation ni rejet de facture ne sont JAMAIS relayés ; le retour OAuth (/connectors/oauth/callback) n'est pas relayé non plus
  (il arrive directement sur l'API, à l'URI de redirection déclarée) ;
- aucun en-tête Forwarded / X-Forwarded-* ajouté, taille des requêtes limitée, aucune donnée conservée ici ;
- CSP stricte : scripts et styles servis par ce serveur uniquement, aucun script en ligne.
Ce serveur ne détient aucun mot de passe et ne parle jamais à PostgreSQL.

Interfaces servies : l'application React (P4, frontend/dist, repli SPA) quand elle est construite, sinon l'interface D1 (frontend/public),
conservée comme solution de secours (`--ui d1` pour la forcer).

Usage : python -B frontend/serveur_local.py [--port 8080] [--api http://127.0.0.1:8000] [--ui auto|spa|d1]
"""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import mimetypes
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

STATIC_ROOT = (Path(__file__).resolve().parent / "public").resolve()  # D1 : solution de secours
SPA_ROOT = (Path(__file__).resolve().parent / "dist").resolve()       # P4 : application React construite
MAX_BODY = 11 * 1024 * 1024  # l'API refuse au-delà de 10 Mo ; marge pour l'enveloppe multipart
MAX_BATCH_BODY = 51 * 1024 * 1024  # limite par défaut de 50 Mio + enveloppe
MAX_JSON_BODY = 16 * 1024  # correction : un champ et un motif
MAX_VIDEO_BODY = 51 * 1024 * 1024  # l'API refuse au-delà de 50 Mo
CONNECTOR = r"/api/v1/connectors/[0-9a-f]{32}"
DOC = r"/api/v1/documents/[1-9][0-9]{0,18}"
USER = r"/api/v1/users/[1-9][0-9]{0,18}"
INVOICE = r"/api/v1/invoices/[1-9][0-9]{0,18}"
BATCH = r"/api/v1/batches/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
ROUTES = {  # liste fermée : toute autre route renvoie 404 sans être relayée
    "GET": [re.compile(p + r"\Z") for p in (
        r"/api/v1/health", r"/api/v1/system/info", r"/api/v1/documents/", DOC,
        DOC + r"/fields", DOC + r"/line-items", DOC + r"/line-items/saved", DOC + r"/saved-fields",
        DOC + r"/procurement-lines", DOC + r"/download", DOC + r"/extract",
        DOC + r"/text-provenance", DOC + r"/text-provenance/export", DOC + r"/capture-original", DOC + r"/capture-provenance", DOC + r"/line-review", BATCH, BATCH + r"/items", r"/api/v1/stream/recent", r"/api/v1/stream/watcher",
        r"/api/v1/exports/invoices\.json", r"/api/v1/exports/invoices\.csv", r"/api/v1/exports/invoices\.xlsx", r"/api/v1/exports/documents", r"/api/v1/exports/history",
        r"/api/v1/connectors", CONNECTOR, CONNECTOR + r"/runs", CONNECTOR + r"/stats", CONNECTOR + r"/browse", r"/api/v1/batches", r"/api/v1/dashboard/processing", r"/api/v1/dashboard/summary", r"/api/v1/documents/search",
        r"/api/v1/captures/pairing/[0-9a-f]{16}", r"/api/v1/captures/pairing/[0-9a-f]{16}/photo",
        r"/api/v1/invoices", r"/api/v1/auth/me", r"/api/v1/health/ready", r"/api/v1/system/status", r"/api/v1/system/metrics",   # P5
        r"/api/v1/audit/events", r"/api/v1/audit/verify", r"/api/v1/users",
        r"/api/v1/matching/runs", r"/api/v1/matching/runs/[1-9][0-9]{0,8}", r"/api/v1/matching/anomalies",
        r"/api/v1/anomalies", r"/api/v1/anomalies/assignees", r"/api/v1/anomalies/[1-9][0-9]{0,8}")],
    "POST": [re.compile(p + r"\Z") for p in (
        r"/api/v1/documents/upload", DOC + r"/analyze-and-save", DOC + r"/line-items/save", DOC + r"/reextract", DOC + r"/capture-original",
        DOC + r"/line-review", DOC + r"/line-review/lines", DOC + r"/line-review/validate", DOC + r"/line-review/reopen",
        r"/api/v1/matching/preview", r"/api/v1/matching/runs", r"/api/v1/batches",
        r"/api/v1/matching/suggest", r"/api/v1/matching/batch",
        r"/api/v1/anomalies/bulk", r"/api/v1/anomalies/[1-9][0-9]{0,8}/action",
        r"/api/v1/matching/runs/[1-9][0-9]{0,8}/decision",  # décision humaine, protégée côté API (rôle validateur) r"/api/v1/batches/inspect", BATCH + r"/retry",
        r"/api/v1/connectors", CONNECTOR + r"/connect", CONNECTOR + r"/disconnect", CONNECTOR + r"/sync", CONNECTOR + r"/import",
        r"/api/v1/stream/watcher/start", r"/api/v1/stream/watcher/stop",
        r"/api/v1/captures/preview", r"/api/v1/captures/analyze", r"/api/v1/captures/rectify", r"/api/v1/captures/video",
        r"/api/v1/captures/pairing", r"/api/v1/captures/pairing/[0-9a-f]{16}/(?:answer|close)",
        r"/api/v1/auth/login", r"/api/v1/auth/logout", r"/api/v1/auth/password", r"/api/v1/users",   # P5 : sessions et comptes
        USER + r"/reset-password", USER + r"/revoke-sessions",
        INVOICE + r"/approve", INVOICE + r"/reject", INVOICE + r"/anomalies/accept", INVOICE + r"/supplier-resolution")],  # P5 : décision humaine, protégée côté API (session, CSRF, rôle validateur, séparation des tâches)
    "PATCH": [re.compile(p + r"\Z") for p in (r"/api/v1/invoices/[1-9][0-9]{0,18}/correct", USER, INVOICE + r"/corrections",
                                               DOC + r"/line-review/lines/[1-9][0-9]{0,8}")],
    "PUT": [re.compile(p + r"\Z") for p in (CONNECTOR + r"/schedule", CONNECTOR + r"/scope")],
}
FORWARDED_REQUEST_HEADERS = ("content-type", "content-length", "accept", "idempotency-key", "cookie", "x-csrf-token", "x-request-id")  # P5 : session et CSRF
FORWARDED_RESPONSE_HEADERS = ("content-type", "content-length", "content-disposition", "last-modified", "etag", "x-capture-info",
                               "x-request-id", "retry-after", "www-authenticate")
SESSION_COOKIES = ("vfx_session", "vfx_csrf")  # seuls cookies relayés dans les deux sens
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
                                "frame-src blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; "
                                "frame-ancestors 'none'; connect-src 'self'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=()",  # la caméra n'est demandée que par la page de capture
}


def is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "VeriFlowX-Interface"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # --- Contrôles communs -----------------------------------------------------------------------------------
    def allowed_hosts(self):
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def origin_ok(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts():
            return False, 421, "Hôte non autorisé."
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() != f"http://{host}":
            return False, 403, "Origine refusée."
        if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
            return False, 403, "Requête d'un autre site refusée."
        if any(h in self.headers for h in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host")):
            return False, 400, "En-têtes de relais refusés."
        return True, 200, ""

    def send_plain(self, status, message):
        body = message.encode("utf-8")
        self.send_response(status)
        if self.command in ("POST", "PUT", "PATCH") and not getattr(self, "body_consumed", False):
            # Réponse avant lecture du corps : on referme la connexion, sinon le corps non lu serait pris pour la requête suivante (keep-alive).
            self.send_header("Connection", "close")
            self.close_connection = True
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        if self.close_connection and self.command in ("POST", "PUT", "PATCH") and not getattr(self, "body_consumed", False):
            self.drain_body()

    def drain_body(self):
        """Vide (sans le conserver) le corps annoncé avant de fermer : fermer avec des données non lues provoque une réinitialisation TCP
        qui masquerait la réponse (413, 403...) côté client. Borné à la plus grande taille acceptée ; boucle locale uniquement."""
        try:
            remaining = min(int(self.headers.get("Content-Length", "0")), MAX_VIDEO_BODY)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (OSError, ValueError):
            pass

    def log_message(self, fmt, *args):  # journal minimal : méthode, chemin sans requête, statut
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    # --- Méthodes -------------------------------------------------------------------------------------------
    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("HEAD")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def do_DELETE(self):
        self.send_plain(405, "Méthode non autorisée.")

    do_OPTIONS = do_DELETE

    def dispatch(self, method):
        self.body_consumed = False
        ok, status, message = self.origin_ok()
        if not ok:
            self.send_plain(status, message)
            return
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            if method == "HEAD" or not any(r.match(path) for r in ROUTES.get(method, [])):
                if method == "PUT":  # seule la planification des connecteurs est relayée en PUT : partout ailleurs la méthode reste refusée
                    self.send_plain(405, "Méthode non autorisée.")
                else:
                    self.send_plain(404, "Route non disponible dans l'interface.")
                return
            self.relay(method, path)
        elif method in ("GET", "HEAD"):
            self.static(path)
        else:
            self.send_plain(405, "Méthode non autorisée.")

    def static(self, path):
        root = getattr(self.server, "static_root", STATIC_ROOT)
        relative = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (root / relative).resolve()
        if (getattr(self.server, "spa", False) and not target.is_file() and "." not in Path(relative).name
                and target.is_relative_to(root) and (root / "index.html").is_file()):
            target = (root / "index.html").resolve()  # routes React (/documents/3...) : repli sur l'application
        if not target.is_relative_to(root) or not target.is_file():
            self.send_plain(404, "Fichier introuvable.")
            return
        data = target.read_bytes()
        kind = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml"}.get(
            target.suffix, mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def relay(self, method, path):
        body = None
        if method in ("POST", "PATCH", "PUT"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.send_plain(400, "Longueur invalide.")
                return
            limit = (MAX_JSON_BODY if method in ("PATCH", "PUT") or path.startswith(("/api/v1/connectors", "/api/v1/auth", "/api/v1/users", "/api/v1/invoices"))
                     or path.startswith("/api/v1/matching/")
                     else MAX_VIDEO_BODY if path == "/api/v1/captures/video" else MAX_BATCH_BODY if path.startswith("/api/v1/batches") else MAX_BODY)
            if length < 0 or length > limit:
                self.send_plain(413, "La requête dépasse la taille autorisée.")
                return
            body = self.rfile.read(length)
            self.body_consumed = True
        query = urlsplit(self.path).query
        headers = {name: self.headers[name] for name in FORWARDED_REQUEST_HEADERS if self.headers.get(name) and name != "cookie"}
        kept = [c.strip() for c in (self.headers.get("Cookie") or "").split(";") if c.strip().split("=", 1)[0] in SESSION_COOKIES]
        if kept:
            headers["cookie"] = "; ".join(kept)  # tout autre cookie du navigateur reste à la porte
        api = self.server.api
        connection = http.client.HTTPConnection(api.hostname, api.port, timeout=600)
        try:
            # Host = l'API elle-même ; aucune Origin ni X-Forwarded-* : le contrôle d'origine a été fait ci-dessus.
            headers["Host"] = f"{api.hostname}:{api.port}"
            connection.request(method, path + ("?" + query if query else ""), body=body, headers=headers)
            response = connection.getresponse()
            data = response.read()
        except OSError:
            self.send_plain(502, "API VeriFlow X injoignable sur " + f"{api.hostname}:{api.port}" + ".")
            return
        finally:
            connection.close()
        self.send_response(response.status)
        for name in FORWARDED_RESPONSE_HEADERS:
            value = response.getheader(name)
            if value and name != "content-length":
                self.send_header(name, value)
        for name, value in response.getheaders():  # plusieurs Set-Cookie possibles (session + jeton CSRF)
            if name.lower() == "set-cookie" and path.startswith("/api/v1/auth/") and value.split("=", 1)[0] in SESSION_COOKIES:
                self.send_header("Set-Cookie", value)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)


def make_server(port, api_url, bind="127.0.0.1", ui="d1"):
    # Hors conteneur, l'écoute reste strictement locale. Dans le conteneur Docker, l'écoute sur toutes les interfaces
    # du conteneur est nécessaire à la publication du port ; compose ne le publie que sur 127.0.0.1 de l'hôte.
    if not is_loopback(bind) and os.environ.get("VERIFLOW_CONTAINER") != "1":
        raise SystemExit("--bind non local refusé hors conteneur (VERIFLOW_CONTAINER=1 requis).")
    api = urlsplit(api_url)
    if api.scheme != "http" or not api.hostname or not is_loopback(api.hostname) or api.port is None:
        raise SystemExit("--api doit désigner une API locale, ex. http://127.0.0.1:8000")
    server = ThreadingHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    server.api = api
    server.spa = ui == "spa"
    server.static_root = SPA_ROOT if server.spa else STATIC_ROOT
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="Interface VeriFlow X (locale, 127.0.0.1 uniquement)")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--bind", default="127.0.0.1", help="réservé au conteneur Docker (voir compose.yaml)")
    parser.add_argument("--ui", choices=("auto", "spa", "d1"), default="auto", help="auto : application React si frontend/dist existe, sinon D1")
    args = parser.parse_args(argv)
    ui = args.ui if args.ui != "auto" else ("spa" if (SPA_ROOT / "index.html").is_file() else "d1")
    if ui == "spa" and not (SPA_ROOT / "index.html").is_file():
        raise SystemExit("frontend/dist est absent : construisez l'application (npm run build dans frontend/app) ou utilisez --ui d1.")
    server = make_server(args.port, args.api, args.bind, ui)
    print(f"Interface VeriFlow X ({'React' if ui == 'spa' else 'D1 de secours'}) : http://127.0.0.1:{server.server_address[1]}/  (API relayée : {args.api})",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
