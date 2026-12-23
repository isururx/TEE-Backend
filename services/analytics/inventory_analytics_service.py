from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import math
from typing import Optional

from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.inventory_item import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.plantation_block import PlantationBlock
from app.db.models.supplier import Supplier
from app.db.models.user import User


INVENTORY_ANALYTICS_ROLES = {"admin", "manager", "estate manager", "supervisor"}
VALID_MOVEMENT_TYPES = {"IN", "OUT"}


def _resolve_period(start_date: Optional[date], end_date: Optional[date]):
    today = datetime.now(timezone.utc).date()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))
    if resolved_start > resolved_end:
        raise ValueError("start_date must be on or before end_date.")
    return resolved_start, resolved_end


def _valid_quantity(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(number) and number > 0


def _period_key(value, granularity: str) -> str:
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    else:
        day = date.fromisoformat(str(value))
    if granularity == "daily":
        return day.isoformat()
    if granularity == "weekly":
        return (day - timedelta(days=day.weekday())).isoformat()
    return day.strftime("%Y-%m")


def _build_trends(daily_rows, start: date, end: date):
    daily_totals = defaultdict(float)
    for row_date, movement_type, unit, quantity in daily_rows:
        if not _valid_quantity(quantity):
            continue
        daily_totals[(str(row_date), movement_type, unit or "units")] += float(quantity)

    def build(granularity: str):
        totals = defaultdict(float)
        units_by_type = defaultdict(set)
        for (day_text, movement_type, unit), quantity in daily_totals.items():
            day = date.fromisoformat(day_text)
            period = _period_key(day, granularity)
            totals[(period, movement_type, unit)] += quantity
            units_by_type[movement_type].add(unit)

        if granularity == "daily":
            cursor = start
            keys = []
            while cursor <= end:
                keys.append(cursor.isoformat())
                cursor += timedelta(days=1)
        elif granularity == "weekly":
            cursor = start - timedelta(days=start.weekday())
            last = end - timedelta(days=end.weekday())
            keys = []
            while cursor <= last:
                keys.append(cursor.isoformat())
                cursor += timedelta(days=7)
        else:
            cursor = date(start.year, start.month, 1)
            last = date(end.year, end.month, 1)
            keys = []
            while cursor <= last:
                keys.append(cursor.strftime("%Y-%m"))
                cursor = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)

        return [
            {
                "period": key,
                "movement_type": movement_type,
                "unit": unit,
                "quantity": round(totals.get((key, movement_type, unit), 0.0), 3),
            }
            for movement_type in ("IN", "OUT")
            for unit in sorted(units_by_type[movement_type])
            for key in keys
        ]

    return {
        "daily": build("daily"),
        "weekly": build("weekly"),
        "monthly": build("monthly"),
    }


