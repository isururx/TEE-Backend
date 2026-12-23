from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User


YIELD_ANALYTICS_ROLES = {"admin", "manager", "estate manager", "supervisor"}


def _resolve_period(start_date: Optional[date], end_date: Optional[date]):
    today = date.today()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))
    if resolved_start > resolved_end:
        raise ValueError("start_date must be on or before end_date.")
    return resolved_start, resolved_end


def _percent_change(current: float, previous: float):
    if previous == 0:
        return None
    return round(((current - previous) / abs(previous)) * 100, 1)


def _trend(rows, granularity: str):
    totals = defaultdict(float)
    for record in rows:
        record_date = record.date
        if granularity == "daily":
            key = record_date.isoformat()
        elif granularity == "weekly":
            monday = record_date - timedelta(days=record_date.weekday())
            key = monday.isoformat()
        else:
            key = record_date.strftime("%Y-%m")
        totals[key] += float(record.quantity_kg or 0)
    return [
        {"period": key, "harvested_quantity_kg": round(totals[key], 2)}
        for key in sorted(totals)
    ]


def get_yield_productivity_report(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    block_id: Optional[int] = None,
):
    role = normalize_role(current_user.role)
    if role not in YIELD_ANALYTICS_ROLES:
        raise PermissionError("Your role is not authorized to access yield analytics.")

    period_start, period_end = _resolve_period(start_date, end_date)
    if role == "supervisor":
        authorised_ids = [
            row[0] for row in db.query(PlantationBlock.id)
            .filter(PlantationBlock.supervisor_id == current_user.id)
            .all()
        ]
        if block_id is not None and block_id not in authorised_ids:
            raise PermissionError("You are not authorized to view this plantation block.")
        scoped_ids = [block_id] if block_id is not None else authorised_ids
        role_scope = "supervised_blocks"
    else:
        if block_id is not None:
            exists = db.query(PlantationBlock.id).filter(PlantationBlock.id == block_id).first()
            if not exists:
                raise LookupError("Plantation block not found.")
            scoped_ids = [block_id]
            role_scope = "selected_block"
        else:
            scoped_ids = None
            role_scope = "estate"

    block_query = db.query(PlantationBlock)
    if scoped_ids is not None:
        block_query = block_query.filter(PlantationBlock.id.in_(scoped_ids))
    blocks = block_query.order_by(PlantationBlock.id.asc()).all()
    block_ids = [block.id for block in blocks]

    def harvest_rows(from_date: date, to_date: date):
        query = db.query(HarvestRecord).filter(
            HarvestRecord.date >= from_date,
            HarvestRecord.date <= to_date,
        )
        if scoped_ids is not None:
            if not scoped_ids:
                return []
            query = query.filter(HarvestRecord.block_id.in_(scoped_ids))
        return query.order_by(HarvestRecord.date.asc(), HarvestRecord.id.asc()).all()

    current_rows = harvest_rows(period_start, period_end)
    duration = (period_end - period_start).days + 1
    previous_end = period_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=duration - 1)
    previous_rows = harvest_rows(previous_start, previous_end)

    totals = defaultdict(float)
    for record in current_rows:
        totals[record.block_id] += float(record.quantity_kg or 0)

    block_area = {block.id: float(block.area) if block.area is not None else None for block in blocks}
    block_results = [
        {
            "block_id": block.id,
            "harvested_quantity_kg": round(totals.get(block.id, 0.0), 2),
            "block_area": block_area[block.id],
            # The existing PlantationBlock.area field has no documented unit.
            "area_unit": None,
            "yield_per_hectare": None,
        }
        for block in blocks
    ]
    producing = [item for item in block_results if item["harvested_quantity_kg"] > 0]
    highest = max(producing, key=lambda item: item["harvested_quantity_kg"]) if producing else None
    lowest = min(producing, key=lambda item: item["harvested_quantity_kg"]) if producing else None

    current_total = sum(float(row.quantity_kg or 0) for row in current_rows)
    previous_total = sum(float(row.quantity_kg or 0) for row in previous_rows)

    return {
        "period": {"start_date": period_start, "end_date": period_end, "timezone": "UTC"},
        "total_harvested_quantity_kg": round(current_total, 2),
        "previous_period": {
            "current_quantity_kg": round(current_total, 2),
            "previous_quantity_kg": round(previous_total, 2),
            "change_percent": _percent_change(current_total, previous_total),
        },
        "block_yields": block_results,
        "highest_producing_block": highest,
        "lowest_producing_block": lowest,
        "daily_trend": _trend(current_rows, "daily"),
        "weekly_trend": _trend(current_rows, "weekly"),
        "monthly_trend": _trend(current_rows, "monthly"),
        "worker_productivity_available": False,
        "worker_productivity_note": (
            "Worker-level harvest productivity is unavailable because harvest_records "
            "does not store a reliable worker association. No worker quantities are inferred."
        ),
        "filters": {
            "block_id": block_id,
            "role_scope": role_scope,
            "available_block_ids": block_ids,
        },
    }
