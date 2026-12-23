from datetime import date
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user
from app.db.database import get_db
from app.main import app


class ExportableReportsApiTests(unittest.TestCase):
    def setUp(self):
        self.current_user = type(
            "User",
            (),
            {"id": 1, "role": "Manager", "status": "active"},
        )()

        def override_db():
            yield object()

        def override_user():
            return self.current_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    @patch(
        "app.api.routes.analytics.exportable_reports.generate_analytics_export",
        return_value=(
            b"%PDF-fake-content",
            "application/pdf",
            "tee_yield_report_2026-12-01_2026-12-23.pdf",
        ),
    )
    def test_pdf_export_returns_attachment_headers(self, export_mock):
        response = self.client.get(
            "/api/analytics/export",
            params={
                "report_type": "yield",
                "export_format": "pdf",
                "start_date": "2026-12-01",
                "end_date": "2026-12-23",
            },
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        self.assertEqual(response.content, b"%PDF-fake-content")
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn(
            'attachment; filename="tee_yield_report_2026-12-01_2026-12-23.pdf"',
            response.headers["content-disposition"],
        )
        export_mock.assert_called_once()

    @patch(
        "app.api.routes.analytics.exportable_reports.generate_analytics_export",
        return_value=(
            b"xlsx-content",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "tee_overview_report_2026-12-01_2026-12-23.xlsx",
        ),
    )
    def test_excel_export_returns_xlsx_content_type(self, export_mock):
        response = self.client.get(
            "/api/analytics/export",
            params={
                "report_type": "overview",
                "export_format": "xlsx",
                "start_date": "2026-12-01",
                "end_date": "2026-12-23",
            },
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        self.assertEqual(
            response.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertTrue(response.headers["content-disposition"].endswith('.xlsx"'))

    def test_invalid_date_parameter_is_rejected_by_fastapi(self):
        response = self.client.get(
            "/api/analytics/export",
            params={
                "report_type": "yield",
                "export_format": "pdf",
                "start_date": "not-a-date",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_missing_required_parameters_are_rejected(self):
        response = self.client.get("/api/analytics/export")
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
