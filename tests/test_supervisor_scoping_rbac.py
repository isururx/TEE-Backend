from datetime import date, datetime, timedelta
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.db.database import Base, get_db
from app.db.models.plantation_block import PlantationBlock
from app.db.models.task import Task
from app.db.models.user import User
from app.db.models.worker import Worker
from app.main import app


class SupervisorScopingRbacTestCase(unittest.TestCase):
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

        self.manager = User(id=1, name="Mgr", email="mgr@test.local", password="x", role="manager", status="active")
        self.sup1 = User(id=2, name="Sup One", email="s1@test.local", password="x", role="supervisor", status="active")
        self.sup2 = User(id=3, name="Sup Two", email="s2@test.local", password="x", role="supervisor", status="active")
        self.u1 = User(id=10, name="Worker One", email="w1@test.local", password="x", role="worker", status="active")
        self.u2 = User(id=11, name="Worker Two", email="w2@test.local", password="x", role="worker", status="active")
        self.db.add_all([self.manager, self.sup1, self.sup2, self.u1, self.u2])
        self.db.flush()

        self.db.add_all([
            PlantationBlock(id=1, area=10.0, tea_variety="TRI 2025", supervisor_id=2),
            PlantationBlock(id=2, area=8.0, tea_variety="UPASI-9", supervisor_id=3),
        ])
        self.db.flush()

        self.db.add_all([
            Worker(
                id=10, name="Worker One", NIC=200000001, dob=date(1994, 5, 5),
                address="Addr 1", email="w1@test.local", phone_num=771111111, assigned_block=1, password="x",
            ),
            Worker(
                id=11, name="Worker Two", NIC=200000002, dob=date(1994, 5, 6),
                address="Addr 2", email="w2@test.local", phone_num=772222222, assigned_block=2, password="x",
            ),
        ])
        self.db.flush()

        now = datetime.utcnow()
        self.db.add_all([
            Task(id=1, description="Own Block Task", priority="HIGH", status="QUEUED", created_by=2, plantation_block_id=1, deadline=now + timedelta(days=1)),
            Task(id=2, description="Other Block Task", priority="LOW", status="QUEUED", created_by=3, plantation_block_id=2, deadline=now + timedelta(days=1)),
        ])
        self.db.commit()

        self.current_user = self.sup1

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

    def test_blocks_endpoint_scoped_for_supervisor_and_full_for_manager(self):
        self.current_user = self.sup1
        res = self.client.get("/api/blocks")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([b["id"] for b in res.json()], [1])
        self.assertEqual(self.client.get("/api/blocks/1").status_code, 200)
        self.assertEqual(self.client.get("/api/blocks/2").status_code, 403)
        self.assertEqual(self.client.get("/api/blocks/2/activities").status_code, 403)
        self.assertEqual(self.client.get("/api/blocks/2/harvest-history").status_code, 403)

        self.current_user = self.manager
        mgr_res = self.client.get("/api/blocks")
        self.assertEqual(mgr_res.status_code, 200)
        self.assertEqual(sorted(b["id"] for b in mgr_res.json()), [1, 2])

    def test_workers_endpoint_scoped_for_supervisor_and_full_for_manager(self):
        self.current_user = self.sup1
        res = self.client.get("/api/workers")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([w["id"] for w in res.json()], [10])
        self.assertEqual(self.client.get("/api/workers/10").status_code, 200)
        self.assertEqual(self.client.get("/api/workers/11").status_code, 403)
        self.assertEqual(self.client.get("/api/workers/11/tasks").status_code, 403)
        self.assertEqual(self.client.delete("/api/workers/11").status_code, 403)

        self.current_user = self.manager
        mgr_res = self.client.get("/api/workers")
        self.assertEqual(mgr_res.status_code, 200)
        self.assertEqual(sorted(w["id"] for w in mgr_res.json()), [10, 11])

    def test_tasks_endpoint_scoped_for_supervisor(self):
        self.current_user = self.sup1
        res = self.client.get("/api/tasks")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([t["id"] for t in res.json()], [1])

        metrics = self.client.get("/api/tasks/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertEqual(metrics.json()["pending"], 1)
        self.assertEqual(metrics.json()["critical"], 1)
        self.assertEqual(metrics.json()["workforce"], 1)

        # Cannot update/delete task in another supervisor's block
        self.assertEqual(self.client.put("/api/tasks/2/status", params={"status": "COMPLETED"}).status_code, 403)
        self.assertEqual(self.client.delete("/api/tasks/2").status_code, 403)

        # Cannot create task in another supervisor's block or assign outside worker
        self.assertEqual(
            self.client.post("/api/tasks", json={"description": "Cross block", "block_id": 2, "worker_ids": []}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/tasks", json={"description": "Cross worker", "block_id": 1, "worker_ids": [11]}).status_code,
            403,
        )

        # Manager still sees all tasks
        self.current_user = self.manager
        mgr_res = self.client.get("/api/tasks")
        self.assertEqual(mgr_res.status_code, 200)
        self.assertEqual(sorted(t["id"] for t in mgr_res.json()), [1, 2])


if __name__ == "__main__":
    unittest.main()
