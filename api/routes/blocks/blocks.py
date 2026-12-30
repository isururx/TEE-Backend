from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date

from app.api.dependencies.auth import (
    ALL_STAFF_ROLES,
    MANAGEMENT_ROLES,
    OPERATIONS_ROLES,
    normalize_role,
    require_roles,
)
from app.db.database import get_db
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.schemas.block import (
    BlockCreate,
    BlockUpdate,
    BlockResponse,
    HarvestRecordCreate,
    HarvestRecordResponse,
    BlockActivityLogResponse,
)
from app.services import block_service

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


def _ensure_supervisor_block_access(db: Session, current_user: User, block_id: int) -> None:
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is not None and block_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this plantation block",
        )


@router.get("", response_model=List[BlockResponse])
def get_blocks(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ALL_STAFF_ROLES)),
):
    blocks = block_service.get_all_blocks(db, search)
    allowed = _get_supervisor_block_ids(db, current_user)
    if allowed is not None:
        return [b for b in blocks if b["id"] in allowed] if blocks and isinstance(blocks[0], dict) else [b for b in blocks if getattr(b, "id", None) in allowed]
    return blocks


@router.get("/{block_id}", response_model=BlockResponse)
def get_block(
    block_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ALL_STAFF_ROLES)),
):
    _ensure_supervisor_block_access(db, current_user, block_id)
    return block_service.get_block_by_id(db, block_id)


@router.post("", response_model=BlockResponse, status_code=201)
def create_block(
    data: BlockCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return block_service.create_new_block(db, data)


@router.put("/{block_id}", response_model=BlockResponse)
def update_block(
    block_id: int,
    data: BlockUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return block_service.update_block_details(db, block_id, data)


@router.delete("/{block_id}", status_code=204)
def delete_block(
    block_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    return block_service.delete_block_by_id(db, block_id)


@router.get("/{block_id}/harvest-history", response_model=List[HarvestRecordResponse])
def get_harvest_history(
    block_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ALL_STAFF_ROLES)),
):
    _ensure_supervisor_block_access(db, current_user, block_id)
    return block_service.get_harvest_history(db, block_id)


@router.post("/{block_id}/harvest-history", response_model=HarvestRecordResponse, status_code=201)
def add_harvest_entry(
    block_id: int,
    data: HarvestRecordCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    _ensure_supervisor_block_access(db, current_user, block_id)
    return block_service.add_harvest_entry(db, block_id, data)


@router.delete("/{block_id}/harvest-history/{record_id}", status_code=204)
def delete_harvest_entry(
    block_id: int,
    record_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    block_service.delete_harvest_record(db, block_id, record_id)


@router.get("/{block_id}/activities", response_model=List[BlockActivityLogResponse])
def get_block_activities(
    block_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ALL_STAFF_ROLES)),
):
    _ensure_supervisor_block_access(db, current_user, block_id)
    return block_service.get_block_activities(db, block_id)

