from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import Any, Optional
import re
from xml.sax.saxutils import escape as xml_escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.analytics.overview_service import get_overview_summary
from app.services.analytics.yield_analytics_service import get_yield_productivity_report
from app.services.analytics.inventory_analytics_service import get_inventory_consumption_analytics
from app.services.analytics.worker_performance_service import get_worker_performance_analytics
from app.services.analytics.block_health_service import get_plantation_block_health


REPORT_TITLES = {
    "overview": "Overview Dashboard Report",
    "yield": "Yield and Productivity Report",
    "inventory": "Inventory Consumption Report",
    "worker": "Worker Performance Report",
    "block_health": "Plantation Block Health Report",
}


def _resolve_period(start_date: Optional[date], end_date: Optional[date]):
    today = datetime.now(timezone.utc).date()
    end = end_date or today
    start = start_date or (end - timedelta(days=29))
    if start > end:
        raise ValueError("start_date must be on or before end_date.")
    return start, end


def _get_payload(
    db,
    current_user,
    report_type: str,
    start_date: date,
    end_date: date,
    block_id: Optional[int] = None,
    worker_id: Optional[int] = None,
    supervisor_id: Optional[int] = None,
    category: Optional[str] = None,
    item_id: Optional[int] = None,
    movement_type: Optional[str] = None,
    supplier_id: Optional[int] = None,
):
    if report_type == "overview":
        return get_overview_summary(db, current_user, start_date, end_date, block_id)
    if report_type == "yield":
        return get_yield_productivity_report(db, current_user, start_date, end_date, block_id)
    if report_type == "inventory":
        return get_inventory_consumption_analytics(
            db, current_user, start_date, end_date,
            category, item_id, movement_type, supplier_id,
        )
    if report_type == "worker":
        return get_worker_performance_analytics(
            db, current_user, start_date, end_date,
            worker_id, block_id, supervisor_id,
        )
    if report_type == "block_health":
        # The existing block-health analytics is intentionally a rolling 30-day view.
        return get_plantation_block_health(
            db, current_user, block_id, start_date, end_date
        )
    raise ValueError("Unsupported report type.")


def _flatten(value: Any, prefix: str = "") -> dict:
    result = {}
    if isinstance(value, dict):
        for key, item in value.items():
            name = f"{prefix}_{key}" if prefix else str(key)
            if isinstance(item, dict):
                result.update(_flatten(item, name))
            elif isinstance(item, (list, tuple)):
                continue
            else:
                result[name] = item
    else:
        result[prefix or "value"] = value
    return result


def _sections(report_type: str, payload: dict):
    sections = []
    if report_type == "overview":
        for key, title in (
            ("inventory_alert_items", "Inventory Alert Items"),
            ("supervised_workers", "Supervised Workers"),
            ("recent_activity", "Recent Activity"),
            ("available_blocks", "Available Blocks"),
        ):
            rows = payload.get(key)
            if rows:
                sections.append((title, rows))
    elif report_type == "yield":
        for key, title in (
            ("block_yields", "Yield by Block"),
            ("daily_trend", "Daily Harvest Trend"),
            ("weekly_trend", "Weekly Harvest Trend"),
            ("monthly_trend", "Monthly Harvest Trend"),
        ):
            rows = payload.get(key)
            if rows:
                sections.append((title, rows))
    elif report_type == "inventory":
        for key, title in (
            ("consumption_by_item", "Consumption by Item"),
            ("consumption_by_category", "Consumption by Category"),
            ("recent_movements", "Recent Stock Movements"),
        ):
            rows = payload.get(key)
            if rows:
                sections.append((title, rows))
        trends = payload.get("trends") or {}
        for key in ("daily", "weekly", "monthly"):
            if trends.get(key):
                sections.append((f"{key.title()} Stock Movement Trend", trends[key]))
    elif report_type == "worker":
        for key, title in (
            ("worker_performance", "Worker Performance"),
            ("attendance_trend", "Attendance and Task Trend"),
            ("block_productivity", "Block-level Harvest Productivity"),
        ):
            rows = payload.get(key)
            if rows:
                sections.append((title, rows))
    elif report_type == "block_health":
        blocks = payload.get("blocks") or []
        if blocks:
            block_rows = []
            detection_rows = []
            harvest_rows = []
            activity_rows = []
            for block in blocks:
                block_rows.append({
                    "block_id": block.get("block_id"),
                    "area": block.get("area"),
                    "tea_variety": block.get("tea_variety"),
                    "supervisor_name": block.get("supervisor_name"),
                    "health_status": block.get("health_status"),
                    "recent_detection_count": block.get("recent_detection_count"),
                    **{
                        f"worker_coverage_{k}": v
                        for k, v in (block.get("worker_coverage") or {}).items()
                    },
                })
                for row in block.get("recent_detections") or []:
                    detection_rows.append({"block_id": block.get("block_id"), **row})
                for row in block.get("recent_harvests") or []:
                    harvest_rows.append({"block_id": block.get("block_id"), **row})
                for row in block.get("recent_activities") or []:
                    activity_rows.append({"block_id": block.get("block_id"), **row})
            sections.append(("Block Health Summary", block_rows))
            if detection_rows:
                sections.append(("Recent Disease Detections", detection_rows))
            if harvest_rows:
                sections.append(("Recent Harvest Records", harvest_rows))
            if activity_rows:
                sections.append(("Recent Block Activities", activity_rows))
    return sections


