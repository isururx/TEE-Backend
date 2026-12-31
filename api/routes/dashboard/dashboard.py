from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    OPERATIONS_ROLES,
    get_current_user,
    require_roles,
    require_self_or_roles,
)
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.dashboard import SupplierCreate
from app.services import dashboard_service

router = APIRouter()


@router.get("/admin")
def get_admin_dashboard(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    """Return live metrics and recent activity logs for AdminDashboard."""
    return dashboard_service.get_admin_dashboard_data(db)


@router.get("/operations")
def get_operations_dashboard(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    """Return estate-wide operations data for admins and estate managers."""
    return dashboard_service.get_operations_dashboard_data(db)


@router.get("/supervisor")
def get_supervisor_dashboard(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    """Return block-scoped operational data strictly for the supervisor's assigned blocks."""
    return dashboard_service.get_supervisor_dashboard_data(db, current_user, start_date, end_date)


@router.get("/worker/{worker_id}")
def get_worker_dashboard_summary(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return today's attendance/shift summary for a worker."""
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    return dashboard_service.get_worker_dashboard_summary_data(db, worker_id)


@router.post("/suppliers")
def create_dashboard_supplier(
    data: SupplierCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return dashboard_service.create_supplier(db, data)


@router.delete("/suppliers/{supplier_id}")
def delete_dashboard_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return dashboard_service.delete_supplier(db, supplier_id)


@router.delete("/disease-history/{block_id}")
def clear_block_disease_history(
    block_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return dashboard_service.clear_disease_history(db, block_id)
