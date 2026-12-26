from fastapi import APIRouter

from app.api.routes.detection.detection import router as detection_router
from app.api.routes.users.auth import router as auth_router
from app.api.routes.users.users import router as users_router
from app.api.routes.blocks.blocks import router as blocks_router
from app.api.routes.workers.workers import router as workers_router
from app.api.routes.tasks.tasks import router as tasks_router
from app.api.routes.attendance.attendance import router as attendance_router
from app.api.routes.users.test_auth import router as test_auth_router
from app.api.routes.suppliers.suppliers import router as suppliers_router
from app.api.routes.inventory.items import router as inventory_items_router
from app.api.routes.inventory.movements import router as inventory_movements_router
from app.api.routes.dashboard.dashboard import router as dashboard_router
from app.api.routes.analytics.disease_analytics import router as analytics_router
from app.api.routes.analytics.overview import router as overview_analytics_router
from app.api.routes.analytics.yield_analytics import router as yield_analytics_router
from app.api.routes.analytics.inventory_analytics import router as inventory_analytics_router
from app.api.routes.analytics.worker_performance import router as worker_performance_router
from app.api.routes.analytics.block_health import router as block_health_router
from app.api.routes.analytics.exportable_reports import router as exportable_reports_router
from app.api.routes.inventory.inventory import inventory_router, suppliers_router
from app.api.routes.users.activity_logs import router as activity_logs_router


api_router = APIRouter()

api_router.include_router(
    test_auth_router,
    prefix="/auth",
    tags=["Authentication"]
)

api_router.include_router(
    detection_router,
    prefix="/detection",
    tags=["Disease Detection"]
)

api_router.include_router(
    auth_router,
    prefix="/auth",
    tags=["Authentication"]
)

api_router.include_router(
    users_router,
    prefix="/users",
    tags=["Users"]
)

api_router.include_router(
    blocks_router,
    prefix="/blocks",
    tags=["Plantation Blocks"]
)

api_router.include_router(
    workers_router,
    prefix="/workers",
    tags=["Workers"]
)

api_router.include_router(
    tasks_router,
    prefix="/tasks",
    tags=["Tasks"]
)

api_router.include_router(
    attendance_router,
    prefix="/attendance",
    tags=["Attendance"]
)

api_router.include_router(
    suppliers_router,
    prefix="/suppliers",
    tags=["Suppliers"]
)

api_router.include_router(
    inventory_items_router,
    prefix="/inventory/items",
    tags=["Inventory Items"]
)

api_router.include_router(
    inventory_movements_router,
    prefix="/inventory/movements",
    tags=["Inventory Movements"]
)

api_router.include_router(
    dashboard_router,
    prefix="/dashboard",
    tags=["Dashboard"]
)

api_router.include_router(
    activity_logs_router,
    prefix="/activity-logs",
    tags=["Activity Logs"]
)

api_router.include_router(
    analytics_router,
    prefix="/analytics",
    tags=["Disease Analytics"]
)

api_router.include_router(
    overview_analytics_router,
    prefix="/analytics",
    tags=["Analytics Overview"]
)

api_router.include_router(
    yield_analytics_router,
    prefix="/analytics",
    tags=["Yield & Productivity Analytics"]
)

api_router.include_router(
    inventory_analytics_router,
    prefix="/analytics",
    tags=["Inventory Consumption Analytics"]
)

api_router.include_router(
    worker_performance_router,
    prefix="/analytics",
    tags=["Worker Performance Analytics"]
)

api_router.include_router(
    block_health_router,
    prefix="/analytics",
    tags=["Plantation Block Health"]
)

api_router.include_router(
    exportable_reports_router,
    prefix="/analytics",
    tags=["Exportable Analytics Reports"]
)

api_router.include_router(
    inventory_router,
    prefix="/inventory",
    tags=["Inventory"]
)

api_router.include_router(
    suppliers_router,
    prefix="/suppliers",
    tags=["Suppliers"]
)
