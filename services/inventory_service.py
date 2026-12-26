import logging
from sqlalchemy.orm import Session
from typing import List, Optional
from fastapi import HTTPException, status
from app.db.models.inventory_items import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.plantation_block import PlantationBlock
from app.db.models.supplier import Supplier
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemUpdate,
    InventoryMovementCreate,
)
from app.services.email_service import send_low_stock_alert

logger = logging.getLogger(__name__)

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

def _validate_supplier(db: Session, supplier_id: Optional[int]) -> None:
    """Validate that a provided supplier_id exists in the database."""
    if supplier_id is not None:
        supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
        if not supplier:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Supplier with ID {supplier_id} not found",
            )

def create_item(db: Session, item_data: InventoryItemCreate) -> InventoryItem:
    """Create a new inventory item after validating optional supplier_id."""
    _validate_supplier(db, item_data.supplier_id)
    new_item = InventoryItem(**item_data.model_dump())
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item

def update_item(db: Session, item_id: int, item_data: InventoryItemUpdate) -> InventoryItem:
    """Update an existing inventory item's details."""
    item = get_item_by_id(db, item_id)
    update_data = item_data.model_dump(exclude_unset=True, exclude_none=True)

    if "supplier_id" in update_data:
        _validate_supplier(db, update_data["supplier_id"])

    for field, value in update_data.items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)
    return item

def delete_item(db: Session, item_id: int) -> None:
    """Delete an inventory item by ID, raising 404 if not found or 400 if movements exist."""
    item = get_item_by_id(db, item_id)
    linked_movement = db.query(InventoryMovement).filter(InventoryMovement.item_id == item_id).first()
    if linked_movement:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete inventory item because it has recorded stock movements",
        )
    db.delete(item)
    db.commit()
    return None

def get_low_stock_items(db: Session) -> List[InventoryItem]:
    """Retrieve all inventory items whose quantity is at or below their minimum threshold."""
    return (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity <= InventoryItem.min_threshold)
        .order_by(InventoryItem.quantity.asc(), InventoryItem.id.asc())
        .all()
    )

def get_all_movements(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    movement_type: Optional[str] = None,
) -> List[InventoryMovement]:
    """Retrieve all inventory movements ordered by most recent first."""
    query = db.query(InventoryMovement)
    if movement_type:
        query = query.filter(InventoryMovement.movement_type == movement_type.upper())
    return (
        query.order_by(InventoryMovement.timestamp.desc(), InventoryMovement.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

def get_movements_for_item(
    db: Session,
    item_id: int,
    skip: int = 0,
    limit: int = 100,
) -> List[InventoryMovement]:
    """Retrieve stock movement history for a specific inventory item."""
    get_item_by_id(db, item_id)
    return (
        db.query(InventoryMovement)
        .filter(InventoryMovement.item_id == item_id)
        .order_by(InventoryMovement.timestamp.desc(), InventoryMovement.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

def record_movement(
    db: Session,
    movement_data: InventoryMovementCreate,
    recorded_by: Optional[int] = None,
) -> InventoryMovement:
    """Record a stock movement (IN or OUT) and update item quantity atomically within a DB transaction."""
    movement_type = movement_data.movement_type.strip().upper()
    if movement_type not in ("IN", "OUT"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="movement_type must be either 'IN' or 'OUT'",
        )

    if movement_data.quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Movement quantity must be greater than zero",
        )

    try:
        item = (
            db.query(InventoryItem)
            .filter(InventoryItem.id == movement_data.item_id)
            .with_for_update()
            .first()
        )
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Inventory item with ID {movement_data.item_id} not found",
            )

        available_qty = item.quantity if item.quantity is not None else 0.0
        if movement_type == "OUT" and available_qty < movement_data.quantity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient stock for '{item.name}'. "
                    f"Available: {available_qty} {item.unit}, requested: {movement_data.quantity} {item.unit}"
                ),
            )

        if movement_data.block_id is not None:
            block = db.query(PlantationBlock).filter(PlantationBlock.id == movement_data.block_id).first()
            if not block:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Plantation block with ID {movement_data.block_id} not found",
                )

        new_movement = InventoryMovement(
            item_id=item.id,
            movement_type=movement_type,
            quantity=movement_data.quantity,
            purpose=movement_data.purpose,
            block_id=movement_data.block_id,
            recorded_by=recorded_by,
        )

        if movement_type == "IN":
            item.quantity = available_qty + movement_data.quantity
        else:
            item.quantity = available_qty - movement_data.quantity

        db.add(new_movement)
        db.commit()
        db.refresh(new_movement)
        db.refresh(item)
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to record stock movement: {exc}",
        )

    if movement_type == "OUT" and item.quantity <= item.min_threshold:
        try:
            send_low_stock_alert(item)
        except Exception as exc:
            logger.warning("Failed to dispatch low stock alert for item %s: %s", item.id, exc)

    return new_movement


