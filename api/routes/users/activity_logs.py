from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.dependencies.auth import MANAGEMENT_ROLES, require_roles
from app.db.database import get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.user import User

router = APIRouter()

SL_TZ = timezone(timedelta(hours=5, minutes=30))
AVATAR_COLORS = ["#16A34A", "#7C3AED", "#1B5E20", "#0EA5E9", "#F59E0B", "#DC2626"]


def _to_sl_time(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SL_TZ).strftime("%d %b %Y %I:%M:%S %p")


def _infer_action_type(action: str) -> str:
    lower = (action or "").lower()
    if "delete" in lower or "remove" in lower:
        return "delete"
    if "reject" in lower or "hold" in lower or "deactivate" in lower:
        return "reject"
    if "create" in lower or "add" in lower or "register" in lower:
        return "create"
    if "approve" in lower:
        return "approve"
    if "login" in lower:
        return "login"
    if "logout" in lower:
        return "logout"
    if "export" in lower:
        return "export"
    return "update"


def _initials(name: str) -> str:
    parts = [p for p in (name or "SY").split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (name or "SY")[:2].upper()


def _count_online_users(db: Session) -> int:
    """Count users whose latest Login event is newer than their latest Logout event."""
    auth_rows = (
        db.query(ActivityLog.user_id, ActivityLog.action, ActivityLog.timestamp)
        .filter(
            ActivityLog.user_id.isnot(None),
            ActivityLog.action.in_(["Login", "Logout"]),
        )
        .order_by(ActivityLog.timestamp.desc())
        .all()
    )
    latest_by_user = {}
    for uid, action, _ts in auth_rows:
        if uid not in latest_by_user:
            latest_by_user[uid] = action
    return sum(1 for action in latest_by_user.values() if action == "Login")


@router.get("")
def get_activity_logs(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    """Return activity logs and live summary statistics from the database."""
    total_activities = db.query(func.count(ActivityLog.id)).scalar() or 0
    today_start = datetime.combine(date.today(), time.min)
    today_activities = (
        db.query(func.count(ActivityLog.id))
        .filter(ActivityLog.timestamp >= today_start)
        .scalar()
        or 0
    )
    active_users = _count_online_users(db)
    failed_activities = (
        db.query(func.count(ActivityLog.id))
        .filter(
            (ActivityLog.action.ilike("%fail%"))
            | (ActivityLog.action.ilike("%attempt%"))
        )
        .scalar()
        or 0
    )

    rows = (
        db.query(ActivityLog)
        .order_by(ActivityLog.timestamp.desc())
        .limit(200)
        .all()
    )

    logs = []
    for idx, row in enumerate(rows):
        user_name = row.user.name if row.user else "System"
        user_email = row.user.email if row.user else "system@tee.lk"
        user_role = row.user.role if row.user else "Admin"
        action_lower = (row.action or "").lower()
        is_failed = "fail" in action_lower or "attempt" in action_lower
        logs.append(
            {
                "id": row.id,
                "timestamp": _to_sl_time(row.timestamp),
                "user": user_name,
                "email": user_email,
                "initials": _initials(user_name),
                "avatarBg": AVATAR_COLORS[idx % len(AVATAR_COLORS)],
                "role": user_role,
                "action": row.action,
                "actionType": _infer_action_type(row.action),
                "module": "User Management" if "role" in action_lower or "profile" in action_lower or "status" in action_lower or "register" in action_lower else "System",
                "description": row.details or row.action,
                "status": "Failed" if is_failed else "Success",
                "extra": "",
            }
        )

    return {
        "stats": {
            "total_activities": total_activities,
            "today_activities": today_activities,
            "active_users": active_users,
            "failed_activities": failed_activities,
        },
        "logs": logs,
    }


@router.get("/export")
def export_activity_logs_pdf(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    """Export recent activity logs as a downloadable PDF report."""
    db.add(
        ActivityLog(
            user_id=current_user.id,
            action="Exported Activity Logs",
            details=f"Exported activity logs PDF by {current_user.name}",
        )
    )
    db.commit()

    rows = (
        db.query(ActivityLog)
        .order_by(ActivityLog.timestamp.desc())
        .limit(200)
        .all()
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("TEE Estate System - Activity Logs Report", styles["Title"]),
        Spacer(1, 8),
        Paragraph(f"Generated: {_to_sl_time(datetime.utcnow())} (SLST)", styles["Normal"]),
        Spacer(1, 14),
    ]

    table_data = [["Timestamp", "User", "Role", "Action", "Description", "Status"]]
    for row in rows:
        user_name = row.user.name if row.user else "System"
        user_role = row.user.role if row.user else "Admin"
        action_lower = (row.action or "").lower()
        status_str = "Failed" if ("fail" in action_lower or "attempt" in action_lower) else "Success"
        table_data.append(
            [
                _to_sl_time(row.timestamp),
                user_name,
                user_role,
                row.action or "",
                (row.details or row.action or "")[:70],
                status_str,
            ]
        )

    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B5E20")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="activity_logs.pdf"'},
    )
