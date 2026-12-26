from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.worker_performance import WorkerPerformanceAnalyticsResponse
from app.services.analytics.worker_performance_service import get_worker_performance_analytics


router = APIRouter()


@router.get(
    "/worker-performance",
    response_model=WorkerPerformanceAnalyticsResponse,
    summary="Get worker task and attendance performance analytics",
)
def get_worker_performance(
    start_date: Optional[date] = Query(None, description="Inclusive start date."),
    end_date: Optional[date] = Query(None, description="Inclusive end date."),
    worker_id: Optional[int] = Query(None, ge=1),
    block_id: Optional[int] = Query(None, ge=1),
    supervisor_id: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    try:
        return get_worker_performance_analytics(
            db=db,
            current_user=current_user,
            start_date=start_date,
            end_date=end_date,
            worker_id=worker_id,
            block_id=block_id,
            supervisor_id=supervisor_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
