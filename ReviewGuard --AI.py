"""Tests for explainable fake review and review-bombing detection."""

import unittest

from reviewguard.analyzer.suspicion import detect_suspicious_activity
from reviewguard.models import ReviewRecord


class TestSuspicionDetector(unittest.TestCase):
    def test_detects_burst_near_duplicates_and_uses_cautious_language(self) -> None:
        reviews = []
        # Baseline organic reviews across 8 days
        for i in range(1, 9):
            reviews.append(
                ReviewRecord(
                    id=f"org_{i}",
                    project_id="proj_1",
                    review_text=f"Helpful ticketing workflow and reliable uptime on day {i} for our support team.",
                    rating=5.0 if i % 2 == 0 else 4.0,
                    review_date=f"2026-11-0{i}",
                    source="G2",
                    product_brand="PulseDesk",
                    reviewer_id=f"cust_{i}",
                )
            )
        # Sudden 1-star burst with near-identical text and sequential IDs
        for j in range(1, 6):
            reviews.append(
                ReviewRecord(
                    id=f"burst_{j}",
                    project_id="proj_1",
                    review_text="Terrible broken software, total scam and worst customer service ever. Do not waste your money.",
                    rating=1.0,
                    review_date="2026-11-15",
                    source="Trustpilot",
                    product_brand="PulseDesk",
                    reviewer_id=f"anon_10{j}",
                )
            )

        res = detect_suspicious_activity("proj_1", reviews)
        self.assertGreaterEqual(len(res["burst_periods"]), 1)
        self.assertEqual(res["burst_periods"][0]["direction"], "negative_surge")
        self.assertGreaterEqual(res["total_flagged"], 5)
        self.assertIn("potentially suspicious", res["methodology_note"].lower())
        self.assertIn("never prove", res["methodology_note"].lower())

        flagged_ids = {f.review_id for f in res["flags"]}
        for j in range(1, 6):
            self.assertIn(f"burst_{j}", flagged_ids)


if __name__ == "__main__":
    unittest.main()
