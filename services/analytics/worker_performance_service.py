from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.attendance import Attendance
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task, TaskWorker
from app.db.models.user import User
from app.db.models.worker import Worker


WORKER_ANALYTICS_ROLES = {"admin", "manager", "estate manager", "supervisor"}
COMPLETED_STATUSES = {"FINISHED", "COMPLETED"}
PENDING_STATUSES = {"QUEUED", "PENDING"}
IN_PROGRESS_STATUSES = {"IN PROGRESS"}
FAILED_STATUSES = {"FAILED"}
PRESENT_STATUSES = {"ON-TIME", "LATE", "ACTIVE"}
LEAVE_STATUSES = {"LEAVE", "ON LEAVE"}


def _resolve_period(start_date: Optional[date], end_date: Optional[date]):
    today = datetime.now(timezone.utc).date()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))
    if resolved_start > resolved_end:
        raise ValueError("start_date must be on or before end_date.")
    return resolved_start, resolved_end


def _status(value) -> str:
    return (value or "").strip().upper()


def _empty_worker_row(worker: Worker, supervisor_by_block: dict):
    block_id = worker.assigned_block
    return {
        "worker_id": worker.id,
        "worker_name": worker.name,
        "block_id": block_id,
        "supervisor_id": supervisor_by_block.get(block_id),
        "total_assigned_tasks": 0,
        "completed_tasks": 0,
        "pending_tasks": 0,
        "remaining_tasks": 0,
        "in_progress_tasks": 0,
        "failed_tasks": 0,
        "task_completion_rate": None,
        "present_days": 0,
        "absent_days": 0,
        "leave_days": 0,
        "on_time_days": 0,
        "late_days": 0,
        "recorded_attendance_days": 0,
    }


