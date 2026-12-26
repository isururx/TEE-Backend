from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from typing import List

from app.api.dependencies.auth import ALL_STAFF_ROLES, OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.inventory import InventoryMovementCreate, InventoryMovementOut
from app.services import inventory_service

router = APIRouter()


@router.post("", response_model=InventoryMovementOut, status_code=status.HTTP_201_CREATED)
def record_inventory_movement(
    movement: InventoryMovementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return inventory_service.record_movement(db, movement, recorded_by=current_user.id)


@router.get(
    "/item/{item_id}",
    response_model=List[InventoryMovementOut],
    dependencies=[Depends(require_roles(ALL_STAFF_ROLES))],
)
def get_item_movements(
    item_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return inventory_service.get_movements_for_item(db, item_id, skip=skip, limit=limit)