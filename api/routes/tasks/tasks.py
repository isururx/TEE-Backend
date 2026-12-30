from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.dependencies.auth import OPERATIONS_ROLES, normalize_role, require_roles
from app.db.database import get_db
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker
from app.schemas.task import TaskCreate, TaskUpdate, TaskResponse, TaskMetricsResponse
from app.services import task_service

router = APIRouter()


def _get_supervisor_block_ids(db: Session, current_user: User) -> Optional[set[int]]:
    if normalize_role(current_user.role) != "supervisor":
        return None
    rows = (
        db.query(PlantationBlock.id)
        .filter(PlantationBlock.supervisor_id == current_user.id)
        .all()
    )
    return {row[0] for row in rows}


def _ensure_supervisor_block_allowed(db: Session, current_user: User, block_id: Optional[int]) -> None:
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return
    if block_id is None or block_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Supervisors can only manage tasks for their own assigned blocks",
        )


def _ensure_supervisor_workers_allowed(db: Session, current_user: User, worker_ids: Optional[List[int]]) -> None:
    if not worker_ids:
        return
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return
    rows = db.query(Worker.id, Worker.assigned_block).filter(Worker.id.in_(worker_ids)).all()
    for _wid, assigned_block in rows:
        if assigned_block not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Supervisors can only assign workers from their own assigned blocks",
            )


def _ensure_supervisor_task_access(db: Session, current_user: User, task_id: int) -> None:
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return
    task = db.query(Task.plantation_block_id).filter(Task.id == task_id).first()
    if task is None:
        return
    if task.plantation_block_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access tasks outside your assigned blocks",
        )


@router.get("", response_model=List[TaskResponse])
def get_tasks(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    tasks = task_service.get_all_tasks(db, search, status_filter)
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is not None:
        return [
            t for t in tasks
            if (t.get("plantation_block_id") if isinstance(t, dict) else getattr(t, "plantation_block_id", None)) in allowed
        ]
    return tasks


@router.get("/metrics", response_model=TaskMetricsResponse)
def get_task_metrics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return task_service.get_task_metrics_summary(db)

    if not allowed:
        return {"pending": 0, "critical": 0, "inProgress": 0, "workforce": 0, "allocation": []}

    scoped_tasks = db.query(Task).filter(Task.plantation_block_id.in_(allowed)).all()
    pending = 0
    critical = 0
    in_progress = 0
    for t in scoped_tasks:
        norm_status = (t.status or "").strip().upper()
        norm_priority = (t.priority or "").strip().upper()
        if norm_status in {"QUEUED", "PENDING"}:
            pending += 1
        elif norm_status in {"IN PROGRESS", "IN_PROGRESS", "ONGOING"}:
            in_progress += 1
        if norm_priority in {"CRITICAL", "HIGH"} and norm_status not in {"FINISHED", "COMPLETED"}:
            critical += 1

    workforce = (
        db.query(Worker)
        .join(User, User.id == Worker.id)
        .filter(Worker.assigned_block.in_(allowed), User.status == "active")
        .count()
    )
    total = max(1, len(scoped_tasks))
    return {
        "pending": pending,
        "critical": critical,
        "inProgress": in_progress,
        "workforce": workforce,
        "allocation": [
            {"label": "Pending", "percent": round((pending / total) * 100), "color": "#F59E0B"},
            {"label": "In Progress", "percent": round((in_progress / total) * 100), "color": "#16A34A"},
            {"label": "Critical", "percent": round((critical / total) * 100), "color": "#DC2626"},
        ],
    }


@router.post("", response_model=TaskResponse, status_code=201)
def create_task(
    data: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_block_allowed(db, current_user, data.block_id)
    _ensure_supervisor_workers_allowed(db, current_user, data.worker_ids)
    return task_service.create_new_task(db, data)


@router.put("/{task_id}/status", response_model=TaskResponse)
def update_task_status(
    task_id: int,
    status_value: str = Query(..., alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_task_access(db, current_user, task_id)
    return task_service.update_task_status_details(db, task_id, status_value)


@router.put("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    data: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_task_access(db, current_user, task_id)
    if data.block_id is not None:
        _ensure_supervisor_block_allowed(db, current_user, data.block_id)
    if data.worker_ids is not None:
        _ensure_supervisor_workers_allowed(db, current_user, data.worker_ids)
    return task_service.update_task_full(db, task_id, data)


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_task_access(db, current_user, task_id)
    task_service.delete_task(db, task_id)

