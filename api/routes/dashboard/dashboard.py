from datetime import date, datetime, time, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    OPERATIONS_ROLES,
    get_current_user,
    normalize_role,
    require_roles,
    require_self_or_roles,
)
from app.db.database import get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.attendance import Attendance
from app.db.models.block_activity_log import BlockActivityLog
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.inventory_items import InventoryItem
from app.db.models.plantation_block import PlantationBlock
from app.db.models.supplier import Supplier
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker

router = APIRouter()


class SupplierCreate(BaseModel):
    name: str
    category: Optional[str] = "General Supplies"
    contact: Optional[str] = "N/A"
    email: Optional[str] = ""


_COMPLETED_STATUSES = {"FINISHED", "COMPLETED"}
_PENDING_STATUSES = {"QUEUED", "PENDING"}
_IN_PROGRESS_STATUSES = {"IN PROGRESS", "IN_PROGRESS", "ONGOING"}


def _build_task_summary_and_list(all_task_meta, tasks_rows, now_utc: datetime):
    """Compute status/overdue summary counts and format recent tasks."""
    task_summary = {
        "total": len(all_task_meta),
        "pending": 0,
        "in_progress": 0,
        "completed": 0,
        "overdue": 0,
    }
    for task_status, task_deadline in all_task_meta:
        normalized = (task_status or "").strip().upper()
        if normalized in _COMPLETED_STATUSES:
            task_summary["completed"] += 1
        else:
            if normalized in _PENDING_STATUSES:
                task_summary["pending"] += 1
            elif normalized in _IN_PROGRESS_STATUSES:
                task_summary["in_progress"] += 1
            if task_deadline is not None and task_deadline < now_utc:
                task_summary["overdue"] += 1

    assigned_tasks = []
    for t in tasks_rows:
        assignee_names = ", ".join(w.name for w in t.workers) if t.workers else "Unassigned"
        normalized_status = (t.status or "").strip().upper()
        is_overdue = bool(
            t.deadline is not None
            and t.deadline < now_utc
            and normalized_status not in _COMPLETED_STATUSES
        )
        assigned_tasks.append(
            {
                "id": f"TSK-{t.id}",
                "raw_id": t.id,
                "title": t.description,
                "assignee": assignee_names,
                "role": "Worker",
                "block_id": t.plantation_block_id,
                "block": f"Block {t.plantation_block_id}" if t.plantation_block_id else "Unassigned",
                "progress": _task_progress(t.status),
                "priority": (t.priority or "MEDIUM").capitalize(),
                "status": t.status,
                "deadline": t.deadline.isoformat() if t.deadline else None,
                "is_overdue": is_overdue,
            }
        )

    return task_summary, assigned_tasks


def _task_progress(status: Optional[str]) -> int:
    normalized = (status or "").upper()
    if normalized in ("FINISHED", "COMPLETED"):
        return 100
    if normalized in ("IN PROGRESS", "IN_PROGRESS", "ONGOING"):
        return 50
    return 0


