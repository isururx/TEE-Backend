from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.dependencies.auth import (
    OPERATIONS_ROLES,
    get_current_user,
    normalize_role,
    require_roles,
    require_self_or_roles,
)
from app.db.database import get_db
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.db.models.worker import Worker
from app.schemas.worker import WorkerCreate, WorkerUpdate, WorkerResponse
from app.schemas.task import TaskResponse, WorkerTaskUpdate
from app.services import worker_service, task_service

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


def _ensure_supervisor_worker_access(db: Session, current_user: User, worker_id: int) -> None:
    if current_user.id == worker_id:
        return
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return
    worker = db.query(Worker.assigned_block).filter(Worker.id == worker_id).first()
    if worker is None:
        return
    if worker.assigned_block not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access workers outside your assigned blocks",
        )


def _ensure_supervisor_block_allowed(db: Session, current_user: User, block_id: Optional[int]) -> None:
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is None:
        return
    if block_id is None or block_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Supervisors can only assign workers to their own assigned blocks",
        )


@router.get("", response_model=List[WorkerResponse])
def get_workers(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    workers = worker_service.get_all_workers(db, search)
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is not None:
        return [
            w for w in workers
            if (w.get("assigned_block") if isinstance(w, dict) else getattr(w, "assigned_block", None)) in allowed
        ]
    return workers


@router.get("/{worker_id}", response_model=WorkerResponse)
def get_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    _ensure_supervisor_worker_access(db, current_user, worker_id)
    return worker_service.get_worker_by_id(db, worker_id)


@router.get("/{worker_id}/tasks", response_model=List[TaskResponse])
def get_worker_tasks(
    worker_id: int,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    _ensure_supervisor_worker_access(db, current_user, worker_id)
    return task_service.get_worker_assigned_tasks(db, worker_id, status)


@router.put("/{worker_id}/tasks/{task_id}", response_model=TaskResponse)
def update_worker_task(
    worker_id: int,
    task_id: int,
    data: WorkerTaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    _ensure_supervisor_worker_access(db, current_user, worker_id)
    return task_service.update_worker_task_status(db, worker_id, task_id, data)


@router.post("", response_model=WorkerResponse, status_code=201)
def create_worker(
    data: WorkerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_block_allowed(db, current_user, data.assigned_block)
    return worker_service.register_new_worker(db, data)


@router.put("/{worker_id}", response_model=WorkerResponse)
def update_worker(
    worker_id: int,
    data: WorkerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_worker_access(db, current_user, worker_id)
    if data.assigned_block is not None:
        _ensure_supervisor_block_allowed(db, current_user, data.assigned_block)
    return worker_service.update_worker_profile(db, worker_id, data)


@router.delete("/{worker_id}", status_code=204)
def delete_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_worker_access(db, current_user, worker_id)
    return worker_service.delete_worker_profile(db, worker_id)

