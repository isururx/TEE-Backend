from sqlalchemy.orm import Session
from typing import List, Optional
from fastapi import HTTPException, status
from app.db.models.supplier import Supplier
from app.db.models.inventory_items import InventoryItem
from app.schemas.supplier import SupplierCreate, SupplierUpdate

# Initialize supplier service file (Step 14)

def get_all_suppliers(db: Session, skip: int = 0, limit: int = 100) -> List[Supplier]:
    """Retrieve all suppliers with optional pagination."""
    return db.query(Supplier).offset(skip).limit(limit).all()

def get_supplier_by_id(db: Session, supplier_id: int) -> Supplier:
    """Retrieve a supplier by ID, raising 404 if not found."""
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Supplier with ID {supplier_id} not found"
        )
    return supplier

def get_supplier_by_email(db: Session, email: str) -> Optional[Supplier]:
    """Retrieve a supplier by email (useful for duplicate checks)."""
    return db.query(Supplier).filter(Supplier.email == email).first()

def create_supplier(db: Session, supplier_data: SupplierCreate) -> Supplier:
    """Create a new supplier after checking for duplicate email."""
    existing_supplier = get_supplier_by_email(db, supplier_data.email)
    if existing_supplier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Supplier with email '{supplier_data.email}' already exists"
        )
    new_supplier = Supplier(**supplier_data.model_dump(exclude_none=True))
    db.add(new_supplier)
    db.commit()
    db.refresh(new_supplier)
    return new_supplier

def update_supplier(db: Session, supplier_id: int, supplier_data: SupplierUpdate) -> Supplier:
    """Update an existing supplier's details."""
    supplier = get_supplier_by_id(db, supplier_id)
    update_data = supplier_data.model_dump(exclude_unset=True, exclude_none=True)

    if "email" in update_data and update_data["email"] != supplier.email:
        existing_supplier = get_supplier_by_email(db, update_data["email"])
        if existing_supplier and existing_supplier.id != supplier_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Supplier with email '{update_data['email']}' already exists"
            )

    for field, value in update_data.items():
        setattr(supplier, field, value)

    db.commit()
    db.refresh(supplier)
    return supplier

def delete_supplier(db: Session, supplier_id: int) -> None:
    """Delete a supplier by ID, raising 404 if not found or 400 if linked to inventory."""
    supplier = get_supplier_by_id(db, supplier_id)
    linked_item = db.query(InventoryItem).filter(InventoryItem.supplier_id == supplier_id).first()
    if linked_item:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete supplier because it is linked to existing inventory items"
        )
    db.delete(supplier)
    db.commit()
    return None
