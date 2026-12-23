from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.block_health import PlantationBlockHealthResponse
from app.services.analytics.block_health_service import get_plantation_block_health


router = APIRouter()


@router.get(
    "/block-health",
    response_model=PlantationBlockHealthResponse,
    summary="Get plantation block health overview",
)
def get_block_health(
    block_id: Optional[int] = Query(None, gt=0),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    try:
        return get_plantation_block_health(
            db=db,
            current_user=current_user,
            block_id=block_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
