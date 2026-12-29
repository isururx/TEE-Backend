from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies.auth import OPERATIONS_ROLES, require_roles
from app.db.database import get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.user import User
from app.services.analytics.exportable_reports_service import generate_analytics_export


router = APIRouter()


@router.get(
    "/export",
    summary="Generate an analytics report as PDF or Excel",
    responses={
        200: {
            "content": {
                "application/pdf": {},
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {},
            }
        }
    },
)
def export_analytics_report(
    report_type: str = Query(..., description="overview, yield, inventory, worker, or block_health"),
    export_format: str = Query(..., description="pdf or xlsx"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    block_id: Optional[int] = Query(None, ge=1),
    worker_id: Optional[int] = Query(None, ge=1),
    supervisor_id: Optional[int] = Query(None, ge=1),
    category: Optional[str] = Query(None, min_length=1, max_length=100),
    item_id: Optional[int] = Query(None, ge=1),
    movement_type: Optional[str] = Query(None),
    supplier_id: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    try:
        content, media_type, filename = generate_analytics_export(
            db=db,
            current_user=current_user,
            report_type=report_type.strip().lower(),
            export_format=export_format.strip().lower(),
            start_date=start_date,
            end_date=end_date,
            block_id=block_id,
            worker_id=worker_id,
            supervisor_id=supervisor_id,
            category=category,
            item_id=item_id,
            movement_type=movement_type,
            supplier_id=supplier_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    db.add(
        ActivityLog(
            user_id=current_user.id,
            action="Exported Report",
            details=f"Exported {report_type} report ({export_format.upper()}) by {current_user.name}",
        )
    )
    db.commit()

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
