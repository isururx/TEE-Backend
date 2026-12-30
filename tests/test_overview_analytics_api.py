from datetime import date, datetime
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.db.database import Base, get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.block_activity_log import BlockActivityLog
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.harvest_record import HarvestRecord
from app.db.models.inventory_items import InventoryItem
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker
from app.main import app


class OverviewAnalyticsApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.Session = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=cls.engine,
        )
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

        self.admin = User(
            id=1, name="Admin", email="overview-admin@tee.lk",
            password="test", role="Admin", status="active",
        )
        self.manager = User(
            id=2, name="Manager", email="overview-manager@tee.lk",
            password="test", role="Manager", status="active",
        )
        self.supervisor = User(
            id=3, name="Supervisor", email="overview-supervisor@tee.lk",
            password="test", role="Supervisor", status="active",
        )
        self.other_supervisor = User(
            id=4, name="Other Supervisor", email="overview-other@tee.lk",
            password="test", role="Supervisor", status="active",
        )
        self.worker_user = User(
            id=5, name="Worker One", email="overview-worker1@tee.lk",
            password="test", role="Worker", status="active",
        )
        self.other_worker_user = User(
            id=6, name="Worker Two", email="overview-worker2@tee.lk",
            password="test", role="Worker", status="active",
        )
        self.db.add_all([
            self.admin, self.manager, self.supervisor, self.other_supervisor,
            self.worker_user, self.other_worker_user,
            Disease(id=1, name="Brown Blight"),
            Disease(id=2, name="Healthy leaf"),
        ])
        self.db.flush()

        self.block_one = PlantationBlock(id=1, area=10.0, supervisor_id=3)
        self.block_two = PlantationBlock(id=2, area=8.0, supervisor_id=4)
        self.db.add_all([self.block_one, self.block_two])
        self.db.flush()

        self.db.add_all([
            Worker(
                id=5, name="Worker One", NIC=199901010001,
                dob=date(1999, 1, 1), address="Estate Line 1",
                email="overview-worker1@tee.lk", phone_num=771111111,
                assigned_block=1, password="test",
            ),
            Worker(
                id=6, name="Worker Two", NIC=199902020002,
                dob=date(1999, 2, 2), address="Estate Line 2",
                email="overview-worker2@tee.lk", phone_num=772222222,
                assigned_block=2, password="test",
            ),
            InventoryItem(
                id=1, name="Fertilizer", category="Fertilizer",
                quantity=2.0, unit="kg", min_threshold=5.0,
            ),
            HarvestRecord(
                id=1, block_id=1, date=date(2026, 12, 10),
                quantity_kg=25.0, status="VERIFIED",
            ),
            HarvestRecord(
                id=2, block_id=2, date=date(2026, 12, 11),
                quantity_kg=40.0, status="VERIFIED",
            ),
            Task(
                id=1, description="Harvest tea", created_by=2,
                plantation_block_id=1, status="FINISHED",
                priority="HIGH", created_at=datetime(2026, 12, 10, 8, 0),
            ),
            Task(
                id=2, description="Weed clearing", created_by=2,
                plantation_block_id=1, status="IN PROGRESS",
                priority="MEDIUM", created_at=datetime(2026, 12, 10, 9, 0),
            ),
            Task(
                id=3, description="Fertilize block", created_by=2,
                plantation_block_id=2, status="QUEUED",
                priority="LOW", created_at=datetime(2026, 12, 11, 9, 0),
            ),
            DiseaseDetection(
                disease_id=1, user_id=2, block_id=1,
                image_path="test-disease.jpg", confidence_score=0.91,
                timestamp=datetime(2026, 12, 10, 10, 0),
            ),
            DiseaseDetection(
                disease_id=2, user_id=2, block_id=1,
                image_path="test-healthy.jpg", confidence_score=0.99,
                timestamp=datetime(2026, 12, 10, 11, 0),
            ),
            DiseaseDetection(
                disease_id=1, user_id=2, block_id=2,
                image_path="test-other-block.jpg", confidence_score=0.88,
                timestamp=datetime(2026, 12, 11, 12, 0),
            ),
            DiseaseDetection(
                disease_id=1, user_id=2, block_id=1,
                image_path="test-outside-period.jpg", confidence_score=0.88,
                timestamp=datetime(2026, 11, 30, 12, 0),
            ),
            ActivityLog(
                id=1, user_id=2, action="Created task",
                details="Task created", timestamp=datetime(2026, 12, 10, 12, 0),
            ),
            BlockActivityLog(
                id=1, block_id=1, title="Block one activity",
                operator="Supervisor", timestamp=datetime(2026, 12, 10, 13, 0),
            ),
            BlockActivityLog(
                id=2, block_id=2, title="Block two activity",
                operator="Other Supervisor", timestamp=datetime(2026, 12, 11, 13, 0),
            ),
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

    def _params(self):
        return {"start_date": "2026-12-01", "end_date": "2026-12-31"}

    def test_manager_receives_estate_overview_from_database(self):
        response = self.client.get(
            "/api/analytics/overview", params=self._params()
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["role_scope"], "estate")
        self.assertEqual(data["total_active_workers"], 2)
        self.assertEqual(data["disease_detections_this_period"], 3)
        self.assertEqual(data["inventory_alerts"], 1)
        self.assertEqual(data["total_blocks"], 2)
        self.assertEqual(data["total_harvest_kg"], 65.0)
        self.assertEqual(data["task_completion"]["total"], 3)
        self.assertEqual(data["task_completion"]["completed"], 1)
        self.assertEqual(data["task_completion"]["pending"], 1)
        self.assertEqual(data["task_completion"]["in_progress"], 1)
        self.assertEqual(data["task_completion"]["completion_rate"], 33.3)
        self.assertEqual(
            data["estate_health_summary"]["healthy_detections"], 1
        )
        self.assertEqual(
            data["estate_health_summary"]["diseased_detections"], 2
        )
        self.assertGreaterEqual(len(data["recent_activity"]), 2)

    def test_supervisor_only_receives_assigned_block_data(self):
        self.current_user = self.supervisor
        response = self.client.get(
            "/api/analytics/overview", params=self._params()
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["role_scope"], "supervised_blocks")
        self.assertEqual(data["total_blocks"], 1)
        self.assertEqual(data["total_active_workers"], 1)
        self.assertEqual(
            [worker["name"] for worker in data["supervised_workers"]],
            ["Worker One"],
        )
        self.assertEqual(
            [worker["block_id"] for worker in data["supervised_workers"]],
            [1],
        )
        self.assertEqual(data["disease_detections_this_period"], 2)
        self.assertIsNone(data["inventory_alerts"])
        self.assertEqual(data["total_harvest_kg"], 25.0)
        self.assertEqual(data["task_completion"]["total"], 2)
        self.assertEqual(
            [item["action"] for item in data["recent_activity"]],
            ["Block one activity"],
        )
        self.assertNotIn("Block two activity", str(data["recent_activity"]))
        self.assertNotIn("Created task", str(data["recent_activity"]))

    def test_supervisor_cannot_select_another_supervisors_block(self):
        self.current_user = self.supervisor
        response = self.client.get(
            "/api/analytics/overview",
            params={**self._params(), "block_id": 2},
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_filter_to_one_block(self):
        response = self.client.get(
            "/api/analytics/overview",
            params={**self._params(), "block_id": 1},
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["role_scope"], "selected_block")
        self.assertEqual(data["total_blocks"], 1)
        self.assertEqual(data["total_active_workers"], 1)
        self.assertEqual(data["disease_detections_this_period"], 2)
        self.assertIsNone(data["inventory_alerts"])
        self.assertEqual(data["total_harvest_kg"], 25.0)
        self.assertEqual(data["task_completion"]["total"], 2)

    def test_worker_cannot_access_management_overview(self):
        self.current_user = self.worker_user
        response = self.client.get(
            "/api/analytics/overview", params=self._params()
        )
        self.assertEqual(response.status_code, 403)

    def test_invalid_date_range_returns_422(self):
        response = self.client.get(
            "/api/analytics/overview",
            params={"start_date": "2026-12-31", "end_date": "2026-12-01"},
        )
        self.assertEqual(response.status_code, 422)

    def test_supervisor_cannot_access_estate_operations_dashboard_but_can_access_supervisor_dashboard(self):
        self.current_user = self.supervisor
        ops_response = self.client.get("/api/dashboard/operations")
        self.assertEqual(ops_response.status_code, 403)
        sup_response = self.client.get("/api/dashboard/supervisor")
        self.assertEqual(sup_response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
