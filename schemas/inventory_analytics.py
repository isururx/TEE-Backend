from datetime import date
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


class InventoryAnalyticsTrends(BaseModel):
    daily: List[InventoryTrendPoint] = Field(default_factory=list)
    weekly: List[InventoryTrendPoint] = Field(default_factory=list)
    monthly: List[InventoryTrendPoint] = Field(default_factory=list)


class InventoryConsumptionAnalyticsResponse(BaseModel):
    period: InventoryAnalyticsPeriod
    overview: InventoryAnalyticsOverview
    consumption_by_item: List[InventoryItemConsumption]
    consumption_by_category: List[InventoryCategoryConsumption]
    trends: InventoryAnalyticsTrends
    cost_analytics_available: bool
    cost_analytics_note: str
    data_quality_notes: List[str] = Field(default_factory=list)
    filters: dict
