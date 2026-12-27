"""CAM.BUG.01 — l'aperçu et la signalisation ont leur limite ; la protection des opérations lourdes reste."""

from backend.app.core.config import settings
from backend.app.security import deps, rbac, sessions


def test_streams_have_their_own_bounded_allowance():
    for (method, template), (name, limit) in deps.STREAM_LIMITS.items():
        assert rbac.RULES[(method, template)] == "captures:use" and name in ("preview", "signal") and 60 < limit <= 180
    assert ("POST", "/captures/rectify") not in deps.STREAM_LIMITS
    assert ("POST", "/captures/pairing") not in deps.STREAM_LIMITS  # créer des appairages reste une opération limitée


def test_the_limiter_still_refuses_abuse():
    limiter = sessions.RateLimiter()
    assert all(limiter.allow("s", 180) for _ in range(180)) and not limiter.allow("s", 180)
    assert all(limiter.allow("u") for _ in range(settings.HEAVY_REQUESTS_PER_MINUTE)) and not limiter.allow("u")
