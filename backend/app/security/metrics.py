"""Métriques en mémoire, par processus (remises à zéro au redémarrage) : aucune valeur n'est inventée ni extrapolée entre processus."""

import re
import threading
import time
from collections import defaultdict, deque

STARTED = time.time()
_LOCK = threading.Lock()
_COUNTS = defaultdict(int)
_LATENCY = defaultdict(lambda: deque(maxlen=1000))
_ID = re.compile(r"/(?:\d+|[0-9a-f]{32}|[0-9a-f-]{36})(?=/|$)")


def route_group(path: str) -> str:
    return _ID.sub("/{id}", path)[:120]


def observe(method: str, path: str, status: int, seconds: float) -> None:
    group = f"{method} {route_group(path)}"
    with _LOCK:
        _COUNTS[(group, f"{status // 100}xx")] += 1
        _LATENCY[group].append(seconds * 1000)


def _pct(values, q):
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 1) if ordered else None


def snapshot() -> dict:
    with _LOCK:
        routes = {}
        for (group, klass), count in _COUNTS.items():
            routes.setdefault(group, {"requests": {}})["requests"][klass] = count
        for group, values in _LATENCY.items():
            routes[group].update({"samples": len(values), "p50_ms": _pct(values, 0.5), "p95_ms": _pct(values, 0.95)})
        totals = defaultdict(int)
        for (_, klass), count in _COUNTS.items():
            totals[klass] += count
    return {"scope": "processus API courant, depuis son démarrage", "uptime_seconds": int(time.time() - STARTED),
            "totals": dict(totals), "routes": routes}


def reset() -> None:
    with _LOCK:
        _COUNTS.clear()
        _LATENCY.clear()
