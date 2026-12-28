from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import math
from typing import Optional

from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User


YIELD_ANALYTICS_ROLES = {"admin", "manager", "estate manager", "supervisor"}


def _resolve_period(start_date: Optional[date], end_date: Optional[date]):
    today = datetime.now(timezone.utc).date()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))
    if resolved_start > resolved_end:
        raise ValueError("start_date must be on or before end_date.")
    return resolved_start, resolved_end


def _percent_change(current: float, previous: float):
    if previous == 0:
        return None
    return round(((current - previous) / abs(previous)) * 100, 1)


def _has_valid_quantity(record: HarvestRecord) -> bool:
    quantity = record.quantity_kg
    if quantity is None:
        return False
    try:
        numeric_quantity = float(quantity)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(numeric_quantity) and numeric_quantity >= 0


def _trend(rows, granularity: str, period_start: date, period_end: date):
    totals = defaultdict(float)
    for record in rows:
        if not _has_valid_quantity(record):
            continue
        record_date = record.date
        if granularity == "daily":
            key = record_date.isoformat()
        elif granularity == "weekly":
            key = (record_date - timedelta(days=record_date.weekday())).isoformat()
        else:
            key = record_date.strftime("%Y-%m")
        totals[key] += float(record.quantity_kg or 0)

    keys = []
    if granularity == "daily":
        cursor = period_start
        while cursor <= period_end:
            keys.append(cursor.isoformat())
            cursor += timedelta(days=1)
    elif granularity == "weekly":
        cursor = period_start - timedelta(days=period_start.weekday())
        last = period_end - timedelta(days=period_end.weekday())
        while cursor <= last:
            keys.append(cursor.isoformat())
            cursor += timedelta(days=7)
    else:
        year, month = period_start.year, period_start.month
        while (year, month) <= (period_end.year, period_end.month):
            keys.append(f"{year:04d}-{month:02d}")
            if month == 12:
                year, month = year + 1, 1
            else:
                month += 1

    return [
        {"period": key, "harvested_quantity_kg": round(totals.get(key, 0.0), 2)}
        for key in keys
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
            .order_by(PlantationBlock.id.asc()).all()
        ]
        if block_id is not None and block_id not in authorised_ids:
            raise PermissionError("You are not authorized to view this plantation block.")
        available_block_ids = authorised_ids
        scoped_ids = [block_id] if block_id is not None else authorised_ids
        role_scope = "supervised_blocks"
    else:
        available_block_ids = [
            row[0] for row in db.query(PlantationBlock.id)
            .order_by(PlantationBlock.id.asc()).all()
        ]
        if block_id is not None:
            if block_id not in available_block_ids:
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
    invalid_quantity_records_count = sum(
        1 for record in current_rows if not _has_valid_quantity(record)
    )
    valid_current_rows = [record for record in current_rows if _has_valid_quantity(record)]
    duration = (period_end - period_start).days + 1
    previous_end = period_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=duration - 1)
    previous_rows = harvest_rows(previous_start, previous_end)

    totals = defaultdict(float)
    for record in valid_current_rows:
        totals[record.block_id] += float(record.quantity_kg)

    block_results = []
    for block in blocks:
        area = float(block.area) if block.area is not None else None
        harvested_quantity = round(totals.get(block.id, 0.0), 2)

        valid_area = (
            area is not None
            and math.isfinite(area)
            and area > 0
        )

        yield_per_hectare = (
            round(harvested_quantity / area, 2)
            if valid_area
            else None
        )

        block_results.append({
            "block_id": block.id,
            "harvested_quantity_kg": harvested_quantity,
            "block_area": area,
            "area_unit": "ha",
            "yield_per_hectare": yield_per_hectare,
        })
    has_recorded_harvest = any(item["harvested_quantity_kg"] > 0 for item in block_results)
    highest = (
        max(block_results, key=lambda item: item["harvested_quantity_kg"])
        if has_recorded_harvest else None
    )
    lowest = (
        min(block_results, key=lambda item: item["harvested_quantity_kg"])
        if has_recorded_harvest else None
    )

    current_total = sum(float(row.quantity_kg) for row in valid_current_rows)
    previous_total = sum(
        float(row.quantity_kg) for row in previous_rows if _has_valid_quantity(row)
    )

    return {
        "period": {"start_date": period_start, "end_date": period_end, "timezone": "UTC"},
        "total_harvested_quantity_kg": round(current_total, 2),
        "invalid_quantity_records_count": invalid_quantity_records_count,
        "previous_period": {
            "current_quantity_kg": round(current_total, 2),
            "previous_quantity_kg": round(previous_total, 2),
            "change_percent": _percent_change(current_total, previous_total),
        },
        "block_yields": block_results,
        "available_blocks": available_block_ids,
        "highest_producing_block": highest,
        "lowest_producing_block": lowest,
        "daily_trend": _trend(valid_current_rows, "daily", period_start, period_end),
        "weekly_trend": _trend(valid_current_rows, "weekly", period_start, period_end),
        "monthly_trend": _trend(valid_current_rows, "monthly", period_start, period_end),
        "worker_productivity_available": False,
        "worker_productivity_note": (
            "Worker-level harvest productivity is unavailable because harvest_records "
            "does not store a reliable worker association. No worker quantities are inferred."
        ),
        "filters": {"block_id": block_id, "role_scope": role_scope},
    }
