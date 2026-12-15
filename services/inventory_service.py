from sqlalchemy.orm import Session
from typing import List, Optional
from fastapi import HTTPException, status
from app.db.models.inventory_items import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.supplier import Supplier
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemUpdate,
    InventoryMovementCreate,
)

def get_all_items(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    category: Optional[str] = None,
    search: Optional[str] = None,
) -> List[InventoryItem]:
    """Retrieve all inventory items with optional filtering and pagination."""
    query = db.query(InventoryItem)
    if category:
        query = query.filter(InventoryItem.category == category)
    if search:
        search_pat = f"%{search.strip()}%"
        query = query.filter(
            (InventoryItem.name.ilike(search_pat)) |
            (InventoryItem.category.ilike(search_pat))
        )
    return query.order_by(InventoryItem.id.asc()).offset(skip).limit(limit).all()

def get_item_by_id(db: Session, item_id: int) -> InventoryItem:
    """Retrieve an inventory item by ID, raising 404 if not found."""
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inventory item with ID {item_id} not found",
        )
    return item

def create_item(db: Session, item_data: InventoryItemCreate) -> InventoryItem:
    """Create a new inventory item after validating optional supplier_id."""
    if item_data.supplier_id is not None:
        supplier = db.query(Supplier).filter(Supplier.id == item_data.supplier_id).first()
        if not supplier:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Supplier with ID {item_data.supplier_id} not found",
            )
    new_item = InventoryItem(**item_data.model_dump())
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item


