from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies.auth import MANAGEMENT_ROLES, require_roles
from app.db.database import get_db
from app.db.models.user import User
from app.services import activity_log_service

router = APIRouter()


@router.get("")
def get_activity_logs(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    """Return activity logs and live summary statistics from the database."""
    return activity_log_service.get_activity_logs_payload(db)


@router.get("/export")
def export_activity_logs_pdf(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGEMENT_ROLES)),
):
    """Export recent activity logs as a downloadable PDF report."""
    buffer = activity_log_service.build_activity_logs_pdf(db, current_user)
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="activity_logs.pdf"'},
    )
