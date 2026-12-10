import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import text
from ..database import get_db
from ..storage import get_storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live")
def liveness():
    return {"status": "ok", "service": "researchpilot-api"}


@router.get("/ready")
def readiness(db: Session = Depends(get_db)):
    # 1. Database check
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Database readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Database health check failed."},
        )

    # 2. Storage check
    try:
        storage = get_storage()
        # Verify base path / connection
        if hasattr(storage, "base_dir") and not storage.base_dir.exists():
            storage.base_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        logger.exception("Storage readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "STORAGE_UNAVAILABLE", "message": "Storage health check failed."},
        )

    return {"status": "ready", "database": "connected", "storage": "available"}
