from datetime import date, datetime
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base
from app.db.models.inventory_item import InventoryItem
from app.db.models.inventory_movement import InventoryMovement
from app.db.models.plantation_block import PlantationBlock
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.services.analytics.inventory_analytics_service import get_inventory_consumption_analytics


class InventoryAnalyticsServiceTestCase(unittest.TestCase):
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
            id=1, name="Manager", email="inventory-manager@test.local",
            password="test", role="Manager", status="active",
        )
        self.supervisor = User(
            id=2, name="Supervisor", email="inventory-supervisor@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.other_supervisor = User(
            id=3, name="Other Supervisor", email="inventory-other@test.local",
            password="test", role="Supervisor", status="active",
        )
        self.worker = User(
            id=4, name="Worker", email="inventory-worker@test.local",
            password="test", role="Worker", status="active",
        )
        self.supplier = Supplier(
            id=20, name="Green Supplies", phone_num="000", email="supplier@test.local",
            status="Active",
        )
        self.db.add_all([
            self.manager, self.supervisor, self.other_supervisor, self.worker, self.supplier,
            PlantationBlock(id=11, area=10.0, supervisor_id=2),
            PlantationBlock(id=12, area=8.0, supervisor_id=3),
            InventoryItem(id=101, name="Urea", category="Fertilizers", quantity=80, unit="kg",
                          min_threshold=10, supplier_id=20),
            InventoryItem(id=102, name="Spray", category="Pesticides", quantity=12, unit="litres",
                          min_threshold=5),
            InventoryItem(id=103, name="Gloves", category="Tools", quantity=20, unit="pairs",
                          min_threshold=5),
        ])
        self.db.flush()
        self.db.add_all([
            InventoryMovement(id=1, item_id=101, movement_type="OUT", quantity=5,
                               purpose="Field use", block_id=11, recorded_by=2,
                               timestamp=datetime(2026, 12, 2, 9, 0)),
            InventoryMovement(id=2, item_id=101, movement_type="IN", quantity=20,
                               purpose="Restock", block_id=None, recorded_by=1,
                               timestamp=datetime(2026, 12, 3, 9, 0)),
            InventoryMovement(id=3, item_id=102, movement_type="OUT", quantity=2,
                               purpose="Pest control", block_id=12, recorded_by=3,
                               timestamp=datetime(2026, 12, 4, 9, 0)),
            InventoryMovement(id=4, item_id=103, movement_type="OUT", quantity=3,
                               purpose="Equipment use", block_id=None, recorded_by=1,
                               timestamp=datetime(2026, 11, 30, 9, 0)),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def params(self):
        return {"start_date": date(2026, 12, 1), "end_date": date(2026, 12, 31)}

    def test_manager_gets_real_consumption_received_and_category_totals(self):
        data = get_inventory_consumption_analytics(self.db, self.manager, **self.params())
        self.assertEqual(data["overview"]["movement_count"], 3)
        self.assertEqual(data["overview"]["stock_in_movement_count"], 1)
        self.assertEqual(data["overview"]["stock_out_movement_count"], 2)
        self.assertEqual(len(data["recent_movements"]), 3)
        self.assertEqual(data["recent_movements"][-1]["recorded_by_name"], "Manager")
        self.assertEqual(data["overview"]["stock_consumed_by_unit"], [
            {"unit": "kg", "quantity": 5.0},
            {"unit": "litres", "quantity": 2.0},
        ])
        self.assertEqual(data["overview"]["stock_received_by_unit"], [
            {"unit": "kg", "quantity": 20.0},
        ])
        self.assertEqual(data["consumption_by_category"], [
            {"category": "Fertilizers", "quantity_consumed": 5.0, "unit": "kg"},
            {"category": "Pesticides", "quantity_consumed": 2.0, "unit": "litres"},
        ])
        self.assertFalse(data["cost_analytics_available"])

    def test_supervisor_only_sees_movements_for_supervised_blocks(self):
        data = get_inventory_consumption_analytics(self.db, self.supervisor, **self.params())
        self.assertEqual(data["overview"]["movement_count"], 1)
        self.assertEqual(data["overview"]["stock_consumed_by_unit"], [
            {"unit": "kg", "quantity": 5.0},
        ])
        self.assertEqual(data["filters"]["role_scope"], "supervised_blocks")

    def test_supervisor_with_no_blocks_sees_no_movements(self):
        data = get_inventory_consumption_analytics(self.db, self.other_supervisor, **self.params())
        self.assertEqual(data["overview"]["movement_count"], 0)
        self.assertEqual(data["consumption_by_item"], [])

    def test_item_category_movement_and_supplier_filters(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager, **self.params(),
            category="Fertilizers", item_id=101, movement_type="OUT", supplier_id=20,
        )
        self.assertEqual(data["overview"]["movement_count"], 1)
        self.assertEqual(data["consumption_by_item"][0]["quantity_consumed"], 5.0)
        self.assertEqual(data["trends"]["daily"][0]["movement_type"], "OUT")

    def test_date_range_excludes_movements_outside_period(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager,
            start_date=date(2026, 12, 2), end_date=date(2026, 12, 2),
        )
        self.assertEqual(data["overview"]["movement_count"], 1)

    def test_invalid_date_range_is_rejected(self):
        with self.assertRaises(ValueError):
            get_inventory_consumption_analytics(
                self.db, self.manager,
                start_date=date(2026, 12, 31), end_date=date(2026, 12, 1),
            )

    def test_stock_in_filter_returns_received_quantities_and_trend(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager, **self.params(), movement_type="IN",
        )
        self.assertEqual(data["overview"]["stock_received_by_unit"], [
            {"unit": "kg", "quantity": 20.0},
        ])
        self.assertEqual(data["consumption_by_item"], [])
        self.assertTrue(all(row["movement_type"] == "IN" for row in data["trends"]["daily"]))

    def test_supplier_filter_uses_current_item_supplier_link(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager, **self.params(), supplier_id=20,
        )
        self.assertEqual(data["overview"]["movement_count"], 2)
        self.assertTrue(all(row["item_id"] == 101 for row in data["consumption_by_item"]))

    def test_stock_in_filter_returns_received_quantities_and_trend(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager, **self.params(), movement_type="IN",
        )
        self.assertEqual(data["overview"]["stock_received_by_unit"], [
            {"unit": "kg", "quantity": 20.0},
        ])
        self.assertEqual(data["consumption_by_item"], [])
        self.assertTrue(all(
            row["movement_type"] == "IN"
            for row in data["trends"]["daily"]
        ))

    def test_trend_contains_zero_values_for_missing_days(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager,
            start_date=date(2026, 12, 2), end_date=date(2026, 12, 4),
        )
        daily_out = [
            row for row in data["trends"]["daily"]
            if row["movement_type"] == "OUT" and row["unit"] == "kg"
        ]
        self.assertEqual([row["quantity"] for row in daily_out], [5.0, 0.0, 0.0])

    def test_filter_options_are_scoped_to_authorized_supervisor_blocks(self):
        data = get_inventory_consumption_analytics(
            self.db, self.supervisor, **self.params(),
        )
        self.assertEqual(data["available_items"], [
            {"item_id": 101, "item_name": "Urea"},
        ])
        self.assertEqual(data["available_categories"], ["Fertilizers"])
        self.assertEqual(data["available_suppliers"], [
            {"supplier_id": 20, "supplier_name": "Green Supplies"},
        ])

    def test_recent_movements_are_limited_and_ordered_newest_first(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager, **self.params(),
        )
        self.assertEqual(
            [row["movement_id"] for row in data["recent_movements"]],
            [3, 2, 1],
        )
        self.assertEqual(data["recent_movements"][0]["recorded_by_name"], "Other Supervisor")

    def test_invalid_quantities_are_counted_and_excluded_from_totals(self):
        self.db.add_all([
            InventoryMovement(
                id=5, item_id=101, movement_type="OUT", quantity=-4,
                purpose="Invalid negative quantity", block_id=11,
                recorded_by=2, timestamp=datetime(2026, 12, 5, 9, 0),
            ),
            InventoryMovement(
                id=6, item_id=101, movement_type="OUT", quantity=float("inf"),
                purpose="Invalid infinite quantity", block_id=11,
                recorded_by=2, timestamp=datetime(2026, 12, 6, 9, 0),
            ),
        ])
        self.db.commit()
        data = get_inventory_consumption_analytics(self.db, self.manager, **self.params())
        self.assertEqual(data["overview"]["invalid_quantity_records_count"], 2)
        self.assertEqual(data["overview"]["stock_out_movement_count"], 4)
        self.assertEqual(data["overview"]["stock_consumed_by_unit"], [
            {"unit": "kg", "quantity": 5.0},
            {"unit": "litres", "quantity": 2.0},
        ])

    def test_invalid_movement_type_filter_is_rejected(self):
        with self.assertRaises(ValueError):
            get_inventory_consumption_analytics(
                self.db, self.manager, **self.params(), movement_type="TRANSFER",
            )

    def test_empty_period_returns_empty_analytics_and_filter_options(self):
        data = get_inventory_consumption_analytics(
            self.db, self.manager,
            start_date=date(2026, 12, 10), end_date=date(2026, 12, 11),
        )
        self.assertEqual(data["overview"]["movement_count"], 0)
        self.assertEqual(data["consumption_by_item"], [])
        self.assertEqual(data["recent_movements"], [])
        self.assertEqual(data["available_items"], [])
        self.assertEqual(data["trends"]["daily"], [])

    def test_worker_cannot_access_inventory_analytics(self):
        with self.assertRaises(PermissionError):
            get_inventory_consumption_analytics(self.db, self.worker, **self.params())


if __name__ == "__main__":
    unittest.main()
