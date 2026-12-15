from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.db.database import get_db
from app.schemas.inventory import InventoryMovementCreate, InventoryMovementOut
from app.services import inventory_service

router = APIRouter()


@router.post("", response_model=InventoryMovementOut, status_code=status.HTTP_201_CREATED)
def record_inventory_movement(
    movement: InventoryMovementCreate,
    recorded_by: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    return inventory_service.record_movement(db, movement, recorded_by=recorded_by)


@router.get("/item/{item_id}", response_model=List[InventoryMovementOut])
def get_item_movements(
    item_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return inventory_service.get_movements_for_item(db, item_id, skip=skip, limit=limit)