@router.get("/admin")
def get_admin_dashboard(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    """Return live metrics and recent activity logs for AdminDashboard."""
    active_users = db.query(func.count(User.id)).filter(User.status == "active").scalar() or 0
    total_users = db.query(func.count(User.id)).scalar() or 0
    estate_managers = (
        db.query(func.count(User.id))
        .filter(User.status == "active", User.role.ilike("%manager%"))
        .scalar()
        or 0
    )
    supervisors = (
        db.query(func.count(User.id))
        .filter(User.status == "active", User.role.ilike("%supervisor%"))
        .scalar()
        or 0
    )
    field_workers = (
        db.query(func.count(User.id))
        .filter(User.status == "active", User.role.ilike("%worker%"))
        .scalar()
        or 0
    )
    pending_approvals = (
        db.query(func.count(User.id))
        .filter(User.status == "pending")
        .scalar()
        or 0
    )
    pending_user_rows = (
        db.query(User)
        .filter(User.status == "pending")
        .order_by(User.id.desc())
        .limit(10)
        .all()
    )
    pending_users = [
        {
            "id": u.id,
            "name": u.name,
            "full_name": " ".join(
                part for part in [u.first_name or "", u.last_name or ""] if part
            )
            or u.name,
            "email": u.email,
            "role": u.role,
            "phone_num": u.phone_num,
        }
        for u in pending_user_rows
    ]
    total_blocks = db.query(func.count(PlantationBlock.id)).scalar() or 0

    logs = (
        db.query(ActivityLog)
        .order_by(ActivityLog.timestamp.desc())
        .limit(10)
        .all()
    )
    recent_logs = [
        {
            "id": log.id,
            "user": log.user.name if log.user else "System",
            "role": log.user.role if log.user else "System",
            "action": log.action,
            "details": log.details,
            "time": log.timestamp.strftime("%Y-%m-%d %H:%M") if log.timestamp else "",
        }
        for log in logs
    ]

    return {
        "active_users": active_users,
        "total_users": total_users,
        "estate_managers": estate_managers,
        "supervisors": supervisors,
        "field_workers": field_workers,
        "pending_approvals": pending_approvals,
        "pending_users": pending_users,
        "total_blocks": total_blocks,
        "recent_logs": recent_logs,
    }


@router.get("/operations")
def get_operations_dashboard(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    """Return estate-wide operations data for admins, managers and supervisors."""
    workers_rows = (
        db.query(Worker, User.status)
        .join(User, User.id == Worker.id)
        .order_by(Worker.id.asc())
        .all()
    )
    workers = [
        {
            "id": f"W{worker.id:03d}",
            "raw_id": worker.id,
            "name": worker.name,
            "role": "Field Worker",
            "block": f"Block {worker.assigned_block}" if worker.assigned_block else "Unassigned",
            "status": (user_status or "unknown").capitalize(),
        }
        for worker, user_status in workers_rows
    ]

    supervisors_rows = (
        db.query(User)
        .filter(User.status == "active", User.role.ilike("%supervisor%"))
        .order_by(User.id.asc())
        .all()
    )
    supervisors = [{"id": u.id, "name": u.name} for u in supervisors_rows]

    blocks_rows = db.query(PlantationBlock).order_by(PlantationBlock.id.asc()).all()
    blocks = [{"id": b.id, "label": f"Block {b.id}"} for b in blocks_rows]

    suppliers_rows = db.query(Supplier).order_by(Supplier.id.asc()).all()
    suppliers = [
        {
            "id": s.id,
            "name": s.name,
            "category": s.categories or "General Supplies",
            "contact": s.phone_num or "N/A",
        }
        for s in suppliers_rows
    ]

    low_stock_rows = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity <= InventoryItem.min_threshold)
        .order_by(InventoryItem.quantity.asc())
        .all()
    )
    low_stock_items = [
        {
            "id": item.id,
            "item": item.name,
            "quantity": f"{item.quantity:g} {item.unit or ''}".strip(),
            "threshold": f"{item.min_threshold:g} {item.unit or ''}".strip(),
            "level": "Critical" if item.quantity <= max(1.0, item.min_threshold / 2) else "Warning",
            "statusClass": "badge-danger" if item.quantity <= max(1.0, item.min_threshold / 2) else "badge-warning",
        }
        for item in low_stock_rows
    ]

    now_utc = datetime.utcnow()
    all_task_meta = db.query(Task.status, Task.deadline).all()
    tasks_rows = db.query(Task).order_by(Task.created_at.desc()).limit(20).all()
    task_summary, assigned_tasks = _build_task_summary_and_list(all_task_meta, tasks_rows, now_utc)

    total_workers = len(workers_rows)
    present_today = (
        db.query(func.count(func.distinct(Attendance.worker_id)))
        .filter(Attendance.Date == date.today())
        .scalar()
        or 0
    )
    absent_today = max(0, total_workers - present_today)
    attendance_pct = round((present_today / total_workers) * 100) if total_workers > 0 else 0

    return {
        "workers": workers,
        "supervisors": supervisors,
        "blocks": blocks,
        "suppliers": suppliers,
        "low_stock_items": low_stock_items,
        "assigned_tasks": assigned_tasks,
        "attendance_percentage": attendance_pct,
        "present_today": present_today,
        "absent_today": absent_today,
        "total_workers": total_workers,
        "task_summary": task_summary,
    }


