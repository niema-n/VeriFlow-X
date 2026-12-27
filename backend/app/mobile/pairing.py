"""Sessions d'appairage téléphone ↔ ordinateur : en mémoire, temporaires, un propriétaire, un seul téléphone à la fois.

Aucune image ne passe ici : uniquement la description de la connexion WebRTC (offre et réponse SDP).
"""

import hashlib
import hmac
import secrets
import time

PAIR_TTL = 300        # secondes pour scanner le QR
SESSION_TTL = 1800    # durée maximale d'une session appairée
MAX_SESSIONS = 5
MAX_SDP = 48_000


class PairingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Session:
    def __init__(self, owner: str, now: float):
        self.id = secrets.token_hex(8)
        self.owner = owner
        self.created = now
        self.paired = None          # instant du premier téléphone connecté
        self.phone = None           # connexion courante
        self.device = None          # empreinte du secret du premier téléphone : lui seul peut se reconnecter
        self.offer = None
        self.offer_id = 0
        self.answer = None

    def expires_at(self) -> float:
        return (self.paired or self.created) + (SESSION_TTL if self.paired else PAIR_TTL)

    def state(self) -> str:
        if self.paired is None:
            return "waiting"
        return "connected" if self.phone is not None else "disconnected"


class Store:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.sessions: dict[str, Session] = {}
        self.tokens: dict[str, str] = {}   # empreinte du jeton -> identifiant de session (le jeton n'est pas conservé)

    def _purge(self):
        now = self.clock()
        for key, session in list(self.sessions.items()):
            if session.expires_at() <= now:
                self.close(key)

    def create(self, owner: str) -> tuple[Session, str]:
        self._purge()
        for key, session in list(self.sessions.items()):
            if session.owner == owner:   # un seul appairage actif par personne
                self.close(key)
        if len(self.sessions) >= MAX_SESSIONS:
            raise PairingError(429, "Trop d'appairages en cours. Réessayez dans quelques minutes.")
        session, token = Session(owner, self.clock()), secrets.token_urlsafe(32)
        self.sessions[session.id] = session
        self.tokens[_digest(token)] = session.id
        return session, token

    def get(self, session_id: str, owner: str) -> Session:
        self._purge()
        session = self.sessions.get(session_id)
        if session is None or not hmac.compare_digest(session.owner.encode(), owner.encode()):
            raise PairingError(404, "Appairage introuvable ou expiré.")   # même réponse : rien n'est révélé
        return session

    def join(self, token: str, device: str, connection) -> Session:
        self._purge()
        session = self.sessions.get(self.tokens.get(_digest(token), ""))
        if session is None:
            raise PairingError(403, "Code expiré ou inconnu. Générez un nouveau code sur l'ordinateur.")
        if session.device is None:
            session.device, session.paired = _digest(device), self.clock()
        elif not hmac.compare_digest(session.device, _digest(device)):
            raise PairingError(403, "Ce code a déjà été utilisé par un autre appareil.")
        session.phone = connection
        session.offer = session.answer = None
        return session

    def leave(self, session: Session, connection):
        if session.phone is connection:
            session.phone = None
            session.offer = session.answer = None

    def set_offer(self, session: Session, sdp: str):
        if not isinstance(sdp, str) or not sdp.startswith("v=0") or len(sdp) > MAX_SDP:
            raise PairingError(422, "Offre invalide.")
        session.offer, session.answer = sdp, None
        session.offer_id += 1

    def close(self, session_id: str):
        session = self.sessions.pop(session_id, None)
        if session is not None:
            self.tokens = {k: v for k, v in self.tokens.items() if v != session_id}
        return session
