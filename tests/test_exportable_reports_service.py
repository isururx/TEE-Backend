import unittest
from datetime import date, datetime, timezone
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook

from app.services.analytics import exportable_reports_service as reports


class ExportableReportsServiceTests(unittest.TestCase):
    def setUp(self):
        self.manager = type("User", (), {"role": "Manager"})()
        self.start = date(2026, 12, 1)
        self.end = date(2026, 12, 23)

    @patch.object(reports, "_get_payload", return_value={"total_harvested_quantity_kg": 120.5})
    @patch.object(reports, "_pdf_bytes", return_value=b"%PDF-test")
    def test_pdf_export_returns_pdf_content_type_and_filename(self, pdf_mock, payload_mock):
        content, media_type, filename = reports.generate_analytics_export(
            db=object(),
            current_user=self.manager,
            report_type="yield",
            export_format="pdf",
            start_date=self.start,
            end_date=self.end,
        )
        self.assertEqual(content, b"%PDF-test")
        self.assertEqual(media_type, "application/pdf")
        self.assertEqual(filename, "tee_yield_report_2026-12-01_2026-12-23.pdf")
        payload_mock.assert_called_once()
        pdf_mock.assert_called_once()

    @patch.object(reports, "_get_payload", return_value={"blocks": []})
    @patch.object(reports, "_excel_bytes", return_value=b"PK-test")
    def test_excel_export_returns_xlsx_content_type_and_filename(self, excel_mock, payload_mock):
        content, media_type, filename = reports.generate_analytics_export(
            db=object(),
            current_user=self.manager,
            report_type="block_health",
            export_format="xlsx",
            start_date=self.start,
            end_date=self.end,
        )
        self.assertEqual(content, b"PK-test")
        self.assertEqual(
            media_type,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertEqual(filename, "tee_block_health_report_2026-12-01_2026-12-23.xlsx")
        payload_mock.assert_called_once()
        excel_mock.assert_called_once()

    def test_invalid_report_type_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported report type"):
            reports.generate_analytics_export(
                db=object(),
                current_user=self.manager,
                report_type="unknown",
                export_format="pdf",
                start_date=self.start,
                end_date=self.end,
            )

    def test_invalid_format_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "pdf or xlsx"):
            reports.generate_analytics_export(
                db=object(),
                current_user=self.manager,
                report_type="overview",
                export_format="csv",
                start_date=self.start,
                end_date=self.end,
            )

    def test_reversed_date_range_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "start_date must be on or before end_date"):
            reports.generate_analytics_export(
                db=object(),
                current_user=self.manager,
                report_type="overview",
                export_format="pdf",
                start_date=self.end,
                end_date=self.start,
            )

    def test_flatten_converts_nested_dicts_to_columns(self):
        flattened = reports._flatten({
            "worker": {"id": 7, "name": "Test Worker"},
            "tasks": 3,
        })
        self.assertEqual(flattened, {
            "worker_id": 7,
            "worker_name": "Test Worker",
            "tasks": 3,
        })

    def test_excel_builder_creates_readable_workbook_with_metadata_and_kpis(self):
        generated = datetime(2026, 12, 23, 10, 30, tzinfo=timezone.utc)
        content = reports._excel_bytes(
            "yield",
            "Yield and Productivity Report",
            self.start,
            self.end,
            generated,
            {
                "total_harvested_quantity_kg": 120.5,
                "invalid_quantity_records_count": 1,
                "block_yields": [
                    {"block_id": 4, "harvested_quantity_kg": 120.5}
                ],
            },
        )
        workbook = load_workbook(BytesIO(content), read_only=True)
        self.assertIn("Overview", workbook.sheetnames)
        self.assertIn("Yield by Block", workbook.sheetnames)
        overview = workbook["Overview"]
        self.assertEqual(overview["B2"].value, "Yield and Productivity Report")
        self.assertEqual(overview["B9"].value, 120.5)
        self.assertEqual(workbook["Yield by Block"]["A3"].value, 4)
        workbook.close()

    def test_pdf_builder_returns_pdf_document(self):
        generated = datetime(2026, 12, 23, 10, 30, tzinfo=timezone.utc)
        content = reports._pdf_bytes(
            "yield",
            "Yield and Productivity Report",
            self.start,
            self.end,
            generated,
            {
                "total_harvested_quantity_kg": 120.5,
                "invalid_quantity_records_count": 0,
                "block_yields": [
                    {"block_id": 4, "block_name": "Block <Four>", "harvested_quantity_kg": 120.5}
                ],
            },
        )
        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertGreater(len(content), 500)

    def test_excel_text_formula_prefix_is_neutralized(self):
        self.assertEqual(reports._safe_cell("=1+1"), "'=1+1")
        self.assertEqual(reports._safe_cell("Normal item"), "Normal item")

    @patch.object(reports, "_get_payload", return_value={
        "detection_window_start": date(2026, 11, 24),
        "detection_window_end": date(2026, 12, 23),
        "blocks": [],
    })
    @patch.object(reports, "_pdf_bytes", return_value=b"%PDF-test")
    def test_block_health_export_uses_actual_rolling_detection_window(
        self, pdf_mock, payload_mock
    ):
        content, media_type, filename = reports.generate_analytics_export(
            db=object(),
            current_user=self.manager,
            report_type="block_health",
            export_format="pdf",
            start_date=self.start,
            end_date=self.end,
        )
        self.assertEqual(filename, "tee_block_health_report_2026-11-24_2026-12-23.pdf")
        self.assertEqual(media_type, "application/pdf")
        pdf_mock.assert_called_once()
        self.assertEqual(pdf_mock.call_args.args[2], date(2026, 11, 24))
        self.assertEqual(pdf_mock.call_args.args[3], date(2026, 12, 23))


if __name__ == "__main__":
    unittest.main()