def _kpis(report_type: str, payload: dict):
    if report_type == "overview":
        return {
            "Active Workers": payload.get("total_active_workers"),
            "Total Blocks": payload.get("total_blocks"),
            "Disease Detections": payload.get("disease_detections_this_period"),
            "Harvested Quantity (kg)": payload.get("total_harvest_kg"),
            "Task Completion Rate (%)": (payload.get("task_completion") or {}).get("completion_rate"),
        }
    if report_type == "yield":
        return {
            "Total Harvested (kg)": payload.get("total_harvested_quantity_kg"),
            "Invalid Quantity Records": payload.get("invalid_quantity_records_count"),
            "Previous Period Change (%)": (payload.get("previous_period") or {}).get("change_percent"),
        }
    if report_type == "inventory":
        overview = payload.get("overview") or {}
        return {
            "Stock Movements": overview.get("movement_count"),
            "Stock IN Movements": overview.get("stock_in_movement_count"),
            "Stock OUT Movements": overview.get("stock_out_movement_count"),
            "Invalid Quantity Records": overview.get("invalid_quantity_records_count"),
        }
    if report_type == "worker":
        summary = payload.get("summary") or {}
        attendance = payload.get("attendance") or {}
        return {
            "Assigned Tasks": summary.get("total_assigned_tasks"),
            "Completed Tasks": summary.get("completed_tasks"),
            "Task Completion Rate (%)": summary.get("task_completion_rate"),
            "Present Attendance Records": attendance.get("present_days"),
            "Absent Attendance Records": attendance.get("absent_days"),
            "Attendance Percentage (%)": attendance.get("attendance_percentage"),
        }
    if report_type == "block_health":
        blocks = payload.get("blocks") or []
        counts = {}
        for block in blocks:
            status = block.get("health_status", "Unknown")
            counts[status] = counts.get(status, 0) + 1
        return {
            "Total Blocks": payload.get("total_blocks"),
            "Healthy Blocks": counts.get("Healthy", 0),
            "Moderate Blocks": counts.get("Moderate", 0),
            "Disease Alert Blocks": counts.get("Disease Alert", 0),
            "Critical Blocks": counts.get("Critical", 0),
            "Insufficient Data Blocks": counts.get("Insufficient Data", 0),
        }
    return {}


