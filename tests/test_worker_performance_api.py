from datetime import date, datetime, time
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.api.routes.analytics.worker_performance import router
from app.db.database import Base, get_db
from app.db.models.attendance import Attendance
from app.db.models.harvest_record import HarvestRecord
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task, TaskWorker
from app.db.models.user import User
from app.db.models.worker import Worker


class WorkerPerformanceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        cls.Session = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        Base.metadata.create_all(bind=cls.engine)
        cls.app = FastAPI()
        cls.app.include_router(router, prefix="/api/analytics")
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
        self.manager = User(id=1, name="Manager", email="manager-wp@test.local", password="test", role="Manager", status="active")
        self.supervisor = User(id=2, name="Supervisor", email="supervisor-wp@test.local", password="test", role="Supervisor", status="active")
        self.other_supervisor = User(id=3, name="Other Supervisor", email="other-supervisor-wp@test.local", password="test", role="Supervisor", status="active")
        self.worker = User(id=4, name="Worker", email="worker-wp@test.local", password="test", role="Worker", status="active")
        self.other_worker = User(id=5, name="Other Worker", email="other-worker-wp@test.local", password="test", role="Worker", status="active")
        self.db.add_all([self.manager, self.supervisor, self.other_supervisor, self.worker, self.other_worker])
        self.db.flush()
        self.db.add_all([PlantationBlock(id=11, area=5, supervisor_id=2), PlantationBlock(id=22, area=7, supervisor_id=3)])
        self.db.flush()
        self.db.add_all([
            Worker(id=4, name="Worker", NIC=199901010001, dob=date(1999, 1, 1), address="Line 1", email="worker-wp@test.local", phone_num=771111111, assigned_block=11, password="test"),
            Worker(id=5, name="Other Worker", NIC=199902020002, dob=date(1999, 2, 2), address="Line 2", email="other-worker-wp@test.local", phone_num=772222222, assigned_block=22, password="test"),
        ])
        self.db.flush()
        tasks = [
            Task(id=101, description="Harvest", created_by=1, plantation_block_id=11, status="COMPLETED", priority="HIGH", created_at=datetime(2026, 12, 10, 8)),
            Task(id=102, description="Weeding", created_by=1, plantation_block_id=11, status="IN PROGRESS", priority="MEDIUM", created_at=datetime(2026, 12, 11, 9)),
            Task(id=103, description="Fertilizing", created_by=1, plantation_block_id=22, status="PENDING", priority="LOW", created_at=datetime(2026, 12, 12, 9)),
        ]
        self.db.add_all(tasks)
        self.db.flush()
        self.db.add_all([TaskWorker(task_id=101, worker_id=4), TaskWorker(task_id=102, worker_id=4), TaskWorker(task_id=103, worker_id=5)])
        self.db.add_all([
            Attendance(id=201, worker_id=4, Date=date(2026, 12, 10), check_in_time=time(7, 55), assigned_block_id=11, status="On-time"),
            Attendance(id=202, worker_id=4, Date=date(2026, 12, 11), check_in_time=time(8, 20), assigned_block_id=11, status="Late"),
            Attendance(id=203, worker_id=5, Date=date(2026, 12, 12), check_in_time=time(8), assigned_block_id=22, status="Absent"),
        ])
        self.db.add_all([
            HarvestRecord(id=301, block_id=11, date=date(2026, 12, 10), quantity_kg=25, status="VERIFIED"),
            HarvestRecord(id=302, block_id=22, date=date(2026, 12, 12), quantity_kg=40, status="VERIFIED"),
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

    def test_manager_receives_estate_metrics_and_attendance_rate_is_na(self):
        response = self.client.get("/api/analytics/worker-performance", params={"start_date": "2026-12-01", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["summary"]["total_assigned_tasks"], 3)
        self.assertEqual(data["summary"]["completed_tasks"], 1)
        self.assertEqual(data["attendance"]["present_days"], 2)
        self.assertEqual(data["attendance"]["absent_days"], 1)
        self.assertIsNone(data["attendance"]["total_working_days"])
        self.assertIsNone(data["attendance"]["attendance_percentage"])
        self.assertEqual(len(data["block_productivity"]), 2)

    def test_supervisor_scope_excludes_other_block_data(self):
        self.current_user = self.supervisor
        response = self.client.get("/api/analytics/worker-performance")
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual([row["worker_id"] for row in data["worker_performance"]], [4])
        self.assertEqual(data["summary"]["total_assigned_tasks"], 2)
        self.assertEqual(data["attendance"]["recorded_days"], 2)
        self.assertEqual([row["block_id"] for row in data["block_productivity"]], [11])

    def test_manager_supervisor_filter_scopes_attendance(self):
        response = self.client.get("/api/analytics/worker-performance", params={"supervisor_id": 2})
        self.assertEqual(response.status_code, 200, msg=response.text)
        self.assertEqual(response.json()["attendance"]["recorded_days"], 2)

    def test_supervisor_cannot_select_other_supervisors_block(self):
        self.current_user = self.supervisor
        response = self.client.get("/api/analytics/worker-performance", params={"block_id": 22})
        self.assertEqual(response.status_code, 404)

    def test_worker_is_forbidden(self):
        self.current_user = self.worker
        self.assertEqual(self.client.get("/api/analytics/worker-performance").status_code, 403)

    def test_invalid_date_range_is_rejected(self):
        response = self.client.get("/api/analytics/worker-performance", params={"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
