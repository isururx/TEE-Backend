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


