from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.yield_analytics import YieldProductivityResponse
from app.services.analytics.yield_analytics_service import get_yield_productivity_report


router = APIRouter()


@router.get(
    "/yield-productivity",
    response_model=YieldProductivityResponse,
    summary="Get estate yield and harvest productivity analytics",
)
def get_yield_productivity(
    start_date: Optional[date] = Query(None, description="Inclusive start date."),
    end_date: Optional[date] = Query(None, description="Inclusive end date."),
    block_id: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    try:
        return get_yield_productivity_report(
            db=db,
            current_user=current_user,
            start_date=start_date,
            end_date=end_date,
            block_id=block_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
