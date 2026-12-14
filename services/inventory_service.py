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