def _insights(report_type: str, payload: dict):
    insights = []
    if report_type == "yield":
        total = payload.get("total_harvested_quantity_kg")
        if total is not None:
            insights.append(f"Total recorded harvest for the selected period: {total} kg.")
        if payload.get("invalid_quantity_records_count"):
            insights.append(
                f"{payload['invalid_quantity_records_count']} harvest record(s) had invalid quantities and were excluded from totals."
            )
        if not payload.get("worker_productivity_available"):
            insights.append(payload.get("worker_productivity_note", "Worker-level harvest data is unavailable."))
    elif report_type == "inventory":
        if not payload.get("cost_analytics_available"):
            insights.append(payload.get("cost_analytics_note", "Cost analytics are unavailable."))
        insights.extend(payload.get("data_quality_notes") or [])
    elif report_type == "worker":
        if payload.get("worker_harvest_note"):
            insights.append(payload["worker_harvest_note"])
        if payload.get("team_comparison_note"):
            insights.append(payload["team_comparison_note"])
        insights.extend(payload.get("data_quality_notes") or [])
    elif report_type == "block_health":
        insights.extend(payload.get("health_status_rules") or [])
        insights.extend(payload.get("data_quality_notes") or [])
        if payload.get("geographic_map_note"):
            insights.append(payload["geographic_map_note"])
    elif report_type == "overview":
        summary = payload.get("task_completion") or {}
        insights.append(
            f"Task completion: {summary.get('completed', 0)} of {summary.get('total', 0)} tasks ({summary.get('completion_rate', 0)}%)."
        )
        if payload.get("estate_health_summary", {}).get("note"):
            insights.append(payload["estate_health_summary"]["note"])
    return insights


def _safe_cell(value):
    if isinstance(value, (date, datetime)):
        return value
    if isinstance(value, str):
        # Prevent spreadsheet formula execution when exported text begins
        # with a formula marker or a control character.
        if value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)


def _excel_bytes(report_type: str, title: str, start: date, end: date, generated: datetime, payload: dict):
    workbook = Workbook()
    overview = workbook.active
    overview.title = "Overview"
    overview.append(["TEE System - Analytics Report"])
    overview.append(["Report", title])
    overview.append(["Generated At (UTC)", generated.replace(tzinfo=None)])
    overview.append(["Reporting Period Start", start])
    overview.append(["Reporting Period End", end])
    overview.append(["Report Type", report_type.replace("_", " ").title()])
    overview.append([])
    overview.append(["KPI", "Value"])
    for key, value in _kpis(report_type, payload).items():
        overview.append([key, _safe_cell(value)])
    overview.append([])
    overview.append(["Summary Insights"])
    for insight in _insights(report_type, payload):
        overview.append([insight])

    for cell in overview[1]:
        cell.font = Font(bold=True, color="FFFFFF", size=14)
        cell.fill = PatternFill("solid", fgColor="244062")
    for cell in overview[8]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4472C4")
    for row in overview.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    overview.freeze_panes = "A9"
    overview.column_dimensions["A"].width = 34
    overview.column_dimensions["B"].width = 48
    overview.sheet_view.showGridLines = False

    for section_title, rows in _sections(report_type, payload):
        if not rows:
            continue
        flattened = [_flatten(row) for row in rows]
        headers = list(dict.fromkeys(key for row in flattened for key in row.keys()))
        if not headers:
            continue
        sheet_name = re.sub(r"[\\/*?:\[\]]", "", section_title)[:31] or "Data"
        base, suffix = sheet_name, 1
        while sheet_name in workbook.sheetnames:
            suffix += 1
            sheet_name = f"{base[:27]}_{suffix}"
        sheet = workbook.create_sheet(sheet_name)
        sheet.append([section_title])
        sheet.append(headers)
        for row in flattened:
            sheet.append([_safe_cell(row.get(header)) for header in headers])
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF", size=13)
            cell.fill = PatternFill("solid", fgColor="244062")
        for cell in sheet[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="4472C4")
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.sheet_view.showGridLines = False
        for column_index, header in enumerate(headers, start=1):
            values = [str(header)] + [
                str(row.get(header)) if row.get(header) is not None else ""
                for row in flattened[:100]
            ]
            width = min(max(max((len(value) for value in values), default=10) + 2, 12), 38)
            sheet.column_dimensions[get_column_letter(column_index)].width = width
        for row in sheet.iter_rows(min_row=3):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output.getvalue()


