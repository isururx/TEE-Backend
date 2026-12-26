from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.dependencies.auth import ALL_STAFF_ROLES, MANAGEMENT_ROLES, require_roles
from app.db.database import get_db
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemUpdate,
    InventoryItemOut,
)
from app.services import inventory_service

router = APIRouter()

can_view = [Depends(require_roles(ALL_STAFF_ROLES))]
can_manage = [Depends(require_roles(MANAGEMENT_ROLES))]


@router.post("", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED, dependencies=can_manage)
def create_inventory_item(item: InventoryItemCreate, db: Session = Depends(get_db)):
    return inventory_service.create_item(db, item)


@router.get("", response_model=List[InventoryItemOut], dependencies=can_view)
def list_inventory_items(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    return inventory_service.get_all_items(
        db, skip=skip, limit=limit, category=category, search=search
    )


@router.get("/alerts/low-stock", response_model=List[InventoryItemOut], dependencies=can_view)
def get_low_stock_alerts(db: Session = Depends(get_db)):
    return inventory_service.get_low_stock_items(db)


@router.get("/{item_id}", response_model=InventoryItemOut, dependencies=can_view)
def get_inventory_item(item_id: int, db: Session = Depends(get_db)):
    return inventory_service.get_item_by_id(db, item_id)


@router.put("/{item_id}", response_model=InventoryItemOut, dependencies=can_manage)
def update_inventory_item(
    item_id: int,
    item: InventoryItemUpdate,
    db: Session = Depends(get_db),
):
    return inventory_service.update_item(db, item_id, item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=can_manage)
def delete_inventory_item(item_id: int, db: Session = Depends(get_db)):
    inventory_service.delete_item(db, item_id)
    return None