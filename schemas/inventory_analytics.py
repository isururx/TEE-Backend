from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class InventoryAnalyticsPeriod(BaseModel):
    start_date: date
    end_date: date
    timezone: str = "UTC"


class InventoryUnitQuantity(BaseModel):
    unit: str
    quantity: float


class InventoryItemConsumption(BaseModel):
    item_id: int
    item_name: str
    category: str
    quantity_consumed: float
    unit: str


class InventoryCategoryConsumption(BaseModel):
    category: str
    quantity_consumed: float
    unit: str


class InventoryTrendPoint(BaseModel):
    period: str
    movement_type: str
    unit: str
    quantity: float


class InventoryAnalyticsOverview(BaseModel):
    movement_count: int
    stock_in_movement_count: int = 0
    stock_out_movement_count: int = 0
    invalid_quantity_records_count: int = 0
    stock_consumed_by_unit: List[InventoryUnitQuantity] = Field(default_factory=list)
    stock_received_by_unit: List[InventoryUnitQuantity] = Field(default_factory=list)
    most_consumed_items: List[InventoryItemConsumption] = Field(default_factory=list)


class InventoryMovementRecord(BaseModel):
    movement_id: int
    item_id: int
    item_name: str
    movement_type: str
    quantity: float
    unit: str
    purpose: Optional[str] = None
    block_id: Optional[int] = None
    recorded_by_name: Optional[str] = None
    timestamp: datetime


class InventoryAnalyticsTrends(BaseModel):
    daily: List[InventoryTrendPoint] = Field(default_factory=list)
    weekly: List[InventoryTrendPoint] = Field(default_factory=list)
    monthly: List[InventoryTrendPoint] = Field(default_factory=list)


class InventoryAnalyticsItemOption(BaseModel):
    item_id: int
    item_name: str


class InventoryAnalyticsSupplierOption(BaseModel):
    supplier_id: int
    supplier_name: str


class InventoryConsumptionAnalyticsResponse(BaseModel):
    period: InventoryAnalyticsPeriod
    overview: InventoryAnalyticsOverview
    consumption_by_item: List[InventoryItemConsumption]
    consumption_by_category: List[InventoryCategoryConsumption]
    available_items: List[InventoryAnalyticsItemOption] = Field(default_factory=list)
    available_categories: List[str] = Field(default_factory=list)
    available_suppliers: List[InventoryAnalyticsSupplierOption] = Field(default_factory=list)
    recent_movements: List[InventoryMovementRecord] = Field(default_factory=list)
    trends: InventoryAnalyticsTrends
    cost_analytics_available: bool
    cost_analytics_note: str
    data_quality_notes: List[str] = Field(default_factory=list)
    filters: dict
