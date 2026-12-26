from datetime import datetime, timedelta
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies.auth import get_current_user
from app.db.database import Base, get_db
from app.db.models.detection import DiseaseDetection
from app.db.models.disease import Disease
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.main import app


class BlockHealthApiTestCase(unittest.TestCase):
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

        self.manager = User(
            id=1, name="Block Health Manager",
            email="block-health-manager@test.local",
            password="test", role="Manager", status="active",
        )
        self.supervisor = User(
            id=2, name="Block Health Supervisor",
            email="block-health-supervisor@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.other_supervisor = User(
            id=3, name="Other Block Supervisor",
            email="other-block-supervisor@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.worker = User(
            id=4, name="Block Health Worker",
            email="block-health-worker@test.local",
            password="test", role="Worker", status="active",
        )
        self.db.add_all([
            self.manager, self.supervisor, self.other_supervisor, self.worker,
            Disease(id=1, name="Healthy leaf"),
            Disease(id=2, name="Brown Blight"),
            PlantationBlock(id=11, area=5.0, tea_variety="Assam", supervisor_id=2),
            PlantationBlock(id=22, area=7.0, tea_variety="Ceylon", supervisor_id=3),
        ])
        self.db.flush()
        now = datetime.utcnow()
        self.db.add_all([
            DiseaseDetection(
                id=101, disease_id=1, user_id=1, block_id=11,
                image_path="healthy.jpg", confidence_score=0.98,
                timestamp=now - timedelta(days=1),
            ),
            DiseaseDetection(
                id=102, disease_id=2, user_id=1, block_id=11,
                image_path="disease.jpg", confidence_score=0.90,
                timestamp=now - timedelta(hours=2),
            ),
            DiseaseDetection(
                id=103, disease_id=2, user_id=1, block_id=22,
                image_path="other-block.jpg", confidence_score=0.70,
                timestamp=now - timedelta(hours=1),
            ),
            DiseaseDetection(
                id=104, disease_id=2, user_id=1, block_id=11,
                image_path="old-disease.jpg", confidence_score=0.99,
                timestamp=now - timedelta(days=45),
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

    def test_manager_receives_all_blocks_and_recent_detection_health(self):
        response = self.client.get("/api/analytics/block-health")
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual(data["total_blocks"], 2)
        block = next(item for item in data["blocks"] if item["block_id"] == 11)
        self.assertEqual(block["health_status"], "Critical")
        self.assertEqual(block["recent_detection_count"], 2)
        self.assertEqual(block["worker_coverage"]["threshold"], 2)

    def test_supervisor_only_receives_supervised_blocks(self):
        self.current_user = self.supervisor
        response = self.client.get("/api/analytics/block-health")
        self.assertEqual(response.status_code, 200, msg=response.text)
        data = response.json()
        self.assertEqual([item["block_id"] for item in data["blocks"]], [11])
        self.assertIsNone(data["total_unassigned_workers"])

    def test_supervisor_cannot_filter_to_another_supervisors_block(self):
        self.current_user = self.supervisor
        response = self.client.get(
            "/api/analytics/block-health", params={"block_id": 22}
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_filter_one_block(self):
        response = self.client.get(
            "/api/analytics/block-health", params={"block_id": 22}
        )
        self.assertEqual(response.status_code, 200, msg=response.text)
        self.assertEqual(response.json()["total_blocks"], 1)
        self.assertEqual(response.json()["blocks"][0]["block_id"], 22)

    def test_worker_is_forbidden(self):
        self.current_user = self.worker
        response = self.client.get("/api/analytics/block-health")
        self.assertEqual(response.status_code, 403)

    def test_invalid_block_id_is_rejected(self):
        response = self.client.get(
            "/api/analytics/block-health", params={"block_id": 0}
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
