from datetime import date
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.users import auth as auth_routes
from app.services import auth_service
from app.core.security import SECRET_KEY, create_access_token
from app.db.database import Base, get_db
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import User
from app.db.models.worker import Worker
from app.main import app


class ApiSecurityTestCase(unittest.TestCase):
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

        self.admin = User(id=1, name="admin", email="admin@tee.lk", password="pw", role="Admin", status="active")
        self.manager = User(id=2, name="manager", email="manager@tee.lk", password="pw", role="Manager", status="active")
        self.supervisor = User(id=3, name="supervisor", email="sup@tee.lk", password="pw", role="Supervisor", status="active")
        self.worker = User(id=4, name="worker", email="worker@tee.lk", password="pw", role="Worker", status="active")
        self.inactive = User(id=5, name="inactive", email="inactive@tee.lk", password="pw", role="Admin", status="pending")
        self.db.add_all([self.admin, self.manager, self.supervisor, self.worker, self.inactive])
        self.db.flush()
        self.db.add(PlantationBlock(id=1, area=5.0, supervisor_id=self.supervisor.id))
        self.db.add(
            Worker(
                id=self.worker.id,
                name="worker",
                NIC=199912345678,
                dob=date(1999, 1, 1),
                address="Estate Line 1",
                email="worker@tee.lk",
                phone_num=771234567,
                assigned_block=1,
                password="pw",
            )
        )
        self.db.commit()

        def override_db():
            yield self.db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def _headers(self, user: User) -> dict:
        token = create_access_token(user_id=user.id, role=user.role)
        return {"Authorization": f"Bearer {token}"}

    def test_jwt_secret_key_loaded_and_not_hardcoded_default(self):
        self.assertTrue(SECRET_KEY)
        self.assertNotEqual(SECRET_KEY, "hefiufhishdfids3274")

    def test_unauthenticated_requests_are_rejected(self):
        endpoints = [
            ("GET", "/api/users"),
            ("GET", "/api/users/1"),
            ("PATCH", "/api/users/4/role"),
            ("PATCH", "/api/users/4/status"),
            ("GET", "/api/blocks"),
            ("POST", "/api/blocks"),
            ("GET", "/api/workers"),
            ("GET", "/api/workers/4/tasks"),
            ("GET", "/api/tasks"),
            ("GET", "/api/attendance"),
            ("GET", "/api/dashboard/admin"),
            ("GET", "/api/dashboard/operations"),
            ("GET", "/api/activity-logs"),
        ]
        for method, path in endpoints:
            res = self.client.request(method, path)
            self.assertEqual(res.status_code, 401, msg=f"{method} {path} returned {res.status_code}")

    def test_inactive_user_rejected_on_protected_routes(self):
        res = self.client.get("/api/users", headers=self._headers(self.inactive))
        self.assertEqual(res.status_code, 403)

    def test_worker_cannot_access_management_or_admin_endpoints(self):
        forbidden = [
            ("GET", "/api/users", None),
            ("GET", "/api/users/1", None),
            ("PATCH", "/api/users/4/role", {"role": "Admin"}),
            ("PATCH", "/api/users/4/status", {"status": "hold"}),
            ("PUT", "/api/users/4", {"role": "Admin"}),
            ("GET", "/api/workers", None),
            ("GET", "/api/workers/1/tasks", None),
            ("GET", "/api/tasks", None),
            ("GET", "/api/attendance", None),
            ("GET", "/api/dashboard/admin", None),
            ("GET", "/api/dashboard/operations", None),
            ("GET", "/api/activity-logs", None),
            ("POST", "/api/blocks", {"area": 4.0}),
        ]
        for method, path, json_body in forbidden:
            res = self.client.request(method, path, headers=self._headers(self.worker), json=json_body)
            self.assertEqual(res.status_code, 403, msg=f"{method} {path} returned {res.status_code}")

    def test_worker_can_access_own_profile_and_tasks_and_read_blocks(self):
        self.assertEqual(
            self.client.get("/api/users/4", headers=self._headers(self.worker)).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/workers/4/tasks", headers=self._headers(self.worker)).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/blocks", headers=self._headers(self.worker)).status_code,
            200,
        )

    def test_admin_only_role_and_status_updates_work(self):
        self.assertEqual(
            self.client.patch(
                "/api/users/4/role",
                headers=self._headers(self.manager),
                json={"role": "Supervisor"},
            ).status_code,
            403,
        )
        res = self.client.patch(
            "/api/users/4/role",
            headers=self._headers(self.admin),
            json={"role": "Supervisor"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["role"], "Supervisor")

    def test_register_requires_email_otp_then_creates_inactive_worker_until_admin_approves(self):
        auth_routes.registration_otp_store.clear()
        with patch.object(auth_service, "send_otp_email") as mock_send_email:
            res = self.client.post(
                "/api/auth/register",
                json={
                    "username": "new_member",
                    "email": "newmember@tee.lk",
                    "password": "securepassword123",
                    "first_name": "New",
                    "last_name": "Member",
                    "nic": "199812345678",
                    "dob": "1998-05-10",
                    "address": "Line 4",
                    "phone_num": "0771122334",
                },
            )
            self.assertEqual(res.status_code, 200, msg=res.text)
            self.assertTrue(res.json()["requires_email_verification"])
            mock_send_email.assert_called_once()

        # User must NOT be created in DB before OTP verification
        self.assertIsNone(self.db.query(User).filter(User.email == "newmember@tee.lk").first())

        wrong_otp = self.client.post(
            "/api/auth/verify-registration-otp",
            json={"email": "newmember@tee.lk", "otp": "000000"},
        )
        self.assertEqual(wrong_otp.status_code, 400)
        self.assertIsNone(self.db.query(User).filter(User.email == "newmember@tee.lk").first())

        otp = auth_routes.registration_otp_store["newmember@tee.lk"]["otp"]
        verify_res = self.client.post(
            "/api/auth/verify-registration-otp",
            json={"email": "newmember@tee.lk", "otp": otp},
        )
        self.assertEqual(verify_res.status_code, 201, msg=verify_res.text)
        self.assertEqual(verify_res.json()["role"], "Worker")
        self.assertEqual(verify_res.json()["status"], "pending")
        self.assertIn("approval", verify_res.json()["message"].lower())

        created_user = self.db.query(User).filter(User.email == "newmember@tee.lk").first()
        self.assertIsNotNone(created_user)
        self.assertEqual(created_user.status, "pending")
        self.assertTrue(created_user.password.startswith("$argon2"))

        pending_login = self.client.post(
            "/api/auth/login",
            json={"username": "new_member", "password": "securepassword123"},
        )
        self.assertEqual(pending_login.status_code, 403)
        self.assertIn("approval", pending_login.json()["detail"].lower())

        approve = self.client.patch(
            f"/api/users/{created_user.id}/status",
            headers=self._headers(self.admin),
            json={"status": "active"},
        )
        self.assertEqual(approve.status_code, 200)
        self.assertEqual(approve.json()["status"], "active")

        approved_login = self.client.post(
            "/api/auth/login",
            json={"username": "new_member", "password": "securepassword123"},
        )
        self.assertEqual(approved_login.status_code, 200)

        email_login = self.client.post(
            "/api/auth/login",
            json={"username": "NewMember@TEE.lk", "password": "securepassword123"},
        )
        self.assertEqual(email_login.status_code, 200)
        self.assertEqual(email_login.json()["user_id"], created_user.id)

        # Put user on hold -> cannot log in, but can be reactivated
        hold_res = self.client.patch(
            f"/api/users/{created_user.id}/status",
            headers=self._headers(self.admin),
            json={"status": "hold"},
        )
        self.assertEqual(hold_res.status_code, 200)
        self.assertEqual(hold_res.json()["status"], "hold")

        hold_login = self.client.post(
            "/api/auth/login",
            json={"username": "new_member", "password": "securepassword123"},
        )
        self.assertEqual(hold_login.status_code, 403)
        self.assertIn("hold", hold_login.json()["detail"].lower())

        reactivate_res = self.client.patch(
            f"/api/users/{created_user.id}/status",
            headers=self._headers(self.admin),
            json={"status": "active"},
        )
        self.assertEqual(reactivate_res.status_code, 200)
        self.assertEqual(reactivate_res.json()["status"], "active")

        # Permanently deactivate -> cannot log in, cannot be reactivated, and DELETE is disabled
        deact_res = self.client.patch(
            f"/api/users/{created_user.id}/status",
            headers=self._headers(self.admin),
            json={"status": "deactivated"},
        )
        self.assertEqual(deact_res.status_code, 200)
        self.assertEqual(deact_res.json()["status"], "deactivated")

        deact_login = self.client.post(
            "/api/auth/login",
            json={"username": "new_member", "password": "securepassword123"},
        )
        self.assertEqual(deact_login.status_code, 403)
        self.assertIn("deactivated", deact_login.json()["detail"].lower())

        reactivate_blocked = self.client.patch(
            f"/api/users/{created_user.id}/status",
            headers=self._headers(self.admin),
            json={"status": "active"},
        )
        self.assertEqual(reactivate_blocked.status_code, 400)

        delete_disabled = self.client.delete(
            f"/api/users/{created_user.id}",
            headers=self._headers(self.admin),
        )
        self.assertEqual(delete_disabled.status_code, 405)

        dup = self.client.post(
            "/api/auth/register",
            json={
                "username": "new_member",
                "email": "another@tee.lk",
                "password": "securepassword123",
            },
        )
        self.assertEqual(dup.status_code, 400)

    def test_inventory_and_suppliers_require_auth_and_work_when_authorized(self):
        self.assertEqual(self.client.get("/api/inventory").status_code, 401)
        self.assertEqual(self.client.get("/api/suppliers").status_code, 401)
        self.assertEqual(
            self.client.get("/api/inventory", headers=self._headers(self.worker)).status_code,
            403,
        )

        item_res = self.client.post(
            "/api/inventory/items",
            headers=self._headers(self.manager),
            json={
                "name": "Copper Fungicide",
                "category": "Fungicide",
                "unit": "L",
                "min_threshold": 5,
            },
        )
        self.assertEqual(item_res.status_code, 201, msg=item_res.text)
        item_id = item_res.json()["id"]

        in_res = self.client.post(
            "/api/inventory/movements",
            headers=self._headers(self.manager),
            json={
                "item_id": item_id,
                "movement_type": "IN",
                "quantity": 10,
                "purpose": "Initial stock",
            },
        )
        self.assertEqual(in_res.status_code, 201, msg=in_res.text)

        move_res = self.client.post(
            "/api/inventory/movements",
            headers=self._headers(self.supervisor),
            json={
                "item_id": item_id,
                "movement_type": "OUT",
                "quantity": 6,
                "purpose": "Spraying",
            },
        )
        self.assertEqual(move_res.status_code, 201, msg=move_res.text)
        final_item_res = self.client.get(
            f"/api/inventory/items/{item_id}",
            headers=self._headers(self.manager),
        )
        self.assertEqual(final_item_res.status_code, 200, msg=final_item_res.text)
        self.assertEqual(final_item_res.json()["quantity"], 4)

        sup_res = self.client.post(
            "/api/suppliers",
            headers=self._headers(self.manager),
            json={"name": "GreenCare", "phone_num": "0771234567", "email": "sup@greencare.lk"},
        )
        self.assertEqual(sup_res.status_code, 201, msg=sup_res.text)

    def test_cors_allows_both_localhost_and_127_0_0_1(self):
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            res = self.client.options(
                "/api/auth/login",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), origin)

    def test_logout_blacklists_token(self):
        headers = self._headers(self.admin)
        self.assertEqual(self.client.get("/api/auth/protected", headers=headers).status_code, 200)
        logout_res = self.client.post("/api/auth/logout", headers=headers)
        self.assertEqual(logout_res.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/protected", headers=headers).status_code, 401)

    def test_admin_user_create_bulk_search_and_delete(self):
        headers = self._headers(self.admin)
        with patch("app.services.user_service.send_welcome_credentials_email") as mock_welcome:
            create_res = self.client.post(
                "/api/users",
                headers=headers,
                json={"name": "new_sup", "email": "new_sup@tee.lk", "password": "Password123", "role": "Supervisor"},
            )
            self.assertEqual(create_res.status_code, 201, msg=create_res.text)
            created_id = create_res.json()["id"]

            bulk_res = self.client.post(
                "/api/users/bulk",
                headers=headers,
                json={
                    "users": [
                        {"name": "bulk_w1", "email": "bw1@tee.lk", "password": "Password123", "role": "Worker"},
                        {"name": "bulk_w2", "email": "bw2@tee.lk", "password": "Password123", "role": "Worker"},
                    ]
                },
            )
            self.assertEqual(bulk_res.status_code, 201, msg=bulk_res.text)
            self.assertEqual(bulk_res.json()["created_count"], 2)
            self.assertEqual(mock_welcome.call_count, 1)

        search_res = self.client.get("/api/users?search=bulk_w1", headers=headers)
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual(len(search_res.json()), 1)

        self_deact = self.client.patch(
            f"/api/users/{self.admin.id}/status",
            headers=headers,
            json={"status": "deactivated"},
        )
        self.assertEqual(self_deact.status_code, 400)

        del_res = self.client.delete(f"/api/users/{created_id}", headers=headers)
        self.assertEqual(del_res.status_code, 405)

        deact_res = self.client.patch(
            f"/api/users/{created_id}/status",
            headers=headers,
            json={"status": "deactivated"},
        )
        self.assertEqual(deact_res.status_code, 200)
        self.assertEqual(deact_res.json()["status"], "deactivated")

    def test_change_password_prevents_reuse(self):
        self.worker.password = "OldPassword123"
        self.db.commit()
        headers = self._headers(self.worker)
        same_res = self.client.post(
            f"/api/users/{self.worker.id}/change-password",
            headers=headers,
            json={"current_password": "OldPassword123", "new_password": "OldPassword123"},
        )
        self.assertEqual(same_res.status_code, 400)

        ok_res = self.client.post(
            f"/api/users/{self.worker.id}/change-password",
            headers=headers,
            json={"current_password": "OldPassword123", "new_password": "NewPassword123"},
        )
        self.assertEqual(ok_res.status_code, 200)

    def test_worker_complete_profile_creates_worker_record(self):
        with patch("app.services.user_service.send_welcome_credentials_email"):
            create_res = self.client.post(
                "/api/users",
                headers=self._headers(self.admin),
                json={
                    "name": "new_w",
                    "email": "new_w@tee.lk",
                    "password": "TempPass123",
                    "role": "Worker",
                    "phone_num": "0771234567",
                    "nic": "199912345678",
                    "dob": "1999-05-10",
                    "address": "Block A Line 2",
                },
            )
            self.assertEqual(create_res.status_code, 201)
            new_uid = create_res.json()["id"]

        new_user = self.db.query(User).filter(User.id == new_uid).first()
        res = self.client.post(
            f"/api/users/{new_uid}/complete-profile",
            headers=self._headers(new_user),
            json={
                "full_name": "New Worker",
                "phone_num": "0771234567",
                "nic": "199912345678",
                "dob": "1999-05-10",
                "address": "Block A Line 2",
                "new_password": "MyNewPassword123",
            },
        )
        self.assertEqual(res.status_code, 200, msg=res.text)
        self.assertFalse(res.json()["needs_profile_completion"])
        worker_row = self.db.query(Worker).filter(Worker.id == new_uid).first()
        self.assertIsNotNone(worker_row)
        self.assertEqual(worker_row.NIC, 199912345678)

    def test_profile_and_user_validation_rules(self):
        headers = self._headers(self.worker)
        # Numbers-only username rejected
        res_num_user = self.client.put(
            f"/api/users/{self.worker.id}",
            headers=headers,
            json={"name": "123", "email": "worker@tee.lk", "phone_num": "0771234567", "address": "Block A"},
        )
        self.assertEqual(res_num_user.status_code, 400)

        # Numbers-only address rejected
        res_num_addr = self.client.put(
            f"/api/users/{self.worker.id}",
            headers=headers,
            json={"name": "_worker_1", "email": "worker@tee.lk", "phone_num": "0771234567", "address": "123,345"},
        )
        self.assertEqual(res_num_addr.status_code, 400)

        # Duplicate username rejected
        res_dup_user = self.client.put(
            f"/api/users/{self.worker.id}",
            headers=headers,
            json={"name": "supervisor", "email": "worker@tee.lk", "phone_num": "0771234567", "address": "Block A"},
        )
        self.assertEqual(res_dup_user.status_code, 400)

        # Valid identifier-style username and letter-containing address accepted
        res_ok = self.client.put(
            f"/api/users/{self.worker.id}",
            headers=headers,
            json={"name": "_worker_1", "email": "worker@tee.lk", "phone_num": "0771234567", "address": "Block 4, Estate Rd"},
        )
        self.assertEqual(res_ok.status_code, 200, msg=res_ok.text)
        self.assertEqual(res_ok.json()["name"], "_worker_1")

    def test_verify_2fa_5_attempts_and_escalating_lockout(self):
        from datetime import datetime, timedelta
        auth_routes.otp_lockout_store.pop(self.worker.id, None)
        auth_routes.otp_store[self.worker.id] = {
            "otp": "654321",
            "expires_at": datetime.utcnow() + timedelta(minutes=5),
            "attempts": 0,
        }

        for i in range(1, 5):
            res = self.client.post(
                "/api/auth/verify-2fa",
                json={"user_id": self.worker.id, "otp": "000000"},
            )
            self.assertEqual(res.status_code, 401)
            if i == 4:
                self.assertIn("1 attempt remaining", res.json()["detail"])

        # 5th wrong attempt triggers 60s lockout
        res5 = self.client.post(
            "/api/auth/verify-2fa",
            json={"user_id": self.worker.id, "otp": "000000"},
        )
        self.assertEqual(res5.status_code, 429)
        self.assertEqual(res5.headers.get("retry-after"), "60")

        # Simulate lockout expired, then 5 more wrong attempts -> escalates to 180s
        auth_routes.otp_lockout_store[self.worker.id]["locked_until"] = datetime.utcnow() - timedelta(seconds=1)
        auth_routes.otp_store[self.worker.id] = {
            "otp": "654321",
            "expires_at": datetime.utcnow() + timedelta(minutes=5),
            "attempts": 0,
        }
        for _ in range(4):
            self.assertEqual(
                self.client.post("/api/auth/verify-2fa", json={"user_id": self.worker.id, "otp": "000000"}).status_code,
                401,
            )
        res_second_lock = self.client.post(
            "/api/auth/verify-2fa",
            json={"user_id": self.worker.id, "otp": "000000"},
        )
        self.assertEqual(res_second_lock.status_code, 429)
        self.assertEqual(res_second_lock.headers.get("retry-after"), "180")
        auth_routes.otp_lockout_store.pop(self.worker.id, None)

    def test_register_rejects_invalid_names_email_and_underage_or_future_dob(self):
        base = {
            "username": "valid_user_9",
            "email": "valid_user9@tee.lk",
            "password": "Password123",
            "first_name": "Kamal",
            "last_name": "Perera",
            "nic": "200012345678",
            "address": "Block B Quarters",
            "dob": "2000-05-15",
            "phone_num": "0771234567",
            "role": "Worker",
        }
        # Numbers in first_name
        r1 = self.client.post("/api/auth/register", json={**base, "first_name": "Kamal123"})
        self.assertEqual(r1.status_code, 400)

        # Numbers-only email local part
        r2 = self.client.post("/api/auth/register", json={**base, "email": "123@gmail.com"})
        self.assertEqual(r2.status_code, 400)

        # Future DOB
        r3 = self.client.post("/api/auth/register", json={**base, "dob": "2030-01-01"})
        self.assertEqual(r3.status_code, 400)

        # Under-16 DOB
        from datetime import date
        underage = date.today().replace(year=date.today().year - 10).isoformat()
        r4 = self.client.post("/api/auth/register", json={**base, "dob": underage})
        self.assertEqual(r4.status_code, 400)


if __name__ == "__main__":
    unittest.main()
