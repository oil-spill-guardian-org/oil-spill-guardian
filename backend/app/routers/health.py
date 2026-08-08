"""Health / readiness endpoints."""
from fastapi import APIRouter

router = APIRouter(tags=["system"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness check - always returns ok when the process is up."""
    return {"status": "ok"}