def get_inventory_consumption_analytics(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    category: Optional[str] = None,
    item_id: Optional[int] = None,
    movement_type: Optional[str] = None,
    supplier_id: Optional[int] = None,
):
    role = normalize_role(current_user.role)
    if role not in INVENTORY_ANALYTICS_ROLES:
        raise PermissionError("Your role is not authorized to access inventory analytics.")

    period_start, period_end = _resolve_period(start_date, end_date)
    if movement_type is not None:
        movement_type = movement_type.strip().upper()
        if movement_type not in VALID_MOVEMENT_TYPES:
            raise ValueError("movement_type must be either IN or OUT.")

    query = (
        db.query(
            InventoryMovement.id,
            InventoryMovement.item_id,
            InventoryMovement.movement_type,
            InventoryMovement.quantity,
            InventoryMovement.timestamp,
            InventoryMovement.block_id,
            InventoryItem.name.label("item_name"),
            InventoryItem.category.label("item_category"),
            InventoryItem.unit.label("item_unit"),
            InventoryItem.supplier_id.label("supplier_id"),
            User.name.label("recorded_by_name"),
            Supplier.name.label("supplier_name"),
        )
        .join(InventoryItem, InventoryItem.id == InventoryMovement.item_id)
        .outerjoin(User, User.id == InventoryMovement.recorded_by)
        .outerjoin(Supplier, Supplier.id == InventoryItem.supplier_id)
        .filter(
            InventoryMovement.timestamp >= datetime.combine(period_start, time.min),
            InventoryMovement.timestamp < datetime.combine(period_end + timedelta(days=1), time.min),
        )
    )

    if role == "supervisor":
        supervised_block_ids = [
            row[0] for row in db.query(PlantationBlock.id)
            .filter(PlantationBlock.supervisor_id == current_user.id)
            .order_by(PlantationBlock.id.asc()).all()
        ]
        # Movements without a block cannot safely be attributed to this supervisor.
        if not supervised_block_ids:
            query = query.filter(InventoryMovement.block_id.is_(None) & (InventoryMovement.id == -1))
        else:
            query = query.filter(InventoryMovement.block_id.in_(supervised_block_ids))

    if category and category.strip():
        query = query.filter(InventoryItem.category.ilike(category.strip()))
    if item_id is not None:
        query = query.filter(InventoryMovement.item_id == item_id)
    if movement_type:
        query = query.filter(InventoryMovement.movement_type == movement_type)
    if supplier_id is not None:
        query = query.filter(InventoryItem.supplier_id == supplier_id)

    rows = query.order_by(InventoryMovement.timestamp.asc(), InventoryMovement.id.asc()).all()

    invalid_quantity_count = 0
    consumed_by_unit = defaultdict(float)
    received_by_unit = defaultdict(float)
    item_totals = defaultdict(float)
    category_totals = defaultdict(float)
    movement_count = 0
    stock_in_movement_count = 0
    stock_out_movement_count = 0

    for row in rows:
        movement_count += 1
        if row.movement_type == "IN":
            stock_in_movement_count += 1
        elif row.movement_type == "OUT":
            stock_out_movement_count += 1
        if not _valid_quantity(row.quantity):
            invalid_quantity_count += 1
            continue
        quantity = float(row.quantity)
        unit = (row.item_unit or "units").strip() or "units"
        if row.movement_type == "OUT":
            consumed_by_unit[unit] += quantity
            item_totals[(row.item_id, row.item_name or f"Item #{row.item_id}", row.item_category or "General", unit)] += quantity
            category_totals[(row.item_category or "General", unit)] += quantity
        elif row.movement_type == "IN":
            received_by_unit[unit] += quantity

    item_rows = [
        {
            "item_id": key[0],
            "item_name": key[1],
            "category": key[2],
            "quantity_consumed": round(quantity, 3),
            "unit": key[3],
        }
        for key, quantity in sorted(item_totals.items(), key=lambda pair: (-pair[1], pair[0][1].lower()))
    ]
    category_rows = [
        {
            "category": key[0],
            "quantity_consumed": round(quantity, 3),
            "unit": key[1],
        }
        for key, quantity in sorted(category_totals.items(), key=lambda pair: (-pair[1], pair[0][0].lower()))
    ]

    daily_query = (
        db.query(
            func.date(InventoryMovement.timestamp).label("movement_date"),
            InventoryMovement.movement_type,
            InventoryItem.unit,
            InventoryMovement.quantity,
        )
        .join(InventoryItem, InventoryItem.id == InventoryMovement.item_id)
        .filter(
            InventoryMovement.timestamp >= datetime.combine(period_start, time.min),
            InventoryMovement.timestamp < datetime.combine(period_end + timedelta(days=1), time.min),
        )
    )
    if role == "supervisor":
        if not supervised_block_ids:
            daily_query = daily_query.filter(InventoryMovement.id == -1)
        else:
            daily_query = daily_query.filter(InventoryMovement.block_id.in_(supervised_block_ids))
    if category and category.strip():
        daily_query = daily_query.filter(InventoryItem.category.ilike(category.strip()))
    if item_id is not None:
        daily_query = daily_query.filter(InventoryMovement.item_id == item_id)
    if movement_type:
        daily_query = daily_query.filter(InventoryMovement.movement_type == movement_type)
    if supplier_id is not None:
        daily_query = daily_query.filter(InventoryItem.supplier_id == supplier_id)

    daily_rows = daily_query.order_by(InventoryMovement.timestamp.asc(), InventoryMovement.id.asc()).all()

    return {
        "period": {
            "start_date": period_start,
            "end_date": period_end,
            "timezone": "UTC",
        },
        "overview": {
            "movement_count": movement_count,
            "stock_in_movement_count": stock_in_movement_count,
            "stock_out_movement_count": stock_out_movement_count,
            "invalid_quantity_records_count": invalid_quantity_count,
            "stock_consumed_by_unit": [
                {"unit": unit, "quantity": round(quantity, 3)}
                for unit, quantity in sorted(consumed_by_unit.items())
            ],
            "stock_received_by_unit": [
                {"unit": unit, "quantity": round(quantity, 3)}
                for unit, quantity in sorted(received_by_unit.items())
            ],
            "most_consumed_items": item_rows[:5],
        },
        "consumption_by_item": item_rows,
        "consumption_by_category": category_rows,
        "available_items": [
            {"item_id": item_id, "item_name": item_name}
            for item_id, item_name in sorted(
                {(row.item_id, row.item_name or f"Item #{row.item_id}") for row in rows},
                key=lambda item: item[1].lower(),
            )
        ],
        "available_categories": sorted({
            (row.item_category or "General") for row in rows
        }),
        "available_suppliers": [
            {"supplier_id": supplier_id, "supplier_name": supplier_name}
            for supplier_id, supplier_name in sorted(
                {(row.supplier_id, row.supplier_name) for row in rows if row.supplier_id is not None and row.supplier_name},
                key=lambda item: item[1].lower(),
            )
        ],
        "recent_movements": [
            {
                "movement_id": row.id,
                "item_id": row.item_id,
                "item_name": row.item_name or f"Item #{row.item_id}",
                "movement_type": row.movement_type,
                "quantity": float(row.quantity) if _valid_quantity(row.quantity) else 0.0,
                "unit": (row.item_unit or "units").strip() or "units",
                "purpose": row.purpose,
                "block_id": row.block_id,
                "recorded_by_name": row.recorded_by_name,
                "timestamp": row.timestamp,
            }
            for row in reversed(rows[-50:])
        ],
        "trends": _build_trends(daily_rows, period_start, period_end),
        "cost_analytics_available": False,
        "cost_analytics_note": (
            "Cost analytics are unavailable because the existing inventory item and "
            "movement records do not store reliable purchase prices or movement costs."
        ),
        "data_quality_notes": [
            "Only recorded stock movement history is included. Opening quantities stored directly on inventory items are not historical movement records.",
            "Movement records do not snapshot the unit or supplier at the time of movement; reports use the inventory item current unit and currently linked supplier.",
            "Consumption and received totals are separated by unit. Different units are never added together.",
        ],
        "filters": {
            "category": category,
            "item_id": item_id,
            "movement_type": movement_type,
            "supplier_id": supplier_id,
            "role_scope": "supervised_blocks" if role == "supervisor" else "estate",
        },
    }
