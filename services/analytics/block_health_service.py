from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.dependencies.auth import normalize_role
from app.db.models.block_activity_log import BlockActivityLog
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.db.models.worker import Worker


HEALTH_LOOKBACK_DAYS = 30
LOW_WORKER_COVERAGE_THRESHOLD = 2
MANAGEMENT_ROLES = {"admin", "manager", "estate manager", "supervisor"}
HEALTHY_DISEASE_LABEL = "healthy leaf"


def _health_status(detections: list[tuple]) -> tuple[str, str]:
    if not detections:
        return (
            "Insufficient Data",
            f"No disease detections were recorded in the last {HEALTH_LOOKBACK_DAYS} days.",
        )

    disease_rows = [
        row for row in detections
        if (row.disease_name or "").strip().lower() != HEALTHY_DISEASE_LABEL
    ]
    if not disease_rows:
        return (
            "Healthy",
            "All recorded detections in the review window were classified as Healthy leaf.",
        )

    highest_confidence = max(float(row.confidence_score or 0.0) for row in disease_rows)
    if highest_confidence >= 0.85:
        return (
            "Critical",
            "At least one non-healthy detection in the review window has confidence of 85% or higher.",
        )
    if highest_confidence >= 0.60:
        return (
            "Disease Alert",
            "At least one non-healthy detection in the review window has confidence from 60% to below 85%.",
        )
    return (
        "Moderate",
        "Non-healthy detections exist, but their confidence scores are below 60%.",
    )