def _pdf_bytes(report_type: str, title: str, start: date, end: date, generated: datetime, payload: dict):
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        title=title,
        author="TEE System",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#244062"),
        fontSize=18,
        leading=22,
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="SmallCell",
        parent=styles["BodyText"],
        fontSize=7,
        leading=9,
        wordWrap="CJK",
    ))
    story = [
        Paragraph("TEE SYSTEM", styles["Heading2"]),
        Paragraph(title, styles["ReportTitle"]),
        Paragraph(
            f"Generated: {generated.strftime('%Y-%m-%d %H:%M UTC')} | "
            f"Reporting period: {start.isoformat()} to {end.isoformat()}",
            styles["Normal"],
        ),
        Spacer(1, 7 * mm),
        Paragraph("Key Performance Indicators", styles["Heading2"]),
    ]

    kpis = list(_kpis(report_type, payload).items())
    if kpis:
        kpi_data = [[Paragraph(f"<b>{key}</b>", styles["SmallCell"]) for key, _ in kpis]]
        kpi_data.append([
            Paragraph("N/A" if value is None else str(value), styles["SmallCell"])
            for _, value in kpis
        ])
        table = Table(kpi_data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9EAF7")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#AAB7C4")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([table, Spacer(1, 6 * mm)])

    story.append(Paragraph("Summary Insights", styles["Heading2"]))
    insights = _insights(report_type, payload)
    if insights:
        for insight in insights:
            story.append(Paragraph("• " + xml_escape(str(insight)), styles["BodyText"]))
    else:
        story.append(Paragraph("No additional summary insights are available.", styles["BodyText"]))

    for section_title, rows in _sections(report_type, payload):
        if not rows:
            continue
        flattened = [_flatten(row) for row in rows]
        headers = list(dict.fromkeys(key for row in flattened for key in row.keys()))
        if not headers:
            continue
        story.extend([Spacer(1, 5 * mm), Paragraph(section_title, styles["Heading2"])])
        table_data = [[Paragraph(f"<b>{xml_escape(header.replace('_', ' ').title())}</b>", styles["SmallCell"]) for header in headers]]
        for row in flattened:
            table_data.append([
                Paragraph(
                    xml_escape(str(_safe_cell(row.get(header)))) if row.get(header) is not None else "—",
                    styles["SmallCell"],
                )
                for header in headers
            ])
        available_width = landscape(A4)[0] - 28 * mm
        column_width = available_width / max(len(headers), 1)
        table = Table(table_data, colWidths=[column_width] * len(headers), repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9EAF7")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#B8C4CE")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(table)

    def add_page_number(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#5B6570"))
        canvas.drawRightString(
            landscape(A4)[0] - 14 * mm,
            9 * mm,
            f"Page {doc.page}",
        )
        canvas.restoreState()

    document.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    output.seek(0)
    return output.getvalue()


def generate_analytics_export(
    db,
    current_user,
    report_type: str,
    export_format: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    block_id: Optional[int] = None,
    worker_id: Optional[int] = None,
    supervisor_id: Optional[int] = None,
    category: Optional[str] = None,
    item_id: Optional[int] = None,
    movement_type: Optional[str] = None,
    supplier_id: Optional[int] = None,
):
    if report_type not in REPORT_TITLES:
        raise ValueError("Unsupported report type.")
    if export_format not in {"pdf", "xlsx"}:
        raise ValueError("Export format must be pdf or xlsx.")

    period_start, period_end = _resolve_period(start_date, end_date)
    payload = _get_payload(
        db, current_user, report_type, period_start, period_end,
        block_id, worker_id, supervisor_id, category, item_id,
        movement_type, supplier_id,
    )
    # Block health is defined by its own rolling detection window, not by
    # arbitrary date filters. Use the actual service window in export metadata.
    if report_type == "block_health":
        actual_start = payload.get("detection_window_start")
        actual_end = payload.get("detection_window_end")
        if isinstance(actual_start, datetime):
            actual_start = actual_start.date()
        if isinstance(actual_end, datetime):
            actual_end = actual_end.date()
        if isinstance(actual_start, date):
            period_start = actual_start
        if isinstance(actual_end, date):
            period_end = actual_end
    generated = datetime.now(timezone.utc)
    title = REPORT_TITLES[report_type]

    if export_format == "pdf":
        content = _pdf_bytes(report_type, title, period_start, period_end, generated, payload)
        media_type = "application/pdf"
        extension = "pdf"
    else:
        content = _excel_bytes(report_type, title, period_start, period_end, generated, payload)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        extension = "xlsx"

    filename = f"tee_{report_type}_report_{period_start.isoformat()}_{period_end.isoformat()}.{extension}"
    return content, media_type, filename
