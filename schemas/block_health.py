from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class BlockHealthDetection(BaseModel):
    detection_id: int
    disease_name: str
    detected_at: datetime
    confidence_score: float
    is_healthy: bool


class BlockHealthHarvest(BaseModel):
    record_id: int
    harvest_date: date
    quantity_kg: Optional[float] = None
    status: Optional[str] = None


class BlockHealthActivity(BaseModel):
    activity_id: int
    title: str
    operator: Optional[str] = None
    timestamp: Optional[datetime] = None


class BlockHealthWorkerCoverage(BaseModel):
    total_assigned_workers: int = 0
    active_assigned_workers: int = 0
    low_coverage: bool = False
    threshold: int = 2


class PlantationBlockHealthItem(BaseModel):
    block_id: int
    area: float
    tea_variety: Optional[str] = None
    supervisor_id: Optional[int] = None
    supervisor_name: str
    health_status: str
    health_status_reason: str
    recent_detection_count: int = 0
    selected_detection_count: int = 0
    latest_detection: Optional[BlockHealthDetection] = None
    recent_detections: List[BlockHealthDetection] = Field(default_factory=list)
    worker_coverage: BlockHealthWorkerCoverage
    recent_harvests: List[BlockHealthHarvest] = Field(default_factory=list)
    recent_activities: List[BlockHealthActivity] = Field(default_factory=list)


class PlantationBlockHealthResponse(BaseModel):
    generated_at: datetime
    lookback_days: int
    detection_window_start: date
    detection_window_end: date
    selected_date_start: date
    selected_date_end: date
    map_type: str = "non_geographic_block_overview"
    geographic_map_available: bool = False
    geographic_map_note: str
    low_worker_coverage_threshold: int = 2
    total_blocks: int = 0
    total_unassigned_workers: Optional[int] = None
    blocks: List[PlantationBlockHealthItem] = Field(default_factory=list)
    health_status_rules: List[str] = Field(default_factory=list)
    data_quality_notes: List[str] = Field(default_factory=list)