def get_worker_performance_analytics(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    worker_id: Optional[int] = None,
    block_id: Optional[int] = None,
    supervisor_id: Optional[int] = None,
):
    role = normalize_role(current_user.role)
    if role not in WORKER_ANALYTICS_ROLES:
        raise PermissionError("Your role is not authorized to access worker performance analytics.")

    period_start, period_end = _resolve_period(start_date, end_date)
    start_dt = datetime.combine(period_start, time.min)
    end_dt_exclusive = datetime.combine(period_end + timedelta(days=1), time.min)

    supervised_blocks = db.query(PlantationBlock).filter(
        PlantationBlock.supervisor_id == current_user.id
    ).order_by(PlantationBlock.id.asc()).all()
    supervised_block_ids = [block.id for block in supervised_blocks]

    # Keep filter-option lists based on the user's full authorized scope.
    # The selected filters below affect report data, not the options needed
    # to switch to another worker, block, or supervisor.
    scope_block_query = db.query(PlantationBlock)
    if role == "supervisor":
        scope_block_query = (
            scope_block_query.filter(PlantationBlock.id.in_(supervised_block_ids))
            if supervised_block_ids
            else scope_block_query.filter(PlantationBlock.id == -1)
        )
    scope_blocks = scope_block_query.order_by(PlantationBlock.id.asc()).all()
    scope_block_ids = [block.id for block in scope_blocks]

    block_query = db.query(PlantationBlock)
    if role == "supervisor":
        block_query = block_query.filter(PlantationBlock.id.in_(supervised_block_ids)) if supervised_block_ids else block_query.filter(PlantationBlock.id == -1)
    if block_id is not None:
        block_query = block_query.filter(PlantationBlock.id == block_id)
    if supervisor_id is not None:
        if role == "supervisor" and supervisor_id != current_user.id:
            raise PermissionError("Supervisors can only view their own assigned blocks.")
        block_query = block_query.filter(PlantationBlock.supervisor_id == supervisor_id)
    authorized_blocks = block_query.order_by(PlantationBlock.id.asc()).all()
    authorized_block_ids = [block.id for block in authorized_blocks]
    if block_id is not None and block_id not in authorized_block_ids:
        raise LookupError("The selected plantation block is not available in your authorized scope.")

    effective_supervisor_id = current_user.id if role == "supervisor" else supervisor_id
    supervisor_by_block = {block.id: block.supervisor_id for block in authorized_blocks}

    workers_query = db.query(Worker)
    if role == "supervisor":
        workers_query = workers_query.filter(Worker.assigned_block.in_(supervised_block_ids)) if supervised_block_ids else workers_query.filter(Worker.id == -1)
    if block_id is not None:
        workers_query = workers_query.filter(Worker.assigned_block == block_id)
    if effective_supervisor_id is not None:
        supervisor_block_ids = [
            row[0] for row in db.query(PlantationBlock.id).filter(
                PlantationBlock.supervisor_id == effective_supervisor_id
            ).all()
        ]
        workers_query = workers_query.filter(Worker.assigned_block.in_(supervisor_block_ids)) if supervisor_block_ids else workers_query.filter(Worker.id == -1)
    if worker_id is not None:
        workers_query = workers_query.filter(Worker.id == worker_id)

    workers = workers_query.order_by(Worker.name.asc(), Worker.id.asc()).all()
    if worker_id is not None and not workers:
        raise LookupError("The selected worker is not available in your authorized scope.")
    worker_ids = [worker.id for worker in workers]
    worker_rows = {worker.id: _empty_worker_row(worker, supervisor_by_block) for worker in workers}

    assignment_query = (
        db.query(TaskWorker.worker_id, Task.status, Task.created_at, Task.plantation_block_id)
        .join(Task, Task.id == TaskWorker.task_id)
        .filter(
            TaskWorker.worker_id.in_(worker_ids) if worker_ids else TaskWorker.worker_id == -1,
            Task.created_at >= start_dt,
            Task.created_at < end_dt_exclusive,
        )
    )
    # Keep task rows inside the selected management scope as well as the
    # worker scope. A worker may be assigned a task in a different block.
    if role == "supervisor" or supervisor_id is not None:
        assignment_query = assignment_query.filter(
            Task.plantation_block_id.in_(authorized_block_ids)
        ) if authorized_block_ids else assignment_query.filter(Task.id == -1)
    if block_id is not None:
        assignment_query = assignment_query.filter(Task.plantation_block_id == block_id)
    assignment_rows = assignment_query.order_by(Task.created_at.asc(), Task.id.asc()).all()

    task_counts = {
        "total_assigned_tasks": 0,
        "completed_tasks": 0,
        "pending_tasks": 0,
        "remaining_tasks": 0,
        "in_progress_tasks": 0,
        "failed_tasks": 0,
    }
    trend_by_day = defaultdict(lambda: {
        "assigned_tasks": 0, "completed_tasks": 0,
        "on_time_attendance": 0, "late_attendance": 0, "absent_attendance": 0,
    })

    for assigned_worker_id, raw_status, created_at, _ in assignment_rows:
        status = _status(raw_status)
        row = worker_rows[assigned_worker_id]
        row["total_assigned_tasks"] += 1
        task_counts["total_assigned_tasks"] += 1
        day_key = created_at.date().isoformat()
        trend_by_day[day_key]["assigned_tasks"] += 1
        if status in COMPLETED_STATUSES:
            row["completed_tasks"] += 1
            task_counts["completed_tasks"] += 1
            trend_by_day[day_key]["completed_tasks"] += 1
        elif status in PENDING_STATUSES:
            row["pending_tasks"] += 1
            task_counts["pending_tasks"] += 1
        elif status in IN_PROGRESS_STATUSES:
            row["in_progress_tasks"] += 1
            task_counts["in_progress_tasks"] += 1
        elif status in FAILED_STATUSES:
            row["failed_tasks"] += 1
            task_counts["failed_tasks"] += 1
        row["remaining_tasks"] += 0 if status in COMPLETED_STATUSES else 1
        task_counts["remaining_tasks"] += 0 if status in COMPLETED_STATUSES else 1

    for row in worker_rows.values():
        total = row["total_assigned_tasks"]
        row["task_completion_rate"] = round(row["completed_tasks"] / total * 100, 2) if total else None

    attendance_query = db.query(Attendance).filter(
        Attendance.Date >= period_start,
        Attendance.Date <= period_end,
        Attendance.worker_id.in_(worker_ids) if worker_ids else Attendance.worker_id == -1,
    )
    if role == "supervisor" or supervisor_id is not None:
        attendance_query = attendance_query.filter(
            Attendance.assigned_block_id.in_(authorized_block_ids)
        ) if authorized_block_ids else attendance_query.filter(Attendance.id == -1)
    if block_id is not None:
        attendance_query = attendance_query.filter(Attendance.assigned_block_id == block_id)
    attendance_rows = attendance_query.order_by(Attendance.Date.asc(), Attendance.id.asc()).all()

    attendance_counts = {
        "present_days": 0, "absent_days": 0, "leave_days": 0,
        "on_time_days": 0, "late_days": 0, "other_recorded_days": 0,
        "recorded_days": 0,
    }
    for record in attendance_rows:
        row = worker_rows[record.worker_id]
        status = _status(record.status)
        attendance_counts["recorded_days"] += 1
        row["recorded_attendance_days"] += 1
        if status in PRESENT_STATUSES:
            attendance_counts["present_days"] += 1
            row["present_days"] += 1
            if status == "LATE":
                attendance_counts["late_days"] += 1
                row["late_days"] += 1
                trend_by_day[record.Date.isoformat()]["late_attendance"] += 1
            else:
                attendance_counts["on_time_days"] += 1
                row["on_time_days"] += 1
                trend_by_day[record.Date.isoformat()]["on_time_attendance"] += 1
        elif status == "ABSENT":
            attendance_counts["absent_days"] += 1
            row["absent_days"] += 1
            trend_by_day[record.Date.isoformat()]["absent_attendance"] += 1
        elif status in LEAVE_STATUSES:
            attendance_counts["leave_days"] += 1
            row["leave_days"] += 1
        else:
            attendance_counts["other_recorded_days"] += 1

    for row in worker_rows.values():
        row["remaining_tasks"] = max(0, row["total_assigned_tasks"] - row["completed_tasks"])

    # Harvest records have no worker foreign key; only block-level quantities are reportable.
    harvest_query = db.query(
        HarvestRecord.block_id,
        HarvestRecord.quantity_kg,
    ).filter(
        HarvestRecord.date >= period_start,
        HarvestRecord.date <= period_end,
        HarvestRecord.block_id.in_(authorized_block_ids) if authorized_block_ids else HarvestRecord.block_id == -1,
    )
    if block_id is not None:
        harvest_query = harvest_query.filter(HarvestRecord.block_id == block_id)
    harvest_totals = defaultdict(float)
    for harvest_block_id, quantity in harvest_query.all():
        try:
            value = float(quantity)
        except (TypeError, ValueError, OverflowError):
            continue
        if value > 0 and value < float("inf"):
            harvest_totals[harvest_block_id] += value

    available_workers_query = db.query(Worker)
    if role == "supervisor":
        available_workers_query = (
            available_workers_query.filter(Worker.assigned_block.in_(scope_block_ids))
            if scope_block_ids
            else available_workers_query.filter(Worker.id == -1)
        )
    available_workers = available_workers_query.order_by(Worker.name.asc()).all()

    supervisors_query = db.query(User).join(
        PlantationBlock, PlantationBlock.supervisor_id == User.id
    )
    if role == "supervisor":
        supervisors_query = supervisors_query.filter(User.id == current_user.id)
    supervisors = supervisors_query.distinct().order_by(User.name.asc()).all()

    worker_list = sorted(worker_rows.values(), key=lambda row: (
        -(row["task_completion_rate"] if row["task_completion_rate"] is not None else -1),
        row["worker_name"].lower(),
        row["worker_id"],
    ))

    return {
        "period": {"start_date": period_start, "end_date": period_end, "timezone": "UTC"},
        "summary": {
            **task_counts,
            "task_completion_rate": round(task_counts["completed_tasks"] / task_counts["total_assigned_tasks"] * 100, 2)
            if task_counts["total_assigned_tasks"] else None,
        },
        "attendance": {
            "total_working_days": None,
            **attendance_counts,
            "attendance_percentage": None,
            "attendance_percentage_note": (
                "N/A — a working-day calendar or shift schedule is not available, "
                "so applicable working days cannot be determined reliably."
            ),
        },
        "worker_performance": worker_list,
        "attendance_trend": [
            {"date": day, **values} for day, values in sorted(trend_by_day.items())
        ],
        "block_productivity": [
            {"block_id": block_id_value, "harvest_quantity_kg": round(quantity, 3)}
            for block_id_value, quantity in sorted(harvest_totals.items())
        ],
        "available_workers": [
            {"worker_id": worker.id, "worker_name": worker.name, "block_id": worker.assigned_block}
            for worker in available_workers
        ],
        "available_blocks": [
            {"block_id": block.id, "supervisor_id": block.supervisor_id}
            for block in scope_blocks
        ],
        "available_supervisors": [
            {"supervisor_id": supervisor.id, "supervisor_name": supervisor.name}
            for supervisor in supervisors
        ],
        "filters": {
            "worker_id": worker_id,
            "block_id": block_id,
            "supervisor_id": effective_supervisor_id,
            "role_scope": "supervised_blocks" if role == "supervisor" else "estate",
        },
        "data_quality_notes": [
            "Task date filtering uses Task.created_at because the current task-worker assignment table has no assigned_at history. Results are assignment-cohort approximations, not exact historical assignment changes.",
            "Task totals count worker-task assignments. A task assigned to multiple workers is counted once for each assigned worker.",
            "Attendance summaries count recorded attendance rows only. Unrecorded dates are not assumed to be absences.",
            "Attendance percentage and total working days are N/A until an authoritative working-day calendar or shift schedule is available.",
            "The current attendance model does not define a dedicated leave workflow. Leave counts include only records whose status is Leave or On Leave.",
            "Team comparison is unavailable because the current data model does not provide a team entity or team membership relationship.",
        ],
        "worker_harvest_note": (
            "Individual worker harvest quantities are unavailable because harvest records are linked to plantation blocks, "
            "not to individual workers. Block-level harvest totals are shown separately."
        ),
        "team_comparison_note": (
            "Team comparisons are unavailable because no team entity or worker-to-team relationship exists in the current data model."
        ),
    }
