from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field


class YieldPeriod(BaseModel):
    start_date: date
    end_date: date
    timezone: str = "UTC"


class YieldBlockRow(BaseModel):
    block_id: int
    harvested_quantity_kg: float
    block_area: Optional[float] = None
    area_unit: Optional[str] = None
    yield_per_hectare: Optional[float] = None


class YieldTrendPoint(BaseModel):
    period: str
    harvested_quantity_kg: float


class YieldPeriodComparison(BaseModel):
    current_quantity_kg: float
    previous_quantity_kg: float
    change_percent: Optional[float] = None


class YieldProductivityResponse(BaseModel):
    period: YieldPeriod
    total_harvested_quantity_kg: float
    invalid_quantity_records_count: int = 0
    previous_period: YieldPeriodComparison
    block_yields: List[YieldBlockRow]
    available_blocks: List[int] = Field(default_factory=list)
    highest_producing_block: Optional[YieldBlockRow] = None
    lowest_producing_block: Optional[YieldBlockRow] = None
    daily_trend: List[YieldTrendPoint]
    weekly_trend: List[YieldTrendPoint]
    monthly_trend: List[YieldTrendPoint]
    worker_productivity_available: bool = False
    worker_productivity_note: str
    filters: dict