@router.get("/supervisor")
def get_supervisor_dashboard(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    """Return block-scoped operational data strictly for the supervisor's assigned blocks."""
    today = date.today()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))
    if resolved_start > resolved_end:
        raise HTTPException(status_code=422, detail="Start date must be on or before end date.")

    role = normalize_role(current_user.role)
    blocks_query = db.query(PlantationBlock).order_by(PlantationBlock.id.asc())
    if role == "supervisor":
        blocks_query = blocks_query.filter(PlantationBlock.supervisor_id == current_user.id)
    assigned_block_rows = blocks_query.all()
    scoped_block_ids = [b.id for b in assigned_block_rows]

    today_attendance_map = {}
    workers_rows = []
    if scoped_block_ids:
        workers_rows = (
            db.query(Worker, User.status)
            .join(User, User.id == Worker.id)
            .filter(Worker.assigned_block.in_(scoped_block_ids))
            .order_by(Worker.name.asc(), Worker.id.asc())
            .all()
        )
        worker_ids = [w.id for w, _ in workers_rows]
        if worker_ids:
            att_rows = (
                db.query(Attendance)
                .filter(Attendance.worker_id.in_(worker_ids), Attendance.Date == today)
                .order_by(Attendance.id.asc())
                .all()
            )
            for att in att_rows:
                today_attendance_map[att.worker_id] = att

    worker_count_by_block = {}
    workers = []
    present_today = 0
    absent_today = 0
    unmarked_today = 0
    for worker, user_status in workers_rows:
        if worker.assigned_block is not None:
            worker_count_by_block[worker.assigned_block] = worker_count_by_block.get(worker.assigned_block, 0) + 1

        att = today_attendance_map.get(worker.id)
        if att is None:
            today_status = "Unmarked"
            check_in_time = None
            unmarked_today += 1
        else:
            raw_att = (att.status or "Present").strip().lower()
            if raw_att in {"absent", "leave", "off", "on leave"}:
                today_status = "Absent" if raw_att == "absent" else att.status.capitalize()
                absent_today += 1
            else:
                today_status = "Present"
                present_today += 1
            check_in_time = att.check_in_time.strftime("%I:%M %p") if att.check_in_time else None

        workers.append(
            {
                "id": f"W{worker.id:03d}",
                "raw_id": worker.id,
                "name": worker.name,
                "role": "Field Worker",
                "block_id": worker.assigned_block,
                "block": f"Block {worker.assigned_block}" if worker.assigned_block else "Unassigned",
                "status": (user_status or "unknown").capitalize(),
                "attendance_status": today_status,
                "check_in_time": check_in_time,
            }
        )

    total_workers = len(workers_rows)
    attendance_pct = round((present_today / total_workers) * 100) if total_workers > 0 else 0

    now_utc = datetime.utcnow()
    start_at = datetime.combine(resolved_start, time.min)
    end_exclusive = datetime.combine(resolved_end + timedelta(days=1), time.min)

    # Block-scoped tasks
    all_task_meta = []
    tasks_rows = []
    if scoped_block_ids:
        all_task_meta = (
            db.query(Task.status, Task.deadline)
            .filter(Task.plantation_block_id.in_(scoped_block_ids))
            .all()
        )
        tasks_rows = (
            db.query(Task)
            .filter(Task.plantation_block_id.in_(scoped_block_ids))
            .order_by(Task.created_at.desc())
            .limit(20)
            .all()
        )
    task_summary, assigned_tasks = _build_task_summary_and_list(all_task_meta, tasks_rows, now_utc)

    # Block-scoped disease alerts within the selected date range
    disease_alerts = []
    disease_count_by_block = {}
    if scoped_block_ids:
        detection_rows = (
            db.query(DiseaseDetection, Disease.name)
            .join(Disease, Disease.id == DiseaseDetection.disease_id)
            .filter(
                DiseaseDetection.block_id.in_(scoped_block_ids),
                DiseaseDetection.timestamp >= start_at,
                DiseaseDetection.timestamp < end_exclusive,
            )
            .order_by(DiseaseDetection.timestamp.desc())
            .limit(30)
            .all()
        )
        for det, disease_name in detection_rows:
            is_healthy = "healthy" in (disease_name or "").lower()
            if not is_healthy:
                disease_count_by_block[det.block_id] = disease_count_by_block.get(det.block_id, 0) + 1
                disease_alerts.append(
                    {
                        "id": det.id,
                        "block_id": det.block_id,
                        "block_label": f"Block {det.block_id}",
                        "disease_name": disease_name,
                        "confidence_score": round(float(det.confidence_score or 0), 2),
                        "timestamp": det.timestamp.isoformat() if det.timestamp else None,
                    }
                )

    assigned_blocks = [
        {
            "id": b.id,
            "label": f"Block {b.id}",
            "area": float(b.area or 0),
            "tea_variety": b.tea_variety or "Unspecified",
            "plant_date": b.plant_date.isoformat() if b.plant_date else None,
            "worker_count": worker_count_by_block.get(b.id, 0),
            "disease_alert_count": disease_count_by_block.get(b.id, 0),
            "health_status": (
                "Attention Needed"
                if disease_count_by_block.get(b.id, 0) > 0
                else ("Low Coverage" if worker_count_by_block.get(b.id, 0) < 2 else "Healthy")
            ),
        }
        for b in assigned_block_rows
    ]

    # Block-scoped recent activities
    recent_activities = []
    if scoped_block_ids:
        activity_rows = (
            db.query(BlockActivityLog)
            .filter(
                BlockActivityLog.block_id.in_(scoped_block_ids),
                BlockActivityLog.timestamp >= start_at,
                BlockActivityLog.timestamp < end_exclusive,
            )
            .order_by(BlockActivityLog.timestamp.desc())
            .limit(12)
            .all()
        )
        for act in activity_rows:
            recent_activities.append(
                {
                    "id": f"block-activity-{act.id}",
                    "block_id": act.block_id,
                    "block_label": f"Block {act.block_id}",
                    "title": act.title,
                    "operator": act.operator or "System",
                    "timestamp": act.timestamp.isoformat() if act.timestamp else None,
                }
            )

    # Read-only stock alerts (essential field supplies visibility, no supplier management)
    low_stock_rows = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity <= InventoryItem.min_threshold)
        .order_by(InventoryItem.quantity.asc(), InventoryItem.name.asc())
        .all()
    )
    out_of_stock_count = sum(1 for item in low_stock_rows if (item.quantity or 0) <= 0)
    low_stock_count = max(0, len(low_stock_rows) - out_of_stock_count)
    inventory_alert_items = [
        {
            "id": item.id,
            "name": item.name,
            "category": item.category or "General",
            "quantity": float(item.quantity or 0),
            "min_threshold": float(item.min_threshold or 0),
            "unit": item.unit or "units",
            "severity": "Critical" if (item.quantity or 0) <= 0 else "Low Stock",
        }
        for item in low_stock_rows
    ]

    return {
        "period": {
            "start_date": resolved_start.isoformat(),
            "end_date": resolved_end.isoformat(),
        },
        "role_scope": "supervised_blocks" if role == "supervisor" else "estate_blocks",
        "assigned_blocks": assigned_blocks,
        "workers": workers,
        "attendance_summary": {
            "date": today.isoformat(),
            "total_workers": total_workers,
            "present_today": present_today,
            "absent_today": absent_today,
            "unmarked_today": unmarked_today,
            "attendance_percentage": attendance_pct,
        },
        "task_summary": task_summary,
        "assigned_tasks": assigned_tasks,
        "disease_alerts": disease_alerts,
        "recent_activities": recent_activities,
        "inventory_alerts": {
            "total": len(low_stock_rows),
            "out_of_stock_count": out_of_stock_count,
            "low_stock_count": low_stock_count,
            "items": inventory_alert_items,
        },
    }


