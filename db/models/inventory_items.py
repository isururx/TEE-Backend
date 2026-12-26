from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.db.database import Base


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    category = Column(String(100), nullable=True, default="General")
    quantity = Column(Float, nullable=False, default=0.0)
    unit = Column(String(50), nullable=True, default="units")
    min_threshold = Column(Float, nullable=False, default=10.0)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=True)

    # Relationships
    movements = relationship("InventoryMovement", back_populates="item", cascade="all, delete-orphan")
    supplier = relationship("Supplier", foreign_keys=[supplier_id])
