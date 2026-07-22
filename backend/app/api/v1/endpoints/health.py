import time

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text

from app.api.deps import get_storage
from app.core.db import get_db
from app.core.redis_client import get_redis
from app.schemas.admin import ComponentHealth, ReadinessOut
from app.services.storage import ObjectStorage

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def liveness() -> dict:
    return {"status": "ok"}


async def _check(component: str, fn) -> ComponentHealth:
    start = time.perf_counter()
    try:
        await fn()
        return ComponentHealth(
            name=component, ok=True, latency_ms=round((time.perf_counter() - start) * 1000, 2)
        )
    except Exception as exc:
        return ComponentHealth(name=component, ok=False, detail=str(exc)[:200])


@router.get("/ready", response_model=ReadinessOut)
async def readiness(
    response: Response,
    db=Depends(get_db),
    storage: ObjectStorage = Depends(get_storage),
) -> ReadinessOut:
    components = [
        await _check("database", lambda: db.execute(text("SELECT 1"))),
        await _check("redis", lambda: get_redis().ping()),
        await _check("storage", storage.ping),
    ]
    ok = all(c.ok for c in components)
    if not ok:
        response.status_code = 503
    return ReadinessOut(status="ok" if ok else "degraded", components=components)
