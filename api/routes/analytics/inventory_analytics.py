from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.inventory_analytics import InventoryConsumptionAnalyticsResponse
from app.services.analytics.inventory_analytics_service import get_inventory_consumption_analytics


router = APIRouter()


@router.get(
    "/inventory-consumption",
    response_model=InventoryConsumptionAnalyticsResponse,
    summary="Get inventory consumption and stock movement analytics",
)
def get_inventory_consumption(
    start_date: Optional[date] = Query(None, description="Inclusive start date."),
    end_date: Optional[date] = Query(None, description="Inclusive end date."),
    category: Optional[str] = Query(None, min_length=1, max_length=100),
    item_id: Optional[int] = Query(None, ge=1),
    movement_type: Optional[str] = Query(None),
    supplier_id: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    try:
        return get_inventory_consumption_analytics(
            db=db,
            current_user=current_user,
            start_date=start_date,
            end_date=end_date,
            category=category,
            item_id=item_id,
            movement_type=movement_type,
            supplier_id=supplier_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
