from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.attendance import AttendanceCreate, AttendanceResponse, AttendanceMetricsResponse
from app.services import attendance_service

router = APIRouter()


@router.get("", response_model=List[AttendanceResponse])
def get_attendance(
    target_date: Optional[date] = Query(None),
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return attendance_service.get_attendance_records(db, target_date, search, status)


@router.get("/metrics", response_model=AttendanceMetricsResponse)
def get_attendance_metrics(
    target_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return attendance_service.get_attendance_metrics_summary(db, target_date)


@router.post("", response_model=AttendanceResponse, status_code=201)
def log_attendance(
    data: AttendanceCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return attendance_service.log_worker_attendance(db, data)
