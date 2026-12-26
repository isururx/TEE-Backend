from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.activity_log import ActivityLog
from app.db.models.attendance import Attendance
from app.db.models.block_activity_log import BlockActivityLog
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.harvest_record import HarvestRecord
from app.db.models.inventory_items import InventoryItem
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker


MANAGEMENT_ANALYTICS_ROLES = {"admin", "manager", "estate manager", "supervisor"}


def _resolve_period(
    start_date: Optional[date],
    end_date: Optional[date],
) -> tuple[date, date, datetime, datetime]:
    today = datetime.now(timezone.utc).date()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=resolved_end.weekday()))

    if resolved_start > resolved_end:
        raise ValueError("Start date must be on or before end date.")

    start_at = datetime.combine(resolved_start, time.min)
    end_exclusive = datetime.combine(resolved_end + timedelta(days=1), time.min)
    return resolved_start, resolved_end, start_at, end_exclusive


def _percentage_change(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return None
    return round(((current - previous) / abs(previous)) * 100, 1)


def _scope_query(query, block_column, block_ids):
    if block_ids is not None:
        return query.filter(block_column.in_(block_ids))
    return query


def get_overview_summary(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    block_id: Optional[int] = None,
) -> dict:
    role = normalize_role(current_user.role)
    if role not in MANAGEMENT_ANALYTICS_ROLES:
        raise PermissionError("You do not have permission to view management analytics.")

    period_start, period_end, start_at, end_exclusive = _resolve_period(start_date, end_date)

    if role == "supervisor":
        authorised_block_ids = [
            row[0]
            for row in db.query(PlantationBlock.id)
            .filter(PlantationBlock.supervisor_id == current_user.id)
            .order_by(PlantationBlock.id.asc())
            .all()
        ]
        if block_id is not None and block_id not in authorised_block_ids:
            raise PermissionError("You do not have permission to view this plantation block.")
        scoped_block_ids = [block_id] if block_id is not None else authorised_block_ids
        role_scope = "selected_supervised_block" if block_id is not None else "supervised_blocks"
        block_options_query = db.query(PlantationBlock.id, PlantationBlock.area).filter(
            PlantationBlock.id.in_(authorised_block_ids)
        )
    else:
        if block_id is not None:
            exists = db.query(PlantationBlock.id).filter(PlantationBlock.id == block_id).first()
            if not exists:
                raise LookupError("Plantation block not found.")
            scoped_block_ids = [block_id]
            role_scope = "selected_block"
        else:
            scoped_block_ids = None
            role_scope = "estate"
        block_options_query = db.query(PlantationBlock.id, PlantationBlock.area)

    # Keep the complete authorised block list available after a filter is selected,
    # so users can switch directly between blocks without first clearing the filter.
    block_rows = block_options_query.order_by(PlantationBlock.id.asc()).all()
    available_blocks = [
        {"id": row.id, "label": f"Block {row.id}", "area": float(row.area or 0)}
        for row in block_rows
    ]
    total_blocks = 1 if block_id is not None else len(available_blocks)

    worker_query = (
        db.query(func.count(Worker.id))
        .join(User, User.id == Worker.id)
        .filter(User.status == "active")
    )
    worker_query = _scope_query(worker_query, Worker.assigned_block, scoped_block_ids)
    total_active_workers = worker_query.scalar() or 0

    supervised_workers = []
    if role == "supervisor":
        worker_rows = (
            db.query(Worker.id, Worker.name, Worker.assigned_block, User.status)
            .join(User, User.id == Worker.id)
            .filter(Worker.assigned_block.in_(scoped_block_ids))
            .order_by(Worker.name.asc(), Worker.id.asc())
            .all()
        )
        supervised_workers = [
            {
                "worker_id": int(row.id),
                "name": row.name,
                "block_id": row.assigned_block,
                "status": row.status or "unknown",
            }
            for row in worker_rows
        ]

    detection_query = (
        db.query(DiseaseDetection)
        .join(Disease, Disease.id == DiseaseDetection.disease_id)
        .filter(
            DiseaseDetection.timestamp >= start_at,
            DiseaseDetection.timestamp < end_exclusive,
        )
    )
    detection_query = _scope_query(detection_query, DiseaseDetection.block_id, scoped_block_ids)
    detection_events = detection_query.count()
    period_days = (period_end - period_start).days + 1
    previous_start = period_start - timedelta(days=period_days)
    previous_end = period_start - timedelta(days=1)
    previous_start_at = datetime.combine(previous_start, time.min)
    previous_end_exclusive = datetime.combine(previous_end + timedelta(days=1), time.min)

    previous_detection_query = (
        db.query(DiseaseDetection)
        .filter(
            DiseaseDetection.timestamp >= previous_start_at,
            DiseaseDetection.timestamp < previous_end_exclusive,
        )
    )
    previous_detection_query = _scope_query(
        previous_detection_query, DiseaseDetection.block_id, scoped_block_ids
    )
    previous_detection_events = previous_detection_query.count()
    healthy_detections = detection_query.filter(Disease.name.ilike("%healthy%")).count()
    diseased_detections = max(0, detection_events - healthy_detections)

    # InventoryItem has estate-wide stock quantities but no block ownership.
    # Do not invent block-level stock alerts for supervisors or block-filtered views.
    inventory_alerts = None
    inventory_out_of_stock_count = None
    inventory_low_stock_count = None
    inventory_alert_items = None
    if role != "supervisor" and block_id is None:
        inventory_alert_items = (
            db.query(InventoryItem)
            .filter(InventoryItem.quantity <= InventoryItem.min_threshold)
            .order_by(InventoryItem.quantity.asc(), InventoryItem.name.asc())
            .limit(20)
            .all()
        )
        inventory_alerts = (
            db.query(func.count(InventoryItem.id))
            .filter(InventoryItem.quantity <= InventoryItem.min_threshold)
            .scalar()
            or 0
        )
        inventory_out_of_stock_count = (
            db.query(func.count(InventoryItem.id))
            .filter(InventoryItem.quantity <= 0)
            .scalar()
            or 0
        )
        inventory_low_stock_count = max(
            0, int(inventory_alerts) - int(inventory_out_of_stock_count)
        )

    harvest_query = db.query(
        func.coalesce(func.sum(HarvestRecord.quantity_kg), 0.0)
    ).filter(
        HarvestRecord.date >= period_start,
        HarvestRecord.date <= period_end,
    )
    harvest_query = _scope_query(harvest_query, HarvestRecord.block_id, scoped_block_ids)
    total_harvest_kg = float(harvest_query.scalar() or 0.0)
    previous_harvest_query = db.query(
        func.coalesce(func.sum(HarvestRecord.quantity_kg), 0.0)
    ).filter(
        HarvestRecord.date >= previous_start,
        HarvestRecord.date <= previous_end,
    )
    previous_harvest_query = _scope_query(
        previous_harvest_query, HarvestRecord.block_id, scoped_block_ids
    )
    previous_harvest_kg = float(previous_harvest_query.scalar() or 0.0)

    task_query = db.query(Task).filter(
        Task.created_at >= start_at,
        Task.created_at < end_exclusive,
    )
    task_query = _scope_query(task_query, Task.plantation_block_id, scoped_block_ids)
    total_tasks = task_query.count()
    normalized_status = func.upper(func.trim(Task.status))
    completed_tasks = task_query.filter(
        normalized_status.in_(["FINISHED", "COMPLETED"])
    ).count()
    pending_tasks = task_query.filter(
        normalized_status.in_(["QUEUED", "PENDING"])
    ).count()
    in_progress_tasks = task_query.filter(
        normalized_status.in_(["IN PROGRESS", "IN_PROGRESS", "ONGOING"])
    ).count()
    other_tasks = max(
        0,
        total_tasks - completed_tasks - pending_tasks - in_progress_tasks,
    )
    completion_rate = (
        round((completed_tasks / total_tasks) * 100, 1)
        if total_tasks
        else 0.0
    )



    activities = []
    # General user activity has no block relationship, so it is shown only
    # in estate-wide management views.
    if role != "supervisor" and block_id is None:
        activity_rows = (
            db.query(ActivityLog)
            .filter(
                ActivityLog.timestamp >= start_at,
                ActivityLog.timestamp < end_exclusive,
            )
            .order_by(ActivityLog.timestamp.desc())
            .limit(20)
            .all()
        )
        for row in activity_rows:
            activities.append({
                "id": f"activity-{row.id}",
                "source": "activity_log",
                "action": row.action,
                "details": row.details,
                "actor": row.user.name if row.user else "System",
                "block_id": None,
                "timestamp": row.timestamp,
            })

    block_activity_query = db.query(BlockActivityLog).filter(
        BlockActivityLog.timestamp >= start_at,
        BlockActivityLog.timestamp < end_exclusive,
    )
    block_activity_query = _scope_query(
        block_activity_query,
        BlockActivityLog.block_id,
        scoped_block_ids,
    )
    block_activity_rows = (
        block_activity_query
        .order_by(BlockActivityLog.timestamp.desc())
        .limit(20)
        .all()
    )
    for row in block_activity_rows:
        activities.append({
            "id": f"block-activity-{row.id}",
            "source": "block_activity_log",
            "action": row.title,
            "details": None,
            "actor": row.operator or "System",
            "block_id": row.block_id,
            "timestamp": row.timestamp,
        })

    activities.sort(
        key=lambda item: item["timestamp"] or datetime.min,
        reverse=True,
    )

    return {
        "period": {
            "start_date": period_start,
            "end_date": period_end,
            "timezone": "UTC",
        },
        "role_scope": role_scope,
        "total_active_workers": int(total_active_workers),
        "disease_detections_this_period": int(detection_events),
        "inventory_alerts": inventory_alerts,
        "inventory_out_of_stock_count": inventory_out_of_stock_count,
        "inventory_low_stock_count": inventory_low_stock_count,
        "inventory_alert_items": (
            [
                {
                    "item_id": item.id,
                    "name": item.name,
                    "quantity": float(item.quantity or 0),
                    "unit": item.unit or "units",
                    "minimum_threshold": float(item.min_threshold or 0),
                    "severity": "critical" if (item.quantity or 0) <= 0 else "warning",
                }
                for item in inventory_alert_items
            ]
            if inventory_alert_items is not None
            else None
        ),
        "total_blocks": int(total_blocks),
        "available_blocks": available_blocks,
        "supervised_workers": supervised_workers,
        "total_harvest_kg": round(total_harvest_kg, 2),
        "task_completion": {
            "total": int(total_tasks),
            "completed": int(completed_tasks),
            "pending": int(pending_tasks),
            "in_progress": int(in_progress_tasks),
            "other": int(other_tasks),
            "completion_rate": completion_rate,
        },
        "estate_health_summary": {
            "detection_events": int(detection_events),
            "diseased_detections": int(diseased_detections),
            "healthy_detections": int(healthy_detections),
            "note": (
                "Historical detection counts only; this is not a predictive "
                "health score."
            ),
        },
        "recent_activity": activities[:10],
        "period_comparison": {
            "disease_detections": {
                "current": int(detection_events),
                "previous": int(previous_detection_events),
                "change_percent": _percentage_change(
                    float(detection_events), float(previous_detection_events)
                ),
            },
            "harvested_kg": {
                "current": round(total_harvest_kg, 2),
                "previous": round(previous_harvest_kg, 2),
                "change_percent": _percentage_change(
                    total_harvest_kg, previous_harvest_kg
                ),
            },
            # Task status is mutable and has no status-history table, so a
            # reliable historical completion comparison cannot be calculated.
            "task_completion_rate": None,
        },
    }
