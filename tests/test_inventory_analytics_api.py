from datetime import datetime
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.api.routes.analytics.inventory_analytics import router as inventory_analytics_router
from app.db.database import Base, get_db
from app.db.models.inventory_items import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.plantation_block import PlantationBlock
from app.db.models.supplier import Supplier
from app.db.models.user import User


class InventoryAnalyticsApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.Session = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        Base.metadata.create_all(bind=cls.engine)

        cls.app = FastAPI()
        cls.app.include_router(inventory_analytics_router, prefix="/api/analytics")
        cls.client = TestClient(cls.app)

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
            id=1, name="Manager", email="inventory-api-manager@test.local",
            password="test", role="Manager", status="active",
        )
        self.supervisor = User(
            id=2, name="Supervisor", email="inventory-api-supervisor@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.worker = User(
            id=3, name="Worker", email="inventory-api-worker@test.local",
            password="test", role="Worker", status="active",
        )
        self.supplier = Supplier(
            id=10, name="Green Supplies", phone_num="000",
            email="inventory-api-supplier@test.local", status="Active",
        )
        self.db.add_all([
            self.manager, self.supervisor, self.worker, self.supplier,
            PlantationBlock(id=21, area=5.0, supervisor_id=2),
            InventoryItem(
                id=31, name="Organic Fertilizer", category="Fertilizers",
                quantity=40, unit="kg", min_threshold=5, supplier_id=10,
            ),
        ])
        self.db.flush()
        self.db.add_all([
            InventoryMovement(
                id=41, item_id=31, movement_type="OUT", quantity=4,
                purpose="Field application", block_id=21, recorded_by=2,
                timestamp=datetime(2026, 12, 5, 8, 30),
            ),
            InventoryMovement(
                id=42, item_id=31, movement_type="IN", quantity=15,
                purpose="Supplier delivery", block_id=None, recorded_by=1,
                timestamp=datetime(2026, 12, 6, 10, 0),
            ),
        ])
        self.db.commit()
        self.current_user = self.manager

        def override_db():
            yield self.db

        def override_user():
            return self.current_user

        self.app.dependency_overrides[get_db] = override_db
        self.app.dependency_overrides[get_current_user] = override_user

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.db.close()

    def test_manager_gets_analytics_response(self):
        response = self.client.get(
            "/api/analytics/inventory-consumption",
            params={"start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["overview"]["movement_count"], 2)
        self.assertEqual(data["overview"]["stock_consumed_by_unit"], [
            {"unit": "kg", "quantity": 4.0},
        ])
        self.assertEqual(data["overview"]["stock_received_by_unit"], [
            {"unit": "kg", "quantity": 15.0},
        ])
        self.assertEqual(data["consumption_by_item"][0]["item_name"], "Organic Fertilizer")
        self.assertEqual(data["available_items"], [
            {"item_id": 31, "item_name": "Organic Fertilizer"},
        ])
        self.assertFalse(data["cost_analytics_available"])

    def test_supervisor_only_sees_assigned_block_movements(self):
        self.current_user = self.supervisor
        response = self.client.get("/api/analytics/inventory-consumption")
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["overview"]["movement_count"], 1)
        self.assertEqual(data["filters"]["role_scope"], "supervised_blocks")
        self.assertEqual(data["available_items"], [
            {"item_id": 31, "item_name": "Organic Fertilizer"},
        ])

    def test_worker_is_forbidden(self):
        self.current_user = self.worker
        response = self.client.get("/api/analytics/inventory-consumption")
        self.assertEqual(response.status_code, 403)

    def test_invalid_movement_filter_is_rejected(self):
        response = self.client.get(
            "/api/analytics/inventory-consumption",
            params={"movement_type": "TRANSFER"},
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_date_range_is_rejected(self):
        response = self.client.get(
            "/api/analytics/inventory-consumption",
            params={"start_date": "2026-12-31", "end_date": "2026-12-01"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
