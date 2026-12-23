from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class WorkerPerformancePeriod(BaseModel):
    start_date: date
    end_date: date
    timezone: str = "UTC"


class WorkerPerformanceSummary(BaseModel):
    total_assigned_tasks: int = 0
    completed_tasks: int = 0
    pending_tasks: int = 0
    remaining_tasks: int = 0
    in_progress_tasks: int = 0
    failed_tasks: int = 0
    task_completion_rate: Optional[float] = None


class WorkerAttendanceSummary(BaseModel):
    total_working_days: Optional[int] = None
    present_days: int = 0
    absent_days: int = 0
    leave_days: int = 0
    on_time_days: int = 0
    late_days: int = 0
    other_recorded_days: int = 0
    recorded_days: int = 0
    attendance_percentage: Optional[float] = None
    attendance_percentage_note: str


class WorkerPerformanceRow(BaseModel):
    worker_id: int
    worker_name: str
    block_id: Optional[int] = None
    supervisor_id: Optional[int] = None
    total_assigned_tasks: int = 0
    completed_tasks: int = 0
    pending_tasks: int = 0
    remaining_tasks: int = 0
    in_progress_tasks: int = 0
    failed_tasks: int = 0
    task_completion_rate: Optional[float] = None
    present_days: int = 0
    absent_days: int = 0
    leave_days: int = 0
    on_time_days: int = 0
    late_days: int = 0
    recorded_attendance_days: int = 0


class WorkerPerformanceTrendPoint(BaseModel):
    date: str
    assigned_tasks: int = 0
    completed_tasks: int = 0
    on_time_attendance: int = 0
    late_attendance: int = 0
    absent_attendance: int = 0


class WorkerBlockProductivity(BaseModel):
    block_id: int
    harvest_quantity_kg: float = 0


class WorkerPerformanceOption(BaseModel):
    worker_id: int
    worker_name: str
    block_id: Optional[int] = None


class WorkerBlockOption(BaseModel):
    block_id: int
    supervisor_id: Optional[int] = None


class WorkerSupervisorOption(BaseModel):
    supervisor_id: int
    supervisor_name: str


class WorkerPerformanceFilters(BaseModel):
    worker_id: Optional[int] = None
    block_id: Optional[int] = None
    supervisor_id: Optional[int] = None
    role_scope: str


class WorkerPerformanceAnalyticsResponse(BaseModel):
    period: WorkerPerformancePeriod
    summary: WorkerPerformanceSummary
    attendance: WorkerAttendanceSummary
    worker_performance: List[WorkerPerformanceRow] = Field(default_factory=list)
    attendance_trend: List[WorkerPerformanceTrendPoint] = Field(default_factory=list)
    block_productivity: List[WorkerBlockProductivity] = Field(default_factory=list)
    available_workers: List[WorkerPerformanceOption] = Field(default_factory=list)
    available_blocks: List[WorkerBlockOption] = Field(default_factory=list)
    available_supervisors: List[WorkerSupervisorOption] = Field(default_factory=list)
    filters: WorkerPerformanceFilters
    data_quality_notes: List[str] = Field(default_factory=list)
    worker_harvest_note: str
    team_comparison_note: str
