#!/usr/bin/env python3
"""Unit tests verifying WinterSafe AI v1 fixtures, edge cases, and benchmark integrity."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import validate_fixtures as vf  # noqa: E402


class TestFixturesAndBenchmark(unittest.TestCase):
    """Ensure all v1 JSON fixtures reconcile with the Section 4 decision rules."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.timetable = vf.load_json("timetable.json")
        cls.bands = vf.load_json("transfer_bands.json")
        cls.replay = vf.load_json("demo_replay.json")
        cls.expected = vf.load_json("expected_outcomes.json")
        cls.mocks = vf.load_json("mock_api_responses.json")
        cls.edge_cases = vf.load_json("edge_cases.json")
        cls.benchmark = vf.load_json("benchmark_cases.json")

    def test_demo_replay_and_expected_outcomes(self) -> None:
        vf.validate_demo_replay(
            self.timetable, self.bands, self.replay, self.expected, self.mocks
        )
        self.assertIn("decision", self.mocks["post_trips_response_201"])
        for step in self.mocks["get_trip_responses_by_step"]:
            self.assertIn("decision", step["body"])

    def test_all_section7_edge_cases(self) -> None:
        self.assertGreaterEqual(len(self.edge_cases["cases"]), 13)
        vf.validate_edge_cases(self.timetable, self.bands, self.edge_cases)

    def test_synthetic_benchmark_minimum_count_and_results(self) -> None:
        self.assertGreaterEqual(len(self.benchmark["cases"]), 12)
        summary = vf.run_benchmark(self.bands, self.benchmark)
        self.assertEqual(summary["total_cases"], 14)
        self.assertEqual(
            summary["wintersafe"]["timely_warnings"],
            summary["missed_or_cancelled_cases"],
        )
        self.assertEqual(
            summary["wintersafe"]["workable_backups"],
            summary["missed_or_cancelled_cases"],
        )
        self.assertGreater(
            summary["wintersafe"]["timely_warnings"],
            summary["baseline_point_eta_10m"]["timely_warnings"],
        )


if __name__ == "__main__":
    unittest.main()