def get_plantation_block_health(
    db: Session,
    current_user: User,
    block_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    role = normalize_role(current_user.role)
    if role not in MANAGEMENT_ROLES:
        raise PermissionError("You do not have permission to view plantation block health.")

    today = datetime.now(timezone.utc).date()
    window_start = today - timedelta(days=HEALTH_LOOKBACK_DAYS - 1)
    health_start_at = datetime.combine(window_start, datetime.min.time())
    health_end_exclusive = datetime.combine(today + timedelta(days=1), datetime.min.time())
    selected_start = start_date or window_start
    selected_end = end_date or today
    if selected_start > selected_end:
        raise ValueError("start_date must be on or before end_date.")
    selected_start_at = datetime.combine(selected_start, datetime.min.time())
    selected_end_exclusive = datetime.combine(selected_end + timedelta(days=1), datetime.min.time())

    block_query = db.query(PlantationBlock)
    if role == "supervisor":
        supervised_ids = [
            row[0]
            for row in db.query(PlantationBlock.id)
            .filter(PlantationBlock.supervisor_id == current_user.id)
            .order_by(PlantationBlock.id.asc())
            .all()
        ]
        block_query = (
            block_query.filter(PlantationBlock.id.in_(supervised_ids))
            if supervised_ids
            else block_query.filter(PlantationBlock.id == -1)
        )

    if block_id is not None:
        requested_block = db.query(PlantationBlock.id).filter(
            PlantationBlock.id == block_id
        ).first()
        if not requested_block:
            raise LookupError("Plantation block not found.")
        if role == "supervisor" and block_id not in supervised_ids:
            raise PermissionError("You are not authorized to view this plantation block.")
        block_query = block_query.filter(PlantationBlock.id == block_id)

    blocks = block_query.order_by(PlantationBlock.id.asc()).all()

    # Unassigned workers are an estate-wide figure; do not expose it to
    # supervisors whose visibility is limited to their supervised blocks.
    unassigned_worker_count = None
    if role != "supervisor":
        unassigned_worker_count = (
            db.query(func.count(Worker.id))
            .filter(Worker.assigned_block.is_(None))
            .scalar()
            or 0
        )

    results = []
    for block in blocks:
        supervisor = (
            db.query(User).filter(User.id == block.supervisor_id).first()
            if block.supervisor_id is not None
            else None
        )

        worker_rows = (
            db.query(Worker.id, User.status)
            .join(User, User.id == Worker.id)
            .filter(Worker.assigned_block == block.id)
            .all()
        )
        total_workers = len(worker_rows)
        active_workers = sum(
            1 for row in worker_rows
            if (row.status or "").strip().lower() == "active"
        )

        detection_query = (
            db.query(
                DiseaseDetection.id.label("detection_id"),
                DiseaseDetection.timestamp.label("detected_at"),
                DiseaseDetection.confidence_score.label("confidence_score"),
                Disease.name.label("disease_name"),
            )
            .join(Disease, Disease.id == DiseaseDetection.disease_id)
            .filter(DiseaseDetection.block_id == block.id)
        )
        # Keep the established 30-day window for health classification.
        health_detection_rows = (
            detection_query
            .filter(
                DiseaseDetection.timestamp >= health_start_at,
                DiseaseDetection.timestamp < health_end_exclusive,
            )
            .order_by(DiseaseDetection.timestamp.desc(), DiseaseDetection.id.desc())
            .all()
        )
        # The selected global range controls the historical detail list only.
        selected_detection_count = (
            detection_query
            .filter(
                DiseaseDetection.timestamp >= selected_start_at,
                DiseaseDetection.timestamp < selected_end_exclusive,
            )
            .count()
        )
        selected_detection_rows = (
            detection_query
            .filter(
                DiseaseDetection.timestamp >= selected_start_at,
                DiseaseDetection.timestamp < selected_end_exclusive,
            )
            .order_by(DiseaseDetection.timestamp.desc(), DiseaseDetection.id.desc())
            .limit(10)
            .all()
        )

        health_status, health_reason = _health_status(health_detection_rows)
        recent_detections = [
            {
                "detection_id": int(row.detection_id),
                "disease_name": row.disease_name,
                "detected_at": row.detected_at,
                "confidence_score": float(row.confidence_score or 0.0),
                "is_healthy": (row.disease_name or "").strip().lower() == HEALTHY_DISEASE_LABEL,
            }
            for row in selected_detection_rows[:10]
        ]

        harvest_rows = (
            db.query(HarvestRecord)
            .filter(HarvestRecord.block_id == block.id)
            .order_by(HarvestRecord.date.desc(), HarvestRecord.id.desc())
            .limit(5)
            .all()
        )
        activity_rows = (
            db.query(BlockActivityLog)
            .filter(BlockActivityLog.block_id == block.id)
            .order_by(BlockActivityLog.timestamp.desc(), BlockActivityLog.id.desc())
            .limit(5)
            .all()
        )

        results.append({
            "block_id": int(block.id),
            "area": float(block.area or 0.0),
            "tea_variety": block.tea_variety,
            "supervisor_id": block.supervisor_id,
            "supervisor_name": supervisor.name if supervisor else "Unassigned",
            "health_status": health_status,
            "health_status_reason": health_reason,
            "recent_detection_count": len(health_detection_rows),
            "selected_detection_count": selected_detection_count,
            "latest_detection": (
                {
                    "detection_id": int(health_detection_rows[0].detection_id),
                    "disease_name": health_detection_rows[0].disease_name,
                    "detected_at": health_detection_rows[0].detected_at,
                    "confidence_score": float(health_detection_rows[0].confidence_score or 0.0),
                    "is_healthy": (health_detection_rows[0].disease_name or "").strip().lower() == HEALTHY_DISEASE_LABEL,
                }
                if health_detection_rows else None
            ),
            "recent_detections": recent_detections,
            "worker_coverage": {
                "total_assigned_workers": total_workers,
                "active_assigned_workers": active_workers,
                "low_coverage": total_workers < LOW_WORKER_COVERAGE_THRESHOLD,
                "threshold": LOW_WORKER_COVERAGE_THRESHOLD,
            },
            "recent_harvests": [
                {
                    "record_id": int(row.id),
                    "harvest_date": row.date,
                    "quantity_kg": (
                        float(row.quantity_kg)
                        if row.quantity_kg is not None
                        else None
                    ),
                    "status": row.status,
                }
                for row in harvest_rows
            ],
            "recent_activities": [
                {
                    "activity_id": int(row.id),
                    "title": row.title,
                    "operator": row.operator,
                    "timestamp": row.timestamp,
                }
                for row in activity_rows
            ],
        })

    return {
        "generated_at": datetime.now(timezone.utc),
        "lookback_days": HEALTH_LOOKBACK_DAYS,
        "detection_window_start": window_start,
        "detection_window_end": today,
        "selected_date_start": selected_start,
        "selected_date_end": selected_end,
        "map_type": "non_geographic_block_overview",
        "geographic_map_available": False,
        "geographic_map_note": (
            "PlantationBlock records do not contain latitude, longitude, or boundary geometry. "
            "This view is an interactive block overview, not a geographic map."
        ),
        "low_worker_coverage_threshold": LOW_WORKER_COVERAGE_THRESHOLD,
        "total_blocks": len(results),
        "total_unassigned_workers": (
            int(unassigned_worker_count)
            if unassigned_worker_count is not None
            else None
        ),
        "blocks": results,
        "health_status_rules": [
            "Insufficient Data: no block-linked disease detections in the last 30 days.",
            "Healthy: all detections in the last 30 days are labelled Healthy leaf.",
            "Moderate: at least one non-healthy detection exists and the highest such confidence is below 60%.",
            "Disease Alert: the highest non-healthy confidence is from 60% to below 85%.",
            "Critical: the highest non-healthy confidence is 85% or higher.",
            "When multiple non-healthy detections exist, the highest confidence determines the block status.",
        ],
        "data_quality_notes": [
            "Health status is an indicator derived from recorded AI detections, not a complete agronomic assessment.",
            "Only detections linked to a plantation block are included; unassigned detections are excluded.",
            "Worker coverage uses Worker assignments and active User account status.",
            "Unassigned worker totals are shown only to estate-level roles; supervisor views do not expose estate-wide unassigned worker counts.",
            "Area units are not defined in the PlantationBlock model and are therefore not labelled as hectares.",
            "Geographic coordinates and boundary geometry are not stored for plantation blocks.",
        ],
    }
