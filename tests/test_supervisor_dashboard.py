from datetime import date, datetime, time, timedelta
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.db.database import Base, get_db
from app.db.models.attendance import Attendance
from app.db.models.block_activity_log import BlockActivityLog
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.inventory_items import InventoryItem
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker
from app.main import app


class SupervisorDashboardApiTestCase(unittest.TestCase):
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
            id=1, name="Manager", email="manager@test.local", password="x", role="manager", status="active"
        )
        self.supervisor = User(
            id=2, name="Sup One", email="sup1@test.local", password="x", role="supervisor", status="active"
        )
        self.other_supervisor = User(
            id=3, name="Sup Two", email="sup2@test.local", password="x", role="supervisor", status="active"
        )
        self.w1_user = User(
            id=10, name="Worker A", email="wa@test.local", password="x", role="worker", status="active"
        )
        self.w2_user = User(
            id=11, name="Worker B", email="wb@test.local", password="x", role="worker", status="active"
        )
        self.w3_user = User(
            id=12, name="Worker C", email="wc@test.local", password="x", role="worker", status="active"
        )
        self.w_other_user = User(
            id=13, name="Other Worker", email="wo@test.local", password="x", role="worker", status="active"
        )
        self.db.add_all([
            self.manager, self.supervisor, self.other_supervisor,
            self.w1_user, self.w2_user, self.w3_user, self.w_other_user,
        ])
        self.db.flush()

        self.block_1 = PlantationBlock(id=1, area=10.0, tea_variety="TRI 2025", supervisor_id=2)
        self.block_2 = PlantationBlock(id=2, area=8.5, tea_variety="UPASI-9", supervisor_id=3)
        self.db.add_all([self.block_1, self.block_2])
        self.db.flush()

        self.w1 = Worker(
            id=10, name="Worker A", NIC=100000001, dob=date(1995, 1, 1),
            address="Addr 1", email="wa@test.local", phone_num=770000001, assigned_block=1, password="x",
        )
        self.w2 = Worker(
            id=11, name="Worker B", NIC=100000002, dob=date(1995, 1, 2),
            address="Addr 2", email="wb@test.local", phone_num=770000002, assigned_block=1, password="x",
        )
        self.w3 = Worker(
            id=12, name="Worker C", NIC=100000003, dob=date(1995, 1, 3),
            address="Addr 3", email="wc@test.local", phone_num=770000003, assigned_block=1, password="x",
        )
        self.w_other = Worker(
            id=13, name="Other Worker", NIC=100000004, dob=date(1995, 1, 4),
            address="Addr 4", email="wo@test.local", phone_num=770000004, assigned_block=2, password="x",
        )
        self.db.add_all([self.w1, self.w2, self.w3, self.w_other])
        self.db.flush()

        today = date.today()
        self.db.add_all([
            Attendance(id=1, worker_id=10, Date=today, check_in_time=time(7, 30), assigned_block_id=1, status="Present"),
            Attendance(id=2, worker_id=11, Date=today, check_in_time=time(7, 30), assigned_block_id=1, status="Absent"),
        ])

        now = datetime.utcnow()
        self.db.add_all([
            Task(
                id=1, description="Spray Block 1", priority="HIGH", status="QUEUED",
                created_by=2, plantation_block_id=1, deadline=now - timedelta(days=1),
            ),
            Task(
                id=2, description="Harvest Block 1", priority="MEDIUM", status="COMPLETED",
                created_by=2, plantation_block_id=1, deadline=now + timedelta(days=1),
            ),
            Task(
                id=3, description="Other Block Task", priority="LOW", status="QUEUED",
                created_by=3, plantation_block_id=2, deadline=now + timedelta(days=2),
            ),
        ])

        blight = Disease(id=1, name="Blister Blight", description="Fungal")
        healthy = Disease(id=2, name="Healthy Leaf", description="Healthy")
        self.db.add_all([blight, healthy])
        self.db.flush()

        self.db.add_all([
            DiseaseDetection(disease_id=1, user_id=2, block_id=1, image_path="a.jpg", confidence_score=0.92, timestamp=now),
            DiseaseDetection(disease_id=2, user_id=2, block_id=1, image_path="b.jpg", confidence_score=0.98, timestamp=now),
            DiseaseDetection(disease_id=1, user_id=3, block_id=2, image_path="c.jpg", confidence_score=0.88, timestamp=now),
        ])

        self.db.add_all([
            BlockActivityLog(block_id=1, title="Pruning completed", operator="Sup One", timestamp=now),
            BlockActivityLog(block_id=2, title="Other block spraying", operator="Sup Two", timestamp=now),
        ])

        self.db.add_all([
            InventoryItem(name="Urea", category="Fertilizers", quantity=0, min_threshold=20, unit="kg"),
            InventoryItem(name="Copper Fungicide", category="Fungicides", quantity=5, min_threshold=15, unit="kg"),
            InventoryItem(name="Sprayer Nozzle", category="Equipment", quantity=50, min_threshold=5, unit="units"),
        ])
        self.db.commit()

        self.current_user = self.supervisor

        def override_get_db():
            yield self.db

        def override_get_current_user():
            return self.current_user

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = override_get_current_user
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def test_supervisor_receives_only_assigned_block_data(self):
        response = self.client.get("/api/dashboard/supervisor")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["role_scope"], "supervised_blocks")
        self.assertEqual([b["id"] for b in data["assigned_blocks"]], [1])
        self.assertEqual(data["assigned_blocks"][0]["health_status"], "Attention Needed")
        self.assertEqual(data["assigned_blocks"][0]["disease_alert_count"], 1)

        worker_names = [w["name"] for w in data["workers"]]
        self.assertEqual(sorted(worker_names), ["Worker A", "Worker B", "Worker C"])
        self.assertNotIn("Other Worker", worker_names)

        att = data["attendance_summary"]
        self.assertEqual(att["total_workers"], 3)
        self.assertEqual(att["present_today"], 1)
        self.assertEqual(att["absent_today"], 1)
        self.assertEqual(att["unmarked_today"], 1)
        self.assertEqual(att["attendance_percentage"], 33)

        self.assertEqual(data["task_summary"]["total"], 2)
        self.assertEqual(data["task_summary"]["pending"], 1)
        self.assertEqual(data["task_summary"]["completed"], 1)
        self.assertEqual(data["task_summary"]["overdue"], 1)
        self.assertEqual(
            sorted(t["title"] for t in data["assigned_tasks"]),
            ["Harvest Block 1", "Spray Block 1"],
        )

        self.assertEqual(len(data["disease_alerts"]), 1)
        self.assertEqual(data["disease_alerts"][0]["block_id"], 1)
        self.assertEqual(data["disease_alerts"][0]["disease_name"], "Blister Blight")

        self.assertEqual([a["title"] for a in data["recent_activities"]], ["Pruning completed"])

        stock = data["inventory_alerts"]
        self.assertEqual(stock["total"], 2)
        self.assertEqual(stock["out_of_stock_count"], 1)
        self.assertEqual(stock["low_stock_count"], 1)

    def test_supervisor_blocked_from_manager_operations_and_supplier_mutations(self):
        self.current_user = self.supervisor
        self.assertEqual(self.client.get("/api/dashboard/operations").status_code, 403)
        self.assertEqual(
            self.client.post("/api/dashboard/suppliers", json={"name": "Bad Sup"}).status_code,
            403,
        )
        self.assertEqual(self.client.delete("/api/dashboard/suppliers/1").status_code, 403)

    def test_manager_can_access_operations_dashboard(self):
        self.current_user = self.manager
        self.assertEqual(self.client.get("/api/dashboard/operations").status_code, 200)

    def test_worker_cannot_access_supervisor_dashboard(self):
        self.current_user = self.w1_user
        self.assertEqual(self.client.get("/api/dashboard/supervisor").status_code, 403)

    def test_invalid_date_range_returns_422(self):
        response = self.client.get(
            "/api/dashboard/supervisor",
            params={"start_date": "2026-12-31", "end_date": "2026-12-01"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
