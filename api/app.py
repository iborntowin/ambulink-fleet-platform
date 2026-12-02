"""AmbuLink - API de suivi de flotte (test PFE ING-06).

API volontairement simple : stateless, config par variables d'environnement,
sondes de santé, métriques Prometheus. Toutes les données sont fictives.
"""
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Gauge, Histogram,
                               generate_latest)
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

DATABASE_URL = os.environ["DATABASE_URL"]
SILENT_AFTER_SECONDS = int(os.getenv("SILENT_AFTER_SECONDS", "60"))

pool = ConnectionPool(
    DATABASE_URL,
    min_size=2,
    max_size=int(os.getenv("DB_POOL_MAX", "10")),
    open=False,
)

REQUESTS = Counter("http_requests_total", "Requêtes HTTP", ["method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Latence HTTP", ["route"])
SILENT = Gauge("ambulink_ambulances_silent", "Ambulances actives sans position récente")


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open(wait=True, timeout=30)
    yield
    pool.close()


app = FastAPI(title="AmbuLink Fleet API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unmatched")  # évite l'explosion de cardinalité
    LATENCY.labels(route).observe(time.perf_counter() - start)
    REQUESTS.labels(request.method, route, response.status_code).inc()
    return response


class Position(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(default=0, ge=0, le=250)
    status: str | None = Field(default=None, pattern="^(available|en_route|on_site|offline)$")


@app.get("/health")
def health():
    """Liveness : le process répond (ne touche pas la base)."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness : la base est joignable. Utilisé par l'orchestrateur / le load balancer."""
    try:
        with pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")
    except Exception:
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ready"}


@app.get("/ambulances")
def list_ambulances(status: str | None = None, limit: int = 100):
    limit = max(1, min(limit, 500))
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT code, region, status, last_seen FROM ambulances "
            "WHERE (%s::text IS NULL OR status = %s) ORDER BY code LIMIT %s",
            (status, status, limit),
        ).fetchall()
    return [{"code": r[0], "region": r[1], "status": r[2], "last_seen": r[3]} for r in rows]


@app.post("/ambulances/{code}/positions", status_code=201)
def post_position(code: str, p: Position):
    """Une ambulance envoie sa position (~toutes les 5 s => ~100 écritures/s pour 500 véhicules)."""
    with pool.connection() as conn:
        row = conn.execute("SELECT id FROM ambulances WHERE code = %s", (code,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="ambulance inconnue")
        conn.execute(
            "INSERT INTO positions (ambulance_id, lat, lon, speed_kmh) VALUES (%s, %s, %s, %s)",
            (row[0], p.lat, p.lon, p.speed_kmh),
        )
        conn.execute(
            "UPDATE ambulances SET last_seen = now(), status = COALESCE(%s, status) WHERE id = %s",
            (p.status, row[0]),
        )
    return {"ok": True}


@app.get("/ambulances/{code}/positions/latest")
def latest_position(code: str):
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT p.recorded_at, p.lat, p.lon, p.speed_kmh FROM positions p "
            "JOIN ambulances a ON a.id = p.ambulance_id WHERE a.code = %s "
            "ORDER BY p.recorded_at DESC LIMIT 1",
            (code,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="aucune position")
    return {"recorded_at": row[0], "lat": row[1], "lon": row[2], "speed_kmh": row[3]}


@app.get("/metrics")
def metrics():
    try:  # métrique métier : ambulances actives qui ne remontent plus de position
        with pool.connection(timeout=2) as conn:
            n = conn.execute(
                "SELECT count(*) FROM ambulances WHERE status <> 'offline' "
                "AND last_seen < now() - make_interval(secs => %s)",
                (SILENT_AFTER_SECONDS,),
            ).fetchone()[0]
        SILENT.set(n)
    except Exception:
        pass
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
