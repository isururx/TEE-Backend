from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel


class OverviewBlockOption(BaseModel):
    id: int
    label: str
    area: float


class OverviewPeriod(BaseModel):
    start_date: date
    end_date: date
    timezone: str = "UTC"


class OverviewPeriodMetric(BaseModel):
    current: float = 0.0
    previous: float = 0.0
    change_percent: Optional[float] = None
    change_percentage_points: Optional[float] = None


class OverviewPeriodComparison(BaseModel):
    disease_detections: OverviewPeriodMetric
    harvested_kg: OverviewPeriodMetric
    task_completion_rate: Optional[OverviewPeriodMetric] = None


class OverviewInventoryAlertItem(BaseModel):
    item_id: int
    name: str
    quantity: float
    unit: str
    minimum_threshold: float
    severity: str


class OverviewWorkerSummary(BaseModel):
    worker_id: int
    name: str
    block_id: Optional[int] = None
    status: str


class OverviewTaskCompletion(BaseModel):
    total: int = 0
    completed: int = 0
    pending: int = 0
    in_progress: int = 0
    other: int = 0
    completion_rate: float = 0.0


class OverviewEstateHealth(BaseModel):
    detection_events: int = 0
    diseased_detections: int = 0
    healthy_detections: int = 0
    note: str = "Historical detection counts only; this is not a predictive health score."


class OverviewActivity(BaseModel):
    id: str
    source: str
    action: str
    details: Optional[str] = None
    actor: Optional[str] = None
    block_id: Optional[int] = None
    timestamp: Optional[datetime] = None


class OverviewResponse(BaseModel):
    period: OverviewPeriod
    role_scope: str
    total_active_workers: int = 0
    disease_detections_this_period: int = 0
    inventory_alerts: Optional[int] = None
    inventory_out_of_stock_count: Optional[int] = None
    inventory_low_stock_count: Optional[int] = None
    inventory_alert_items: Optional[List[OverviewInventoryAlertItem]] = None
    total_blocks: int = 0
    total_harvest_kg: float = 0.0
    task_completion: OverviewTaskCompletion
    estate_health_summary: OverviewEstateHealth
    recent_activity: List[OverviewActivity] = []
    available_blocks: List[OverviewBlockOption] = []
    supervised_workers: List[OverviewWorkerSummary] = []
    period_comparison: Optional[OverviewPeriodComparison] = None
