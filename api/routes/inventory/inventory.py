from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies.auth import MANAGEMENT_ROLES, OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.inventory_items import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.supplier import Supplier
from app.db.models.user import User

inventory_router = APIRouter()
suppliers_router = APIRouter()


class InventoryItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category: Optional[str] = "General"
    quantity: float = Field(default=0.0, ge=0.0)
    unit: Optional[str] = "units"
    min_threshold: float = Field(default=10.0, ge=0.0)
    supplier_id: Optional[int] = None


class InventoryMovementCreate(BaseModel):
    item_id: int
    movement_type: str = Field(pattern="^(IN|OUT)$")
    quantity: float = Field(gt=0)
    purpose: Optional[str] = ""
    block_id: Optional[int] = None


class SupplierPayload(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    contact_name: Optional[str] = ""
    phone_num: str = Field(min_length=1, max_length=50)
    email: str = Field(min_length=1, max_length=254)
    location: Optional[str] = ""
    categories: Optional[str] = "GENERAL"
    status: Optional[str] = "Active"


def _item_status(item: InventoryItem) -> str:
    threshold = float(item.min_threshold or 0)
    qty = float(item.quantity or 0)
    if qty <= max(1.0, threshold / 2):
        return "Critical"
    if qty <= threshold:
        return "Low Stock"
    return "In Stock"


def _serialize_item(item: InventoryItem) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "category": item.category or "General",
        "quantity": item.quantity,
        "unit": item.unit or "units",
        "min_threshold": item.min_threshold,
        "supplier_id": item.supplier_id,
        "status": _item_status(item),
    }


def _serialize_supplier(supplier: Supplier) -> dict:
    categories = [
        cat.strip().upper()
        for cat in (supplier.categories or "").split(",")
        if cat.strip()
    ] or ["GENERAL"]
    return {
        "id": supplier.id,
        "name": supplier.name,
        "contact_name": supplier.contact_name or "",
        "phone_num": supplier.phone_num,
        "email": supplier.email,
        "location": supplier.location or "",
        "categories": categories,
        "status": supplier.status or "Active",
        "created_at": supplier.created_at.strftime("%Y-%m-%d") if supplier.created_at else "",
    }


@inventory_router.get("")
def list_inventory_items(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    query = db.query(InventoryItem)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            (InventoryItem.name.ilike(pat))
            | (InventoryItem.category.ilike(pat))
        )
    items = query.order_by(InventoryItem.name.asc()).all()
    return [_serialize_item(item) for item in items]


@inventory_router.post("/items", status_code=201)
def create_inventory_item(
    data: InventoryItemCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    item = InventoryItem(
        name=data.name.strip(),
        category=(data.category or "General").strip(),
        quantity=float(data.quantity),
        unit=(data.unit or "units").strip(),
        min_threshold=float(data.min_threshold),
        supplier_id=data.supplier_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@inventory_router.get("/movements")
def list_inventory_movements(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    rows = (
        db.query(InventoryMovement)
        .order_by(InventoryMovement.timestamp.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": row.id,
            "item_id": row.item_id,
            "item_name": row.item.name if row.item else f"Item #{row.item_id}",
            "movement_type": row.movement_type,
            "quantity": row.quantity,
            "purpose": row.purpose or "",
            "block_id": row.block_id,
            "recorded_by": row.user.name if row.user else "System",
            "timestamp": row.timestamp.strftime("%Y-%m-%d %H:%M") if row.timestamp else "",
        }
        for row in rows
    ]


@inventory_router.post("/movements", status_code=201)
def record_inventory_movement(
    data: InventoryMovementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == data.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")

    delta = float(data.quantity)
    if delta <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than 0")

    if data.movement_type == "OUT":
        if float(item.quantity) < delta:
            raise HTTPException(status_code=400, detail="Insufficient stock for Stock Out")
        item.quantity = float(item.quantity) - delta
    else:
        item.quantity = float(item.quantity) + delta

    movement = InventoryMovement(
        item_id=item.id,
        movement_type=data.movement_type,
        quantity=delta,
        purpose=(data.purpose or "").strip(),
        block_id=data.block_id,
        recorded_by=current_user.id,
        timestamp=datetime.utcnow(),
    )
    db.add(movement)
    db.commit()
    db.refresh(item)
    db.refresh(movement)
    return {
        "movement": {
            "id": movement.id,
            "item_id": movement.item_id,
            "item_name": item.name,
            "movement_type": movement.movement_type,
            "quantity": movement.quantity,
            "purpose": movement.purpose or "",
            "recorded_by": current_user.name,
            "timestamp": movement.timestamp.strftime("%Y-%m-%d %H:%M"),
        },
        "item": _serialize_item(item),
    }


@suppliers_router.get("")
def list_suppliers(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    rows = db.query(Supplier).order_by(Supplier.id.asc()).all()
    return [_serialize_supplier(row) for row in rows]


@suppliers_router.post("", status_code=201)
def create_supplier(
    data: SupplierPayload,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    supplier = Supplier(
        name=data.name.strip(),
        contact_name=(data.contact_name or "").strip() or None,
        phone_num=data.phone_num.strip(),
        email=data.email.strip(),
        location=(data.location or "").strip() or None,
        categories=(data.categories or "GENERAL").strip(),
        status=(data.status or "Active").strip(),
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return _serialize_supplier(supplier)


@suppliers_router.put("/{supplier_id}")
def update_supplier(
    supplier_id: int,
    data: SupplierPayload,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    supplier.name = data.name.strip()
    supplier.contact_name = (data.contact_name or "").strip() or None
    supplier.phone_num = data.phone_num.strip()
    supplier.email = data.email.strip()
    supplier.location = (data.location or "").strip() or None
    supplier.categories = (data.categories or "GENERAL").strip()
    supplier.status = (data.status or supplier.status or "Active").strip()
    db.commit()
    db.refresh(supplier)
    return _serialize_supplier(supplier)


@suppliers_router.delete("/{supplier_id}", status_code=204)
def delete_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    db.delete(supplier)
    db.commit()
