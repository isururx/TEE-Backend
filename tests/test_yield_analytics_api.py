from datetime import date
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.db.database import Base, get_db
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.main import app


class YieldAnalyticsApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.Session = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        Base.metadata.create_all(bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        Base.metadata.drop_all(bind=cls.engine)
        cls.engine.dispose()

    def setUp(self):
        self.db = self.Session()
        for table in reversed(Base.metadata.sorted_tables):
            self.db.execute(table.delete())
        self.db.commit()

        self.manager = User(
            id=1, name="Manager", email="yield-manager@test.local",
            password="test", role="Manager", status="active",
        )
        self.supervisor = User(
            id=2, name="Supervisor", email="yield-supervisor@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.other_supervisor = User(
            id=3, name="Other Supervisor", email="yield-other@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.worker = User(
            id=4, name="Worker", email="yield-worker@test.local",
            password="test", role="Worker", status="active",
        )
        self.db.add_all([self.manager, self.supervisor, self.other_supervisor, self.worker])
        self.db.flush()
        self.db.add_all([
            PlantationBlock(id=11, area=10.0, supervisor_id=2),
            PlantationBlock(id=12, area=8.0, supervisor_id=3),
            HarvestRecord(id=1, block_id=11, date=date(2026, 12, 2), quantity_kg=10.0, status="VERIFIED"),
            HarvestRecord(id=2, block_id=11, date=date(2026, 12, 3), quantity_kg=15.0, status="VERIFIED"),
            HarvestRecord(id=3, block_id=12, date=date(2026, 12, 3), quantity_kg=40.0, status="VERIFIED"),
            HarvestRecord(id=4, block_id=11, date=date(2026, 11, 30), quantity_kg=20.0, status="VERIFIED"),
        ])
        self.db.commit()
        self.current_user = self.manager

        def override_db():
            yield self.db

        def override_user():
            return self.current_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def params(self):
        return {"start_date": "2026-12-01", "end_date": "2026-12-31"}

    def test_manager_receives_real_estate_yield_and_trends(self):
        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 65.0)
        self.assertEqual(data["previous_period"]["previous_quantity_kg"], 20.0)
        self.assertEqual(data["available_blocks"], [11, 12])
        self.assertEqual(data["block_yields"][0]["harvested_quantity_kg"], 25.0)
        self.assertEqual(data["block_yields"][0]["block_area"], 10.0)
        self.assertEqual(data["block_yields"][0]["area_unit"], "ha")
        self.assertEqual(data["block_yields"][0]["yield_per_hectare"], 2.5)
        self.assertEqual(data["block_yields"][1]["harvested_quantity_kg"], 40.0)
        self.assertEqual(data["block_yields"][1]["harvested_quantity_kg"], 40.0)
        self.assertEqual(data["block_yields"][1]["block_area"], 8.0)
        self.assertEqual(data["block_yields"][1]["area_unit"], "ha")
        self.assertEqual(data["block_yields"][1]["yield_per_hectare"], 5.0)
        self.assertEqual(data["highest_producing_block"]["block_id"], 12)
        self.assertEqual(data["daily_trend"][0]["harvested_quantity_kg"], 0.0)
        self.assertEqual(data["daily_trend"][1]["harvested_quantity_kg"], 10.0)
        self.assertEqual(len(data["daily_trend"]), 31)
        self.assertEqual(data["monthly_trend"][0]["period"], "2026-12")
        self.assertFalse(data["worker_productivity_available"])


    def test_supervisor_only_sees_assigned_block_yield(self):
        self.current_user = self.supervisor
        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 25.0)
        self.assertEqual(data["available_blocks"], [11])
        self.assertEqual([row["block_id"] for row in data["block_yields"]], [11])

    def test_supervisor_cannot_view_another_block(self):
        self.current_user = self.supervisor
        response = self.client.get(
            "/api/analytics/yield-productivity",
            params={**self.params(), "block_id": 12},
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_filter_one_block(self):
        response = self.client.get(
            "/api/analytics/yield-productivity",
            params={**self.params(), "block_id": 11},
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 25.0)
        self.assertEqual(data["filters"]["role_scope"], "selected_block")
        self.assertEqual(data["available_blocks"], [11, 12])


    def test_lowest_producing_block_includes_blocks_with_zero_harvest(self):
        self.db.query(HarvestRecord).filter(HarvestRecord.block_id == 12).delete()
        self.db.commit()
        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["highest_producing_block"]["block_id"], 11)
        self.assertEqual(data["lowest_producing_block"]["block_id"], 12)
        self.assertEqual(data["lowest_producing_block"]["harvested_quantity_kg"], 0.0)

    def test_empty_harvest_period_returns_zero_trends_without_division_error(self):
        self.db.query(HarvestRecord).delete()
        self.db.commit()
        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 0.0)
        self.assertIsNone(data["previous_period"]["change_percent"])
        self.assertEqual(len(data["daily_trend"]), 31)
        self.assertTrue(all(point["harvested_quantity_kg"] == 0 for point in data["daily_trend"]))
        self.assertEqual(len(data["block_yields"]), 2)
        self.assertTrue(all(block["harvested_quantity_kg"] == 0 for block in data["block_yields"]))
        self.assertIsNone(data["highest_producing_block"])
        self.assertIsNone(data["lowest_producing_block"])

    def test_unknown_block_filter_returns_not_found(self):
        response = self.client.get(
            "/api/analytics/yield-productivity",
            params={**self.params(), "block_id": 999},
        )
        self.assertEqual(response.status_code, 404)

    def test_worker_cannot_access_yield_analytics(self):
        self.current_user = self.worker
        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 403)

    def test_invalid_date_range_returns_422(self):
        response = self.client.get(
            "/api/analytics/yield-productivity",
            params={"start_date": "2026-12-31", "end_date": "2026-12-01"},
        )
        self.assertEqual(response.status_code, 422)


    def test_invalid_harvest_quantities_are_excluded_and_counted(self):
        self.db.add_all([
            HarvestRecord(id=5, block_id=11, date=date(2026, 12, 4), quantity_kg=-5.0, status="VERIFIED"),
            HarvestRecord(id=6, block_id=11, date=date(2026, 12, 4), quantity_kg=None, status="VERIFIED"),
            HarvestRecord(id=7, block_id=11, date=date(2026, 12, 4), quantity_kg=float("inf"), status="VERIFIED"),
        ])
        self.db.commit()

        response = self.client.get("/api/analytics/yield-productivity", params=self.params())
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 65.0)
        self.assertEqual(data["invalid_quantity_records_count"], 3)
        self.assertEqual(data["block_yields"][0]["harvested_quantity_kg"], 25.0)


    def test_date_boundaries_and_weekly_monthly_trends_across_year(self):
        self.db.add_all([
            HarvestRecord(id=8, block_id=11, date=date(2026, 12, 28), quantity_kg=5.0, status="VERIFIED"),
            HarvestRecord(id=9, block_id=11, date=date(2027, 1, 1), quantity_kg=7.0, status="VERIFIED"),
            HarvestRecord(id=10, block_id=12, date=date(2027, 1, 4), quantity_kg=11.0, status="VERIFIED"),
        ])
        self.db.commit()

        response = self.client.get(
            "/api/analytics/yield-productivity",
            params={"start_date": "2026-12-28", "end_date": "2027-01-03"},
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_harvested_quantity_kg"], 12.0)
        self.assertEqual(data["daily_trend"][0]["period"], "2026-12-28")
        self.assertEqual(data["daily_trend"][-1]["period"], "2027-01-03")
        self.assertEqual(
            [point["period"] for point in data["weekly_trend"]],
            ["2026-12-28"],
        )
        self.assertEqual(
            [point["period"] for point in data["monthly_trend"]],
            ["2026-12", "2027-01"],
        )
        self.assertEqual(
            [point["harvested_quantity_kg"] for point in data["monthly_trend"]],
            [5.0, 7.0],
        )


if __name__ == "__main__":
    unittest.main()
