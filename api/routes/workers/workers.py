from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.dependencies.auth import (
    OPERATIONS_ROLES,
    get_current_user,
    require_roles,
    require_self_or_roles,
)
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.worker import WorkerCreate, WorkerUpdate, WorkerResponse
from app.schemas.task import TaskResponse, WorkerTaskUpdate
from app.services import worker_service, task_service

router = APIRouter()


@router.get("", response_model=List[WorkerResponse])
def get_workers(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return worker_service.get_all_workers(db, search)


@router.get("/{worker_id}", response_model=WorkerResponse)
def get_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
    return worker_service.get_worker_by_id(db, worker_id)


@router.get("/{worker_id}/tasks", response_model=List[TaskResponse])
def get_worker_tasks(
    worker_id: int,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(worker_id, current_user, OPERATIONS_ROLES)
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
    return task_service.update_worker_task_status(db, worker_id, task_id, data)


@router.post("", response_model=WorkerResponse, status_code=201)
def create_worker(
    data: WorkerCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return worker_service.register_new_worker(db, data)


@router.put("/{worker_id}", response_model=WorkerResponse)
def update_worker(
    worker_id: int,
    data: WorkerUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return worker_service.update_worker_profile(db, worker_id, data)


@router.delete("/{worker_id}", status_code=204)
def delete_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return worker_service.delete_worker_profile(db, worker_id)