@router.get("/worker/{worker_id}")
def get_worker_dashboard_summary(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return today's attendance/shift summary for a worker."""
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    today_att = (
        db.query(Attendance)
        .filter(Attendance.worker_id == worker_id, Attendance.Date == date.today())
        .order_by(Attendance.id.desc())
        .first()
    )
    return {
        "clock_in_time": today_att.check_in_time.strftime("%I:%M %p") if today_att and today_att.check_in_time else "Not Clocked In",
        "status": today_att.status if today_att else "Off Duty",
    }


@router.post("/suppliers")
def create_dashboard_supplier(
    data: SupplierCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    supplier = Supplier(
        name=data.name,
        categories=data.category or "General Supplies",
        phone_num=data.contact or "N/A",
        email=data.email or "",
        status="Active",
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return {
        "id": supplier.id,
        "name": supplier.name,
        "category": supplier.categories or "General Supplies",
        "contact": supplier.phone_num or "N/A",
    }


@router.delete("/suppliers/{supplier_id}")
def delete_dashboard_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    db.delete(supplier)
    db.commit()
    return {"success": True}


@router.delete("/disease-history/{block_id}")
def clear_block_disease_history(
    block_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    deleted = (
        db.query(DiseaseDetection)
        .filter(DiseaseDetection.block_id == block_id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"success": True, "deleted_count": deleted}
