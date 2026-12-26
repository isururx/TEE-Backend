import unittest
from types import SimpleNamespace

from app.services.analytics.block_health_service import (
    LOW_WORKER_COVERAGE_THRESHOLD,
    _health_status,
)


def detection(name, confidence):
    return SimpleNamespace(
        disease_name=name,
        confidence_score=confidence,
    )


class BlockHealthStatusTests(unittest.TestCase):
    def test_no_recent_detections_returns_insufficient_data(self):
        status, reason = _health_status([])
        self.assertEqual(status, "Insufficient Data")
        self.assertIn("30 days", reason)

    def test_only_healthy_leaf_detections_returns_healthy(self):
        status, _ = _health_status([
            detection("Healthy leaf", 0.99),
            detection(" healthy leaf ", 0.91),
        ])
        self.assertEqual(status, "Healthy")

    def test_non_healthy_detection_below_sixty_percent_is_moderate(self):
        status, _ = _health_status([
            detection("Brown Blight", 0.59),
        ])
        self.assertEqual(status, "Moderate")

    def test_sixty_percent_confidence_is_disease_alert(self):
        status, _ = _health_status([
            detection("Brown Blight", 0.60),
        ])
        self.assertEqual(status, "Disease Alert")

    def test_eighty_five_percent_confidence_is_critical(self):
        status, _ = _health_status([
            detection("Brown Blight", 0.85),
        ])
        self.assertEqual(status, "Critical")

    def test_highest_non_healthy_confidence_determines_status(self):
        status, _ = _health_status([
            detection("Brown Blight", 0.42),
            detection("Healthy leaf", 0.99),
            detection("Red Rust", 0.78),
        ])
        self.assertEqual(status, "Disease Alert")

    def test_low_worker_coverage_threshold_is_two(self):
        self.assertEqual(LOW_WORKER_COVERAGE_THRESHOLD, 2)


if __name__ == "__main__":
    unittest.main()
